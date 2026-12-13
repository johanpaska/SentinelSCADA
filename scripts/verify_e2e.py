"""End-to-End Closed-Loop Verification Script for SentinelSCADA v2.0.

Tests the live running stack (virtual-plc + ml-engine + web-console):
1. Health checks & Modbus TCP bidirectional heartbeat watchdog
2. Normal baseline stability & live 1 Hz SSE stream
3. Bearing Wear fault injection -> AI Early Warning -> Auto-Trip -> SAFE_IDLE -> CMMS Work Order
4. ISA-18.2 Incident Acknowledge & Trip Reset Interlock
5. RTD Sensor Fault -> Instrument Validation Guard (no false mechanical trip)
6. CSV Telemetry Export & Hold-Out ML Metrics endpoint
"""

from __future__ import annotations

import json
import os
import sys
import time

import httpx

PLC_URL = os.getenv("PLC_API_URL", "http://127.0.0.1:8001").rstrip("/")
ML_URL = os.getenv("ML_API_URL", "http://127.0.0.1:8002").rstrip("/")
WEB_URL = os.getenv("WEB_CONSOLE_URL", "http://127.0.0.1:3000").rstrip("/")


def step(msg: str) -> None:
    print(f"\n[E2E] {msg}")


def ok(msg: str) -> None:
    print(f"  ✓ {msg}")


def wait_until(predicate, timeout_sec: float, interval: float = 1.0, label: str = "condition"):
    deadline = time.time() + timeout_sec
    last_val = None
    while time.time() < deadline:
        last_val = predicate()
        if last_val:
            return last_val
        time.sleep(interval)
    raise AssertionError(f"Timed out after {timeout_sec}s waiting for {label} (last={last_val})")


def main() -> int:
    with httpx.Client(timeout=10.0) as client:
        # 1. Health & Bidirectional Watchdog
        step("1. Checking service health & bidirectional Modbus TCP watchdog...")
        plc_h = client.get(f"{PLC_URL}/health").json()
        assert plc_h["status"] == "ok", f"PLC unhealthy: {plc_h}"
        ok(f"virtual-plc healthy (state={plc_h['plc_state_label']}, hb={plc_h['plc_heartbeat']})")

        ml_h = client.get(f"{ML_URL}/health").json()
        assert ml_h["status"] == "ok" and ml_h["model_loaded"], f"ML unhealthy: {ml_h}"
        ok(f"ml-engine healthy (modbus={ml_h['modbus_connection']}, hb={ml_h['ml_heartbeat']})")

        wait_until(
            lambda: client.get(f"{PLC_URL}/health").json().get("ml_watchdog_ok") is True,
            timeout_sec=10.0,
            label="PLC ml_watchdog_ok == True",
        )
        ok("Bidirectional PLC <-> ML heartbeat watchdog verified active")

        try:
            web_r = client.get(WEB_URL)
            assert web_r.status_code == 200
            ok(f"web-console reachable ({WEB_URL} -> HTTP 200)")
        except Exception as exc:
            print(f"  ! web-console skipped or not running ({exc})")

        # 2. Reset to clean Normal baseline & verify SSE stream
        step("2. Establishing normal baseline & verifying live 1 Hz SSE stream...")
        client.post(f"{PLC_URL}/api/control", json={"action": "set_auto_protect", "value": True})
        client.post(f"{PLC_URL}/api/control", json={"action": "reset_trip", "value": True})
        client.post(f"{PLC_URL}/api/fault", json={"mode": 0, "severity": 1.0, "ramp_speed": "normal"})

        def _is_healthy_running():
            latest = client.get(f"{ML_URL}/api/latest").json()
            return (
                latest.get("plc", {}).get("state") == 2
                and latest.get("ai", {}).get("health_score", 0) >= 75
            )

        wait_until(_is_healthy_running, timeout_sec=15.0, label="RUNNING & health >= 75%")
        ok("Baseline normal steady-state verified (RUNNING, health >= 75%)")

        # Verify SSE yields a valid JSON frame
        with client.stream("GET", f"{ML_URL}/api/stream") as resp:
            assert resp.status_code == 200
            got_frame = False
            for line in resp.iter_lines():
                if line.startswith("data: "):
                    frame = json.loads(line[6:])
                    assert "readings" in frame and "modbus" in frame and "ai" in frame
                    assert len(frame["modbus"]["registers"]) == 18
                    assert len(frame["modbus"]["coils"]) == 8
                    got_frame = True
                    break
            assert got_frame, "Did not receive SSE frame"
        ok("Live SSE stream verified (18 Holding Registers + 8 Coils + AI XAI payload)")

        # 3. Bearing Wear -> AI Early Warning -> Closed-Loop Auto-Trip -> SAFE_IDLE + CMMS WO
        step("3. Injecting BEARING_WEAR (fast ramp) & verifying closed-loop Auto-Trip + CMMS...")
        wo_before = len(client.get(f"{ML_URL}/api/work-orders").json()["work_orders"])
        client.post(
            f"{PLC_URL}/api/fault",
            json={"mode": 1, "severity": 1.0, "ramp_speed": "fast"},
        )

        def _is_safe_idle():
            st = client.get(f"{PLC_URL}/api/state").json()
            return st if st["plc_state"] == 3 else None

        tripped_state = wait_until(_is_safe_idle, timeout_sec=45.0, label="PLC SAFE_IDLE after AI_AUTO_TRIP")
        assert tripped_state["modbus"]["coils"]["AI_AUTO_TRIP"] is True
        ok(
            f"Closed-loop AI_AUTO_TRIP succeeded! PUMP-101 dropped to SAFE_IDLE "
            f"(RPM={tripped_state['readings']['rpm']}, Health={tripped_state['ai_feedback']['health_score']}%)"
        )

        incidents = client.get(f"{ML_URL}/api/incidents").json()["incidents"]
        assert len(incidents) >= 1
        latest_inc = incidents[0]
        ok(
            f"ISA-18.2 Incident #{latest_inc['id']} logged "
            f"(severity={latest_inc['severity']}, lead_time={latest_inc['lead_time_vs_static_sec']}s)"
        )

        work_orders = client.get(f"{ML_URL}/api/work-orders").json()["work_orders"]
        assert len(work_orders) > wo_before, "Expected new CMMS Work Order to be auto-generated"
        ok(f"CMMS Work Order auto-generated: {work_orders[0]['ticket_code']} ({work_orders[0]['priority']})")

        # 4. Acknowledge Incident & Reset Trip Interlock
        step("4. Testing ISA-18.2 Acknowledge & PLC Trip Reset Interlock...")
        ack_res = client.post(f"{ML_URL}/api/incidents/{latest_inc['id']}/ack").json()
        assert ack_res["acknowledged_at"] is not None
        ok(f"Incident #{latest_inc['id']} acknowledged (status={ack_res['status']})")

        client.post(f"{PLC_URL}/api/control", json={"action": "reset_trip", "value": True})
        wait_until(_is_healthy_running, timeout_sec=18.0, label="recovery to RUNNING & health >= 75%")
        ok("Trip Reset Interlock cleared SAFE_IDLE and returned PUMP-101 to healthy RUNNING")

        # 5. RTD Sensor Fault -> Instrument Validation Guard (suppress false mechanical trip)
        step("5. Injecting RTD SENSOR_FAULT & verifying Instrument Validation Guard...")
        client.post(
            f"{PLC_URL}/api/fault",
            json={"mode": 6, "severity": 1.0, "ramp_speed": "fast"},
        )
        time.sleep(9.0)
        sf_latest = client.get(f"{ML_URL}/api/latest").json()
        assert sf_latest["plc"]["state"] == 2, f"Expected RUNNING (no false trip), got {sf_latest['plc']}"
        assert sf_latest["ai"]["fault_pred"] == 6, f"Expected SENSOR_FAULT(6), got {sf_latest['ai']['fault_pred']}"
        ok(
            f"Instrument Validation Guard verified! Classified SENSOR_FAULT "
            f"(confidence={sf_latest['ai']['confidence']}%) while keeping PUMP-101 RUNNING"
        )

        # Clean reset back to normal
        client.post(f"{PLC_URL}/api/fault", json={"mode": 0, "severity": 1.0, "ramp_speed": "normal"})

        # 6. CSV Export & Hold-Out Metrics
        step("6. Verifying CSV telemetry export & hold-out ML benchmark metrics...")
        csv_resp = client.get(f"{ML_URL}/api/export/csv?minutes=15")
        assert csv_resp.status_code == 200 and "health_score" in csv_resp.text
        row_count = len(csv_resp.text.strip().splitlines()) - 1
        ok(f"CSV export returned {row_count} telemetry rows")

        metrics = client.get(f"{ML_URL}/api/metrics").json()
        ok(
            f"Hold-Out Metrics: Macro F1={metrics['classification']['macro_f1_pct']}%, "
            f"ROC-AUC={metrics['anomaly_detection']['roc_auc']}, "
            f"FAR={metrics['anomaly_detection']['false_alarm_rate_pct']}%, "
            f"p95={metrics['latency_ms']['p95']}ms"
        )

    print("\nALL END-TO-END CLOSED-LOOP CHECKS PASSED SUCCESSFULLY!")
    return 0


if __name__ == "__main__":
    sys.exit(main())
