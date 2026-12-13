"""1 Hz Closed-Loop Modbus TCP Worker: Polling, ML Inference, XAI, RUL, Write-Back & SSE."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from collections import deque
from typing import Any

from pymodbus.client import AsyncModbusTcpClient

from explainer import (
    build_work_order_payload,
    compute_sensor_attribution,
    estimate_rul_seconds,
    get_playbook,
)
from features import RollingFeatureExtractor
from storage import SentinelStorage
from train_pipeline import (
    FAULT_NORMAL,
    load_or_train_bundle,
    score_and_classify,
)
from register_map import (
    COIL_AI_AUTO_TRIP,
    COIL_AI_CRITICAL_ALARM,
    COIL_AI_WARNING_ALARM,
    COIL_AUTO_PROTECT_EN,
    COIL_EMERGENCY_STOP,
    COIL_PUMP_RUN_CMD,
    COIL_STATIC_ALARM_ANY,
    COIL_TOTAL_COUNT,
    COIL_TRIP_RESET_CMD,
    FAULT_MODES,
    HR_AI_HEALTH_SCORE,
    HR_PLC_FAULT_MODE,
    HR_PLC_HEARTBEAT,
    HR_PLC_STATE,
    HR_RPM_SETPOINT,
    HR_TOTAL_COUNT,
    HR_VALVE_OPENING_PCT,
    MODBUS_SPEC,
    RUL_NA_SENTINEL,
    SENSOR_KEYS,
    SENSOR_SCALES,
    STATE_LABELS,
    STATE_RUNNING,
    STATE_SAFE_IDLE,
    STATE_STARTING,
    STATE_STOPPED,
    STATE_TRIPPED,
    decode_u16,
)

logger = logging.getLogger("ml-engine.worker")

UNIT_ID = int(MODBUS_SPEC.get("unit_id", 1))
EWMA_ALPHA = 0.35
WARN_ENTER_HEALTH = 70.0
WARN_EXIT_HEALTH = 75.0
CRIT_ENTER_HEALTH = 40.0
CRIT_EXIT_HEALTH = 48.0
TRIP_HEALTH_THRESHOLD = 35.0
TRIP_STREAK_SECONDS = 5


class ClosedLoopMLWorker:
    """Polls virtual-plc over Modbus TCP at 1 Hz and writes AI health/alarms/auto-trip back."""

    def __init__(
        self,
        plc_host: str | None = None,
        plc_port: int | None = None,
        poll_interval: float = 1.0,
        storage: SentinelStorage | None = None,
    ) -> None:
        self.plc_host = plc_host or os.getenv("PLC_MODBUS_HOST", "127.0.0.1")
        self.plc_port = int(plc_port or os.getenv("PLC_MODBUS_PORT", "5020"))
        self.poll_interval = poll_interval
        self.storage = storage or SentinelStorage()

        self.bundle: dict[str, Any] = {}
        self.metrics: dict[str, Any] = {}

        self.extractor = RollingFeatureExtractor(window_size=10, slope_horizon=5)
        self.health_history: deque[float] = deque(maxlen=20)
        self.smooth_anomaly: float = 4.0
        self.ai_warning: bool = False
        self.ai_critical: bool = False
        self.critical_streak: int = 0
        self.ml_heartbeat: int = 0
        self.running_ticks: int = 0
        self.last_plc_state: int = STATE_RUNNING

        # Connection state
        self.connection_status: str = "DISCONNECTED"
        self.reconnect_attempts: int = 0
        self.started_at: float = time.time()
        self.latest_frame: dict[str, Any] | None = None

        # Active ISA-18.2 incident & CMMS tracking
        self._active_incident_id: int | None = None
        self._incident_wo_created: bool = False
        self._event_log: deque[dict[str, Any]] = deque(maxlen=30)
        self._prev_warn_logged: bool = False
        self._prev_crit_logged: bool = False
        self._prev_trip_logged: bool = False
        self._prev_static_logged: bool = False
        self._prev_fault_logged: int = FAULT_NORMAL
        self._prev_state_logged: int = STATE_RUNNING
        self._trips_prevented: int = 0

        # Live early-warning lead-time tracker
        self._tracked_fault_mode: int = FAULT_NORMAL
        self._fault_started_at: float | None = None
        self._ai_warned_at: float | None = None
        self._static_warned_at: float | None = None
        self._last_lead_time_sec: float | None = None

        # SSE subscribers
        self._subscribers: set[asyncio.Queue[dict[str, Any]]] = set()
        self._client: AsyncModbusTcpClient | None = None
        self._task: asyncio.Task[None] | None = None
        self._running: bool = False

    def bootstrap_models(self) -> None:
        self.bundle, self.metrics = load_or_train_bundle()
        self.storage.save_benchmark_run(self.metrics)

    async def start(self) -> None:
        if self._running:
            return
        if not self.bundle:
            await asyncio.to_thread(self.bootstrap_models)
        self._running = True
        self._task = asyncio.create_task(self._loop())

    async def stop(self) -> None:
        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
            self._client = None

    def subscribe(self) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=32)
        self._subscribers.add(q)
        return q

    def unsubscribe(self, q: asyncio.Queue[dict[str, Any]]) -> None:
        self._subscribers.discard(q)

    def _push_event(self, source: str, level: str, message: str) -> None:
        self._event_log.appendleft(
            {
                "id": f"{int(time.time() * 1000)}-{len(self._event_log)}",
                "ts": time.time(),
                "source": source,
                "level": level,
                "message": message,
            }
        )

    def _broadcast(self, frame: dict[str, Any]) -> None:
        self.latest_frame = frame
        dead: list[asyncio.Queue[dict[str, Any]]] = []
        for q in self._subscribers:
            if q.full():
                try:
                    q.get_nowait()
                except asyncio.QueueEmpty:
                    pass
            try:
                q.put_nowait(frame)
            except Exception:
                dead.append(q)
        for q in dead:
            self._subscribers.discard(q)

    async def _ensure_connected(self) -> bool:
        if self._client and self._client.connected:
            return True
        if self._client:
            try:
                self._client.close()
            except Exception:
                pass
        self._client = AsyncModbusTcpClient(
            host=self.plc_host,
            port=self.plc_port,
            timeout=2.5,
        )
        ok = await self._client.connect()
        if ok:
            self.connection_status = "CONNECTED"
            self.reconnect_attempts = 0
            logger.info("Connected to virtual-plc Modbus TCP at %s:%s", self.plc_host, self.plc_port)
            return True
        self.connection_status = "RECONNECTING"
        return False

    def _update_lead_tracker(
        self,
        now: float,
        plc_fault_mode: int,
        ai_warn: bool,
        static_warn: bool,
    ) -> dict[str, Any]:
        if plc_fault_mode != self._tracked_fault_mode:
            self._tracked_fault_mode = plc_fault_mode
            if plc_fault_mode != FAULT_NORMAL:
                self._fault_started_at = now
                self._ai_warned_at = None
                self._static_warned_at = None
                self._last_lead_time_sec = None
            else:
                self._fault_started_at = None

        if plc_fault_mode != FAULT_NORMAL and self._fault_started_at is not None:
            if ai_warn and self._ai_warned_at is None:
                self._ai_warned_at = now
            if static_warn and self._static_warned_at is None:
                self._static_warned_at = now

            if self._ai_warned_at is not None and self._static_warned_at is not None:
                self._last_lead_time_sec = round(self._static_warned_at - self._ai_warned_at, 1)
            elif self._ai_warned_at is not None and self._static_warned_at is None:
                self._last_lead_time_sec = round(now - self._ai_warned_at, 1)

        return {
            "active_fault_mode": plc_fault_mode,
            "ai_detected_sec": (
                round(self._ai_warned_at - self._fault_started_at, 1)
                if (self._ai_warned_at and self._fault_started_at)
                else None
            ),
            "static_detected_sec": (
                round(self._static_warned_at - self._fault_started_at, 1)
                if (self._static_warned_at and self._fault_started_at)
                else None
            ),
            "lead_time_sec": self._last_lead_time_sec,
            "static_alarm_triggered": self._static_warned_at is not None,
        }

    async def _poll_once(self) -> None:
        assert self._client is not None
        rr_hr = await self._client.read_holding_registers(0, count=HR_TOTAL_COUNT, device_id=UNIT_ID)
        rr_co = await self._client.read_coils(0, count=COIL_TOTAL_COUNT, device_id=UNIT_ID)

        if rr_hr.isError() or rr_co.isError():
            raise ConnectionError("Modbus read error from virtual-plc")

        hr = [int(v) for v in rr_hr.registers[:HR_TOTAL_COUNT]]
        coils = [bool(v) for v in rr_co.bits[:COIL_TOTAL_COUNT]]

        readings = {
            key: decode_u16(hr[idx], SENSOR_SCALES[key])
            for idx, key in enumerate(SENSOR_KEYS)
        }
        plc_fault_mode = hr[HR_PLC_FAULT_MODE]
        plc_heartbeat = hr[HR_PLC_HEARTBEAT]
        plc_state = hr[HR_PLC_STATE]
        auto_protect_en = coils[COIL_AUTO_PROTECT_EN]
        static_alarm_any = coils[COIL_STATIC_ALARM_ANY]
        existing_auto_trip = coils[COIL_AI_AUTO_TRIP]

        now = time.time()
        t_inf0 = time.perf_counter()

        # Reset sliding window cleanly when returning to RUNNING from non-running
        # or when clearing a fault back to NORMAL (prevents step-recovery negative slopes from tripping)
        if (plc_state == STATE_RUNNING and self.last_plc_state != STATE_RUNNING) or (
            plc_fault_mode == FAULT_NORMAL and self._tracked_fault_mode != FAULT_NORMAL
        ):
            self.extractor.reset()
            self.health_history.clear()
            self.smooth_anomaly = 4.0
            self.ai_warning = False
            self.ai_critical = False
            self.critical_streak = 0
            self.running_ticks = 0
        self.last_plc_state = plc_state

        trigger_auto_trip = False
        trip_suppressed_sensor_fault = False
        rul_sec: int | None = None
        top_probs: list[dict[str, Any]] = [{"code": 0, "prob": 100.0}]

        if plc_state in (STATE_STOPPED, STATE_STARTING):
            # State-Aware Startup Blanking Gate (0 false alarms during start/stop)
            self.running_ticks = 0
            self.smooth_anomaly = 0.0
            health_score = 100
            anomaly_score = 0
            fault_pred = FAULT_NORMAL
            confidence = 100
            self.ai_warning = False
            self.ai_critical = False
            self.critical_streak = 0
            attribution = [
                {
                    "id": i + 1,
                    "key": k,
                    "tag": MODBUS_SPEC["sensors"][k]["tag"],
                    "label": MODBUS_SPEC["sensors"][k]["label"],
                    "unit": MODBUS_SPEC["sensors"][k]["unit"],
                    "value": readings[k],
                    "pct": 0.0,
                    "z_mag": 0.0,
                    "z_slope": 0.0,
                }
                for i, k in enumerate(SENSOR_KEYS)
            ]
            top_sensor_id = 0
        elif plc_state in (STATE_SAFE_IDLE, STATE_TRIPPED):
            # Machine already protected/tripped: hold diagnostics cleanly without re-tripping
            self.running_ticks = 0
            self.critical_streak = 0
            health_score = int(round(max(0.0, min(100.0, 100.0 - self.smooth_anomaly))))
            anomaly_score = 100 - health_score
            fault_pred = hr[11]  # Keep last AI_FAULT_PRED visible in SCADA
            confidence = hr[12]
            top_sensor_id = hr[13]
            attribution = self.latest_frame["ai"]["attribution"] if self.latest_frame else []
            top_probs = self.latest_frame["ai"]["top_probabilities"] if self.latest_frame else top_probs
        else:
            # STATE_RUNNING
            self.running_ticks += 1
            feat_30, raw_6, slopes_6 = self.extractor.push(readings)

            if self.running_ticks <= 8:
                # 8-second post-start / post-reset thermal stabilization blanking (matches thermal tau=8s)
                self.smooth_anomaly = 3.0
                health_score = 97
                anomaly_score = 3
                fault_pred = FAULT_NORMAL
                confidence = 97
                attribution, top_sensor_id = compute_sensor_attribution(
                    raw_6, slopes_6, self.bundle["baseline"], readings, feat_30[12:18]
                )
            else:
                res = score_and_classify(self.bundle, feat_30)
                self.smooth_anomaly = (
                    EWMA_ALPHA * res["raw_anomaly_score"]
                    + (1.0 - EWMA_ALPHA) * self.smooth_anomaly
                )
                health_float = float(max(0.0, min(100.0, 100.0 - self.smooth_anomaly)))
                self.health_history.append(health_float)

                health_score = int(round(health_float))
                anomaly_score = int(round(100.0 - health_float))
                top_probs = res["top_probabilities"]
                if health_float >= 78.0 and (
                    top_probs[0]["code"] == FAULT_NORMAL or top_probs[0]["prob"] < 85.0
                ):
                    fault_pred = FAULT_NORMAL
                    confidence = int(round(max(top_probs[0]["prob"] if top_probs[0]["code"] == FAULT_NORMAL else health_float, 78.0)))
                else:
                    non_norm = [p for p in top_probs if p["code"] != FAULT_NORMAL]
                    if non_norm and non_norm[0]["prob"] >= 55.0:
                        fault_pred = int(non_norm[0]["code"])
                        confidence = int(round(non_norm[0]["prob"]))
                    else:
                        fault_pred = 99
                        confidence = int(round(100.0 - (non_norm[0]["prob"] if non_norm else 0.0)))

                attribution, top_sensor_id = compute_sensor_attribution(
                    raw_6, slopes_6, self.bundle["baseline"], readings, feat_30[12:18]
                )
                rul_sec = estimate_rul_seconds(list(self.health_history), health_float)

                # ISA-18.2 Deadband Hysteresis (anti alarm-chattering)
                if not self.ai_warning and health_float < WARN_ENTER_HEALTH:
                    self.ai_warning = True
                elif self.ai_warning and health_float > WARN_EXIT_HEALTH:
                    self.ai_warning = False

                if not self.ai_critical and health_float < CRIT_ENTER_HEALTH:
                    self.ai_critical = True
                elif self.ai_critical and health_float > CRIT_EXIT_HEALTH:
                    self.ai_critical = False

                # Instrument Validation Guard: Suppress mechanical auto-trip for pure RTD Sensor Fault
                playbook = get_playbook(fault_pred)
                if playbook.get("suppress_auto_trip") and confidence >= 65:
                    trip_suppressed_sensor_fault = True
                    self.critical_streak = 0
                elif health_float < TRIP_HEALTH_THRESHOLD:
                    self.critical_streak += 1
                else:
                    self.critical_streak = 0

                if auto_protect_en and self.critical_streak >= TRIP_STREAK_SECONDS:
                    trigger_auto_trip = True

        inference_ms = round((time.perf_counter() - t_inf0) * 1000.0, 2)

        # Update live Early Warning Lead-Time race
        lead_info = self._update_lead_tracker(
            now, plc_fault_mode, self.ai_warning, static_alarm_any
        )

        # Write-Back AI registers (40010..40016) & Alarm Coils (00002..00004) to virtual-plc
        self.ml_heartbeat = (self.ml_heartbeat + 1) % 65536
        rul_reg = RUL_NA_SENTINEL if rul_sec is None else max(0, min(65534, int(rul_sec)))
        ai_regs = [
            int(health_score),
            int(anomaly_score),
            int(fault_pred),
            int(confidence),
            int(top_sensor_id),
            int(rul_reg),
            int(self.ml_heartbeat),
        ]
        wr_hr = await self._client.write_registers(HR_AI_HEALTH_SCORE, ai_regs, device_id=UNIT_ID)
        wr_c1 = await self._client.write_coil(COIL_AI_WARNING_ALARM, bool(self.ai_warning), device_id=UNIT_ID)
        wr_c2 = await self._client.write_coil(COIL_AI_CRITICAL_ALARM, bool(self.ai_critical), device_id=UNIT_ID)
        if trigger_auto_trip:
            await self._client.write_coil(COIL_AI_AUTO_TRIP, True, device_id=UNIT_ID)

        if wr_hr.isError() or wr_c1.isError() or wr_c2.isError():
            raise ConnectionError("Modbus write-back error to virtual-plc")

        # Update local copy of registers & coils for live Modbus Inspector frame
        hr[9:16] = ai_regs
        coils[COIL_AI_WARNING_ALARM] = bool(self.ai_warning)
        coils[COIL_AI_CRITICAL_ALARM] = bool(self.ai_critical)
        if trigger_auto_trip:
            coils[COIL_AI_AUTO_TRIP] = True

        # Manage ISA-18.2 Incidents & Auto-CMMS Work Orders
        fault_meta = FAULT_MODES.get(fault_pred, FAULT_MODES[99])
        new_work_order = None
        if self.ai_warning or trigger_auto_trip:
            sev = "TRIP" if trigger_auto_trip else ("CRITICAL" if self.ai_critical else "WARNING")
            if self._active_incident_id is None:
                self._active_incident_id = self.storage.create_incident(
                    severity=sev,
                    fault_pred=fault_pred,
                    fault_label=fault_meta["label"],
                    confidence=confidence,
                    health_score=health_score,
                    top_sensors=attribution[:3],
                    lead_time_sec=lead_info["lead_time_sec"],
                    auto_tripped=trigger_auto_trip,
                )
                self._incident_wo_created = False
            else:
                self.storage.update_incident(
                    self._active_incident_id,
                    severity=sev,
                    fault_pred=fault_pred,
                    fault_label=fault_meta["label"],
                    confidence=confidence,
                    health_score=health_score,
                    top_sensors=attribution[:3],
                    lead_time_sec=lead_info["lead_time_sec"],
                    auto_tripped=trigger_auto_trip,
                )

            if (self.ai_critical or trigger_auto_trip) and not self._incident_wo_created:
                wo_payload = build_work_order_payload(
                    incident_id=self._active_incident_id,
                    fault_pred=fault_pred,
                    confidence=confidence,
                    health_score=health_score,
                    attribution=attribution,
                    auto_tripped=trigger_auto_trip,
                    lead_time_sec=lead_info["lead_time_sec"],
                )
                new_work_order = self.storage.create_work_order(wo_payload)
                self._incident_wo_created = True
        elif self._active_incident_id is not None and plc_state == STATE_RUNNING and plc_fault_mode == FAULT_NORMAL:
            self.storage.clear_incident(self._active_incident_id)
            self._active_incident_id = None
            self._incident_wo_created = False

        # Persist telemetry sample to SQLite WAL
        self.storage.insert_telemetry(
            {
                "ts": now,
                "plc_state": plc_state,
                "fault_mode_actual": plc_fault_mode,
                "rpm": readings["rpm"],
                "temp": readings["temp"],
                "vib": readings["vib"],
                "press": readings["press"],
                "flow": readings["flow"],
                "curr": readings["curr"],
                "health_score": health_score,
                "anomaly_score": anomaly_score,
                "fault_pred": fault_pred,
                "confidence": confidence,
                "rul_sec": rul_sec,
                "top_sensor": top_sensor_id,
                "ai_warning": self.ai_warning,
                "ai_critical": self.ai_critical,
                "auto_tripped": bool(trigger_auto_trip or existing_auto_trip),
                "static_alarm_any": static_alarm_any,
                "inference_ms": inference_ms,
            }
        )

        # Build unified SSE frame
        playbook = get_playbook(fault_pred)
        modbus_registers_view = []
        for reg_spec in MODBUS_SPEC["holding_registers"]:
            addr = reg_spec["address"]
            raw_val = hr[addr]
            scale = reg_spec["scale"]
            eng_val = (
                "N/A"
                if (addr == 14 and raw_val == RUL_NA_SENTINEL)
                else (raw_val if scale == 1 else round(raw_val / float(scale), 2))
            )
            modbus_registers_view.append(
                {
                    "address": addr,
                    "modbus_addr": reg_spec["modbus_addr"],
                    "name": reg_spec["name"],
                    "raw": raw_val,
                    "scale": scale,
                    "eng_value": eng_val,
                    "unit": reg_spec["unit"],
                    "direction": reg_spec["direction"],
                }
            )

        modbus_coils_view = []
        for coil_spec in MODBUS_SPEC["coils"]:
            addr = coil_spec["address"]
            modbus_coils_view.append(
                {
                    "address": addr,
                    "modbus_addr": coil_spec["modbus_addr"],
                    "name": coil_spec["name"],
                    "value": coils[addr],
                    "direction": coil_spec["direction"],
                }
            )

        # Record structured OT-AI audit events on state/alarm transitions
        if plc_fault_mode != self._prev_fault_logged:
            f_label = FAULT_MODES.get(plc_fault_mode, FAULT_MODES[0])["label"]
            self._push_event(
                "PLC",
                "info" if plc_fault_mode == 0 else "warn",
                f"Fault mode changed -> {plc_fault_mode} ({f_label})",
            )
            self._prev_fault_logged = plc_fault_mode

        if plc_state != self._prev_state_logged:
            self._push_event(
                "PLC",
                "crit" if plc_state in (STATE_SAFE_IDLE, STATE_TRIPPED) else "info",
                f"PLC State transition: {STATE_LABELS.get(self._prev_state_logged)} -> {STATE_LABELS.get(plc_state)}",
            )
            self._prev_state_logged = plc_state

        if self.ai_warning and not self._prev_warn_logged:
            top_s = attribution[0] if attribution else {"label": "N/A", "pct": 0}
            self._push_event(
                "ML",
                "warn",
                f"AI_WARNING_ALARM latched (Health {health_score}%, Pred: {fault_meta['key']}, Top: {top_s['label']} {top_s['pct']}%)",
            )
        elif not self.ai_warning and self._prev_warn_logged:
            self._push_event("ML", "ok", f"AI_WARNING_ALARM cleared (Health recovered to {health_score}%)")
        self._prev_warn_logged = self.ai_warning

        if static_alarm_any and not self._prev_static_logged:
            lag_txt = (
                f" (+{lead_info['lead_time_sec']}s behind AI!)"
                if lead_info["lead_time_sec"] is not None and lead_info["lead_time_sec"] > 0
                else ""
            )
            self._push_event("SCADA", "warn", f"Static ISO/OEM threshold breached{lag_txt}")
        self._prev_static_logged = static_alarm_any

        if self.ai_critical and not self._prev_crit_logged:
            self._push_event(
                "ML",
                "crit",
                f"AI_CRITICAL_ALARM latched (Health {health_score}%, RUL: {rul_sec if rul_sec is not None else 'N/A'}s)",
            )
        self._prev_crit_logged = self.ai_critical

        if trigger_auto_trip and not self._prev_trip_logged:
            self._trips_prevented += 1
            self._push_event(
                "MODBUS",
                "crit",
                "Wrote Coil 00004 (AI_AUTO_TRIP=1) -> PUMP-101 transitioning to SAFE_IDLE",
            )
        self._prev_trip_logged = bool(trigger_auto_trip or existing_auto_trip)

        if new_work_order:
            self._push_event(
                "CMMS",
                "info",
                f"Auto-created {new_work_order['ticket_code']} ({new_work_order['priority']}) for {fault_meta['key']}",
            )

        # Compute live derived pump physics & ISO 10816-3 zone
        hyd_kw = round((readings["press"] * 1e5 * (readings["flow"] / 60000.0)) / 1000.0, 2)
        elec_kw = round((1.7320508 * 380.0 * readings["curr"] * 0.85) / 1000.0, 2)
        eff_pct = round(min(92.0, (hyd_kw / max(elec_kw, 0.05)) * 100.0), 1) if elec_kw > 0.2 else 0.0
        vib_v = readings["vib"]
        iso_zone = "A" if vib_v <= 1.8 else "B" if vib_v <= 4.5 else "C" if vib_v <= 7.1 else "D"

        frame = {
            "ts": now,
            "connection": {
                "status": self.connection_status,
                "plc_host": f"{self.plc_host}:{self.plc_port}",
                "plc_heartbeat": plc_heartbeat,
                "ml_heartbeat": self.ml_heartbeat,
                "inference_ms": inference_ms,
            },
            "plc": {
                "state": plc_state,
                "state_label": STATE_LABELS.get(plc_state, "UNKNOWN"),
                "fault_mode_actual": plc_fault_mode,
                "fault_actual_label": FAULT_MODES.get(plc_fault_mode, FAULT_MODES[0])["label"],
                "rpm_setpoint": hr[HR_RPM_SETPOINT],
                "valve_opening_pct": hr[HR_VALVE_OPENING_PCT],
                "pump_run_cmd": coils[COIL_PUMP_RUN_CMD],
                "auto_protect_en": auto_protect_en,
                "e_stop": coils[COIL_EMERGENCY_STOP],
                "static_alarm_any": static_alarm_any,
            },
            "readings": readings,
            "physics_derived": {
                "hydraulic_power_kw": hyd_kw,
                "electrical_power_kw": elec_kw,
                "efficiency_pct": eff_pct,
                "iso_10816_zone": iso_zone,
                "trips_prevented": self._trips_prevented,
                "est_downtime_saved_usd": self._trips_prevented * 14500,
            },
            "ai": {
                "health_score": health_score,
                "anomaly_score": anomaly_score,
                "fault_pred": fault_pred,
                "fault_pred_key": fault_meta["key"],
                "fault_pred_label": fault_meta["label"],
                "confidence": confidence,
                "top_sensor_id": top_sensor_id,
                "rul_seconds": rul_sec,
                "warning_alarm": self.ai_warning,
                "critical_alarm": self.ai_critical,
                "auto_tripped": bool(trigger_auto_trip or existing_auto_trip),
                "critical_streak_sec": self.critical_streak,
                "trip_suppressed_sensor_fault": trip_suppressed_sensor_fault,
                "top_probabilities": top_probs,
                "attribution": attribution,
                "playbook": playbook,
            },
            "lead_time": lead_info,
            "active_incident_id": self._active_incident_id,
            "new_work_order": new_work_order,
            "recent_events": list(self._event_log),
            "modbus": {
                "registers": modbus_registers_view,
                "coils": modbus_coils_view,
            },
        }
        self._broadcast(frame)

    async def _loop(self) -> None:
        backoff = 1.0
        while self._running:
            t0 = time.monotonic()
            try:
                if not await self._ensure_connected():
                    self.reconnect_attempts += 1
                    logger.warning(
                        "Cannot connect to virtual-plc (%s:%s), retry #%d in %.1fs",
                        self.plc_host,
                        self.plc_port,
                        self.reconnect_attempts,
                        backoff,
                    )
                    await asyncio.sleep(backoff)
                    backoff = min(10.0, backoff * 1.8)
                    continue

                backoff = 1.0
                await self._poll_once()
                elapsed = time.monotonic() - t0
                await asyncio.sleep(max(0.05, self.poll_interval - elapsed))
            except asyncio.CancelledError:
                break
            except Exception as exc:
                self.connection_status = "RECONNECTING"
                self.reconnect_attempts += 1
                logger.warning("Modbus cycle error (%s); reconnecting in %.1fs...", exc, backoff)
                if self._client:
                    try:
                        self._client.close()
                    except Exception:
                        pass
                    self._client = None
                await asyncio.sleep(backoff)
                backoff = min(10.0, backoff * 1.8)
