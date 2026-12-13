"""Async Modbus TCP Server + 1 Hz Physics Loop + Fail-Safe Watchdog for Virtual PLC."""

from __future__ import annotations

import asyncio
import logging
import os
import time
from typing import Any

from pymodbus.server import ModbusTcpServer
from pymodbus.simulator import DataType, SimData, SimDevice

from physics_sim import PumpPhysicsSimulator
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
    FAULT_NORMAL,
    HR_AI_ANOMALY_SCORE,
    HR_AI_CONFIDENCE,
    HR_AI_FAULT_PRED,
    HR_AI_HEALTH_SCORE,
    HR_AI_RUL_SECONDS,
    HR_AI_TOP_SENSOR,
    HR_ML_HEARTBEAT,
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
    encode_u16,
)

logger = logging.getLogger("virtual-plc")

UNIT_ID = int(MODBUS_SPEC.get("unit_id", 1))


class VirtualPLCServer:
    """Runs the Modbus TCP server and synchronizes the 1 Hz physics digital twin."""

    def __init__(
        self,
        modbus_host: str | None = None,
        modbus_port: int | None = None,
        tick_interval: float = 1.0,
        sim_dt: float = 1.0,
        seed: int | None = None,
    ) -> None:
        self.modbus_host = modbus_host or os.getenv("MODBUS_HOST", "0.0.0.0")
        self.modbus_port = int(modbus_port or os.getenv("MODBUS_PORT", "5020"))
        self.tick_interval = tick_interval
        self.sim_dt = sim_dt

        self.sim = PumpPhysicsSimulator(seed=seed)
        self.plc_heartbeat: int = 0
        self.started_at: float = time.time()

        # ML heartbeat watchdog state
        self._last_ml_heartbeat: int = 0
        self._ml_seen_once: bool = False
        self._ml_stale_seconds: float = 0.0
        self.ml_watchdog_ok: bool = False
        self.local_failsafe_active: bool = False

        # Latest physics snapshot
        self.latest_snapshot: dict[str, Any] = {}
        self._lock = asyncio.Lock()

        # Modbus TCP Server (pymodbus 3.11+ SimDevice; instantiated inside start() when event loop is running)
        self._device = SimDevice(
            id=0,
            simdata=(
                [SimData(0, values=[False] * 32, datatype=DataType.BITS)],
                [SimData(0, values=[False] * 32, datatype=DataType.BITS)],
                [SimData(0, values=[0] * 64, datatype=DataType.REGISTERS)],
                [SimData(0, values=[0] * 64, datatype=DataType.REGISTERS)],
            ),
        )
        self._server: ModbusTcpServer | None = None
        self._server_task: asyncio.Task[None] | None = None
        self._loop_task: asyncio.Task[None] | None = None
        self._running = False

    async def start(self) -> None:
        if self._running:
            return
        self._running = True
        self._server = ModbusTcpServer(
            context=self._device,
            address=(self.modbus_host, self.modbus_port),
        )
        await self._initialize_datastore()
        self._server_task = asyncio.create_task(self._server.serve_forever())
        self._loop_task = asyncio.create_task(self._simulation_loop())
        logger.info(
            "Virtual PLC Modbus TCP server listening on %s:%s",
            self.modbus_host,
            self.modbus_port,
        )

    async def stop(self) -> None:
        self._running = False
        if self._loop_task:
            self._loop_task.cancel()
            try:
                await self._loop_task
            except asyncio.CancelledError:
                pass
            self._loop_task = None
        if self._server is not None:
            try:
                await self._server.shutdown()
            except Exception:
                pass
            self._server = None
        if self._server_task:
            self._server_task.cancel()
            try:
                await self._server_task
            except asyncio.CancelledError:
                pass
            self._server_task = None

    async def _initialize_datastore(self) -> None:
        init_hr = [0] * HR_TOTAL_COUNT
        init_hr[0] = encode_u16(self.sim.rpm, SENSOR_SCALES["rpm"])
        init_hr[1] = encode_u16(self.sim.temp, SENSOR_SCALES["temp"])
        init_hr[2] = encode_u16(self.sim.vib, SENSOR_SCALES["vib"])
        init_hr[3] = encode_u16(self.sim.press, SENSOR_SCALES["press"])
        init_hr[4] = encode_u16(self.sim.flow, SENSOR_SCALES["flow"])
        init_hr[5] = encode_u16(self.sim.curr, SENSOR_SCALES["curr"])
        init_hr[HR_PLC_FAULT_MODE] = self.sim.fault_mode
        init_hr[HR_PLC_HEARTBEAT] = 0
        init_hr[HR_PLC_STATE] = self.sim.state
        init_hr[HR_AI_HEALTH_SCORE] = 100
        init_hr[HR_AI_ANOMALY_SCORE] = 0
        init_hr[HR_AI_FAULT_PRED] = FAULT_NORMAL
        init_hr[HR_AI_CONFIDENCE] = 100
        init_hr[HR_AI_TOP_SENSOR] = 0
        init_hr[HR_AI_RUL_SECONDS] = RUL_NA_SENTINEL
        init_hr[HR_ML_HEARTBEAT] = 0
        init_hr[HR_RPM_SETPOINT] = encode_u16(self.sim.rpm_setpoint, 1)
        init_hr[HR_VALVE_OPENING_PCT] = encode_u16(self.sim.valve_opening_pct, 1)

        init_coils = [False] * COIL_TOTAL_COUNT
        init_coils[COIL_PUMP_RUN_CMD] = self.sim.state != STATE_STOPPED
        init_coils[COIL_AUTO_PROTECT_EN] = True

        await self._server.context.async_setValues(UNIT_ID, 3, 0, init_hr)
        await self._server.context.async_setValues(UNIT_ID, 1, 0, init_coils)

    async def _read_hr(self) -> list[int]:
        vals = await self._server.context.async_getValues(UNIT_ID, 3, 0, HR_TOTAL_COUNT)
        return [int(v) for v in vals]

    async def _read_coils(self) -> list[bool]:
        vals = await self._server.context.async_getValues(UNIT_ID, 1, 0, COIL_TOTAL_COUNT)
        return [bool(v) for v in vals]

    async def step_once(self) -> dict[str, Any]:
        """Execute a single synchronized PLC scan cycle."""
        async with self._lock:
            hr = await self._read_hr()
            coils = await self._read_coils()

            # 1. Process external setpoints written via Modbus / SCADA
            sp_rpm = float(hr[HR_RPM_SETPOINT])
            sp_valve = float(hr[HR_VALVE_OPENING_PCT])
            if 1200.0 <= sp_rpm <= 1550.0:
                self.sim.rpm_setpoint = sp_rpm
            if 20.0 <= sp_valve <= 100.0:
                self.sim.valve_opening_pct = sp_valve

            # 2. Check ML Heartbeat Watchdog
            ml_hb = hr[HR_ML_HEARTBEAT]
            if ml_hb != self._last_ml_heartbeat:
                self._last_ml_heartbeat = ml_hb
                self._ml_seen_once = True
                self._ml_stale_seconds = 0.0
                self.ml_watchdog_ok = True
            else:
                self._ml_stale_seconds += self.tick_interval
                if self._ml_stale_seconds > 5.0:
                    self.ml_watchdog_ok = False

            # 3. Process Control Coils & Safety Interlocks
            e_stop = coils[COIL_EMERGENCY_STOP]
            trip_reset = coils[COIL_TRIP_RESET_CMD]
            ai_auto_trip = coils[COIL_AI_AUTO_TRIP]
            pump_run_cmd = coils[COIL_PUMP_RUN_CMD]

            if e_stop:
                self.sim.command_trip()
                coils[COIL_PUMP_RUN_CMD] = False
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_PUMP_RUN_CMD, [False]
                )
            elif trip_reset:
                # Reset interlock: clear SAFE_IDLE or TRIPPED back to STARTING
                self.sim.command_reset_trip(clear_fault=False)
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_AI_AUTO_TRIP, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_TRIP_RESET_CMD, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_PUMP_RUN_CMD, [True]
                )
                self.local_failsafe_active = False
            else:
                if ai_auto_trip and self.sim.state in (STATE_RUNNING, STATE_STARTING):
                    self.sim.command_safe_idle()
                elif not pump_run_cmd and self.sim.state in (
                    STATE_RUNNING,
                    STATE_STARTING,
                    STATE_SAFE_IDLE,
                ):
                    self.sim.command_stop()
                elif pump_run_cmd and self.sim.state == STATE_STOPPED:
                    self.sim.command_start()

            # 4. Step physics digital twin
            snap = self.sim.step(dt=self.sim_dt)
            readings = snap["readings"]

            # 5. Local PLC Static Fail-Safe Fallback (active only when ML watchdog is lost)
            if not self.ml_watchdog_ok and self.sim.state == STATE_RUNNING:
                extreme_trip = (
                    readings["temp"] > 95.0
                    or readings["vib"] > 9.0
                    or readings["curr"] > 24.0
                )
                if extreme_trip:
                    self.local_failsafe_active = True
                    self.sim.command_trip()
                    snap["state"] = self.sim.state
                    await self._server.context.async_setValues(
                        UNIT_ID, 1, COIL_PUMP_RUN_CMD, [False]
                    )

            # 6. Increment PLC heartbeat & publish PLC-owned registers (40001..40009)
            self.plc_heartbeat = (self.plc_heartbeat + 1) % 65536
            plc_regs = [
                encode_u16(readings["rpm"], SENSOR_SCALES["rpm"]),
                encode_u16(readings["temp"], SENSOR_SCALES["temp"]),
                encode_u16(readings["vib"], SENSOR_SCALES["vib"]),
                encode_u16(readings["press"], SENSOR_SCALES["press"]),
                encode_u16(readings["flow"], SENSOR_SCALES["flow"]),
                encode_u16(readings["curr"], SENSOR_SCALES["curr"]),
                int(self.sim.fault_mode),
                int(self.plc_heartbeat),
                int(self.sim.state),
            ]
            await self._server.context.async_setValues(UNIT_ID, 3, 0, plc_regs)
            await self._server.context.async_setValues(
                UNIT_ID,
                1,
                COIL_STATIC_ALARM_ANY,
                [bool(snap["static_alarms"]["any_warning"])],
            )

            self.latest_snapshot = snap
            return snap

    async def _simulation_loop(self) -> None:
        while self._running:
            t0 = time.monotonic()
            try:
                await self.step_once()
            except Exception as exc:
                logger.exception("Error in PLC scan cycle: %s", exc)
            elapsed = time.monotonic() - t0
            await asyncio.sleep(max(0.05, self.tick_interval - elapsed))

    async def inject_fault(
        self,
        mode: int,
        severity: float = 1.0,
        ramp_speed: str = "normal",
    ) -> dict[str, Any]:
        async with self._lock:
            self.sim.set_fault(mode=mode, severity=severity, ramp_speed=ramp_speed)
            await self._server.context.async_setValues(
                UNIT_ID, 3, HR_PLC_FAULT_MODE, [int(self.sim.fault_mode)]
            )
            # If returning to NORMAL from SAFE_IDLE, keep interlock explicit unless reset
        return await self.get_state_snapshot()

    async def control_action(self, action: str, value: bool | None = None) -> dict[str, Any]:
        async with self._lock:
            if action == "start":
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_EMERGENCY_STOP, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_PUMP_RUN_CMD, [True]
                )
                if self.sim.state in (STATE_SAFE_IDLE, STATE_TRIPPED):
                    self.sim.command_reset_trip(clear_fault=False)
                    await self._server.context.async_setValues(
                        UNIT_ID, 1, COIL_AI_AUTO_TRIP, [False]
                    )
                else:
                    self.sim.command_start()
            elif action == "stop":
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_PUMP_RUN_CMD, [False]
                )
                self.sim.command_stop()
            elif action == "e_stop":
                active = True if value is None else bool(value)
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_EMERGENCY_STOP, [active]
                )
                if active:
                    self.sim.command_trip()
                    await self._server.context.async_setValues(
                        UNIT_ID, 1, COIL_PUMP_RUN_CMD, [False]
                    )
            elif action == "reset_trip":
                clear_fault = True if value is None else bool(value)
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_EMERGENCY_STOP, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_AI_AUTO_TRIP, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_TRIP_RESET_CMD, [False]
                )
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_PUMP_RUN_CMD, [True]
                )
                self.sim.command_reset_trip(clear_fault=clear_fault)
                self.local_failsafe_active = False
            elif action == "set_auto_protect":
                enabled = True if value is None else bool(value)
                await self._server.context.async_setValues(
                    UNIT_ID, 1, COIL_AUTO_PROTECT_EN, [enabled]
                )
            else:
                raise ValueError(f"Unsupported control action: {action}")
        return await self.get_state_snapshot()

    async def update_setpoints(
        self,
        rpm_setpoint: float | None = None,
        valve_opening_pct: float | None = None,
    ) -> dict[str, Any]:
        async with self._lock:
            self.sim.set_setpoints(
                rpm_setpoint=rpm_setpoint,
                valve_opening_pct=valve_opening_pct,
            )
            await self._server.context.async_setValues(
                UNIT_ID,
                3,
                HR_RPM_SETPOINT,
                [
                    encode_u16(self.sim.rpm_setpoint, 1),
                    encode_u16(self.sim.valve_opening_pct, 1),
                ],
            )
        return await self.get_state_snapshot()

    async def get_state_snapshot(self) -> dict[str, Any]:
        async with self._lock:
            hr = await self._read_hr()
            coils = await self._read_coils()

        readings = {
            key: decode_u16(hr[idx], SENSOR_SCALES[key])
            for idx, key in enumerate(SENSOR_KEYS)
        }
        fault_meta = FAULT_MODES.get(self.sim.fault_mode, FAULT_MODES[0])
        ai_fault_meta = FAULT_MODES.get(hr[HR_AI_FAULT_PRED], FAULT_MODES[99])

        return {
            "timestamp": time.time(),
            "uptime_sec": round(time.time() - self.started_at, 1),
            "plc_state": self.sim.state,
            "plc_state_label": STATE_LABELS.get(self.sim.state, "UNKNOWN"),
            "plc_heartbeat": hr[HR_PLC_HEARTBEAT],
            "ml_heartbeat": hr[HR_ML_HEARTBEAT],
            "ml_watchdog_ok": self.ml_watchdog_ok,
            "local_failsafe_active": self.local_failsafe_active,
            "fault": {
                "mode": self.sim.fault_mode,
                "key": fault_meta["key"],
                "label": fault_meta["label"],
                "severity": self.sim.fault_severity,
                "ramp_speed": self.sim.fault_ramp_speed,
                "elapsed_sec": round(self.sim.fault_elapsed, 1),
            },
            "setpoints": {
                "rpm_setpoint": hr[HR_RPM_SETPOINT],
                "valve_opening_pct": hr[HR_VALVE_OPENING_PCT],
            },
            "readings": readings,
            "ai_feedback": {
                "health_score": hr[HR_AI_HEALTH_SCORE],
                "anomaly_score": hr[HR_AI_ANOMALY_SCORE],
                "fault_pred": hr[HR_AI_FAULT_PRED],
                "fault_pred_label": ai_fault_meta["label"],
                "confidence": hr[HR_AI_CONFIDENCE],
                "top_sensor": hr[HR_AI_TOP_SENSOR],
                "rul_seconds": None if hr[HR_AI_RUL_SECONDS] == RUL_NA_SENTINEL else hr[HR_AI_RUL_SECONDS],
            },
            "static_alarms": self.latest_snapshot.get(
                "static_alarms",
                {
                    "any_warning": False,
                    "any_critical": False,
                    "warning_sensors": [],
                    "critical_sensors": [],
                },
            ),
            "modbus": {
                "unit_id": UNIT_ID,
                "holding_registers": hr,
                "coils": {
                    "PUMP_RUN_CMD": coils[COIL_PUMP_RUN_CMD],
                    "AI_WARNING_ALARM": coils[COIL_AI_WARNING_ALARM],
                    "AI_CRITICAL_ALARM": coils[COIL_AI_CRITICAL_ALARM],
                    "AI_AUTO_TRIP": coils[COIL_AI_AUTO_TRIP],
                    "AUTO_PROTECT_EN": coils[COIL_AUTO_PROTECT_EN],
                    "STATIC_ALARM_ANY": coils[COIL_STATIC_ALARM_ANY],
                    "TRIP_RESET_CMD": coils[COIL_TRIP_RESET_CMD],
                    "EMERGENCY_STOP": coils[COIL_EMERGENCY_STOP],
                },
            },
        }
