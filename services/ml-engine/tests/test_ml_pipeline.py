"""Unit & closed-loop integration tests for SentinelSCADA ML Anomaly & PdM Engine."""

from __future__ import annotations

import asyncio
import sys
import tempfile
from pathlib import Path

ML_DIR = Path(__file__).resolve().parent.parent
PLC_DIR = ML_DIR.parent / "virtual-plc"
for p in (str(ML_DIR), str(PLC_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from explainer import compute_sensor_attribution, estimate_rul_seconds, get_playbook
from features import FEATURE_NAMES, RollingFeatureExtractor
from modbus_server import VirtualPLCServer
from register_map import (
    COIL_AI_AUTO_TRIP,
    COIL_AI_WARNING_ALARM,
    FAULT_BEARING_WEAR,
    FAULT_SENSOR_FAULT,
    STATE_SAFE_IDLE,
)
from storage import SentinelStorage
from train_pipeline import load_or_train_bundle
from worker import ClosedLoopMLWorker


def test_30_physics_informed_features():
    assert len(FEATURE_NAMES) == 30
    ext = RollingFeatureExtractor(window_size=10, slope_horizon=5)
    for i in range(12):
        feat, raw, slopes = ext.push(
            {
                "rpm": 1485.0,
                "temp": 60.0 + i * 0.5,
                "vib": 1.6 + i * 0.1,
                "press": 4.5,
                "flow": 132.0,
                "curr": 13.8,
            }
        )
    assert feat.shape == (30,)
    assert raw.shape == (6,)
    assert slopes.shape == (6,)
    assert abs(slopes[1] - 0.5) < 1e-6  # temp slope = +0.5 °C/s
    assert abs(slopes[2] - 0.1) < 1e-6  # vib slope = +0.1 mm/s/s
    assert feat[24] > 0.5  # hydraulic_power_kw > 0
    assert feat[25] > 5.0  # electrical_power_kw > 5 kW
    assert 0.05 < feat[26] < 0.5  # efficiency_proxy realistic


def test_ml_benchmark_targets_met():
    bundle, metrics = load_or_train_bundle()
    assert bundle["schema_version"] == "2.0"
    assert metrics["classification"]["macro_f1_pct"] >= 90.0
    assert metrics["anomaly_detection"]["roc_auc"] >= 0.96
    assert metrics["anomaly_detection"]["false_alarm_rate_pct"] <= 2.0
    assert metrics["latency_ms"]["p95"] < 40.0

    bw = next(r for r in metrics["lead_time_comparison"] if r["fault_key"] == "BEARING_WEAR")
    assert bw["t_ai_warning_sec"] is not None
    assert bw["lead_time_vs_static_warning_sec"] is not None
    assert bw["lead_time_vs_static_warning_sec"] >= 8.0


def test_xai_attribution_and_rul_estimator():
    baseline = {
        "mean_raw": [1485.0, 61.0, 1.65, 4.5, 132.0, 13.8],
        "std_raw": [6.0, 1.8, 0.15, 0.1, 2.5, 0.4],
        "std_slope": [2.0, 0.15, 0.05, 0.04, 0.8, 0.1],
    }
    raw = [1484.0, 74.0, 4.1, 4.48, 131.5, 14.5]
    slopes = [0.0, 0.45, 0.16, 0.0, 0.0, 0.05]
    readings = dict(zip(("rpm", "temp", "vib", "press", "flow", "curr"), raw))
    import numpy as np

    attr, top_id = compute_sensor_attribution(
        np.array(raw), np.array(slopes), baseline, readings
    )
    assert len(attr) == 6
    assert abs(sum(x["pct"] for x in attr) - 100.0) <= 0.6
    assert top_id in (2, 3)  # Bearing Temp or Vibration RMS must dominate

    # Declining health history -> finite positive RUL
    hist = [88.0, 84.0, 80.0, 76.0, 72.0, 68.0, 64.0, 60.0]
    rul = estimate_rul_seconds(hist, 60.0, critical_threshold=35.0)
    assert rul is not None
    assert 4 <= rul <= 9
    assert estimate_rul_seconds([96.0] * 10, 96.0) is None
    assert get_playbook(FAULT_SENSOR_FAULT)["suppress_auto_trip"] is True


def test_sqlite_wal_incidents_and_work_orders():
    with tempfile.TemporaryDirectory() as tmp:
        db = SentinelStorage(Path(tmp) / "test.db")
        try:
            inc_id = db.create_incident(
                severity="WARNING",
                fault_pred=FAULT_BEARING_WEAR,
                fault_label="Bearing Wear",
                confidence=91,
                health_score=64,
                top_sensors=[{"key": "vib", "pct": 55.0}],
                lead_time_sec=14.0,
            )
            ack = db.acknowledge_incident(inc_id)
            assert ack is not None and ack["status"] == "ACTIVE_ACK"
            db.clear_incident(inc_id)
            listed = db.list_incidents()
            assert listed[0]["status"] == "CLEARED"

            wo = db.create_work_order(
                {
                    "incident_id": inc_id,
                    "priority": "P1-URGENT",
                    "equipment_tag": "PUMP-101",
                    "predicted_root_cause": "Bearing Wear",
                    "sensor_evidence": [{"key": "vib", "pct": 55.0}],
                    "recommended_actions": ["Inspect bearing"],
                    "spare_parts": ["SKF 6308-2Z"],
                    "notes": "Test note",
                }
            )
            assert wo["ticket_code"].startswith("WO-")
            upd = db.update_work_order(wo["id"], status="IN_PROGRESS")
            assert upd is not None and upd["status"] == "IN_PROGRESS"
        finally:
            db.close()


def test_closed_loop_bearing_wear_autotrip_and_sensor_fault_guard():
    async def _run():
        with tempfile.TemporaryDirectory() as tmp:
            db = SentinelStorage(Path(tmp) / "closed_loop.db")
            plc = VirtualPLCServer(
                modbus_host="127.0.0.1",
                modbus_port=15031,
                tick_interval=0.08,
                seed=77,
            )
            worker = ClosedLoopMLWorker(
                plc_host="127.0.0.1",
                plc_port=15031,
                poll_interval=0.08,
                storage=db,
            )
            await plc.start()
            await worker.start()

            try:
                # 1. Warmup normal baseline (~12 ticks)
                await asyncio.sleep(1.1)
                assert worker.connection_status == "CONNECTED"
                assert worker.latest_frame is not None
                assert worker.latest_frame["ai"]["health_score"] >= 75

                # 2. Inject Bearing Wear (fast ramp) -> AI Warning -> Auto-Trip -> SAFE_IDLE + CMMS WO
                await plc.inject_fault(FAULT_BEARING_WEAR, severity=1.0, ramp_speed="fast")
                tripped = False
                for _ in range(70):
                    await asyncio.sleep(0.1)
                    snap = await plc.get_state_snapshot()
                    if snap["plc_state"] == STATE_SAFE_IDLE:
                        tripped = True
                        break
                assert tripped, "Expected closed-loop AI_AUTO_TRIP to transition PLC to SAFE_IDLE"
                wos = db.list_work_orders()
                assert len(wos) >= 1
                assert len(db.list_incidents()) >= 1

                # 3. Reset trip back to NORMAL & stabilize
                await plc.control_action("reset_trip", value=True)
                await asyncio.sleep(1.5)
                snap_ok = await plc.get_state_snapshot()
                assert snap_ok["modbus"]["coils"]["AI_AUTO_TRIP"] is False

                # 4. Inject RTD Sensor Fault -> Warning fires, but Auto-Trip is SUPPRESSED!
                await plc.inject_fault(FAULT_SENSOR_FAULT, severity=1.0, ramp_speed="fast")
                await asyncio.sleep(2.2)
                snap_sf = await plc.get_state_snapshot()
                assert snap_sf["plc_state"] != STATE_SAFE_IDLE, (
                    "RTD Sensor Fault should NOT trigger false mechanical Auto-Trip"
                )
            finally:
                await worker.stop()
                await plc.stop()
                db.close()

    asyncio.run(_run())
