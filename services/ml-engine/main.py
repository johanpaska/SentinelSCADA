"""FastAPI Server (:8002): 1 Hz SSE Telemetry Stream, ISA-18.2 Alarms, CMMS, Benchmark & Guided Demo."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from contextlib import asynccontextmanager
from typing import Any, Literal

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import PlainTextResponse, StreamingResponse
from pydantic import BaseModel

from benchmark_eval import run_and_save_benchmark
from storage import SentinelStorage
from worker import ClosedLoopMLWorker

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("ml-engine.api")

PLC_API_URL = os.getenv("PLC_API_URL", "http://127.0.0.1:8001").rstrip("/")

storage = SentinelStorage()
worker = ClosedLoopMLWorker(storage=storage)

# Guided Demo Orchestrator state (supports 3 curated industrial scenarios)
demo_state: dict[str, Any] = {
    "active": False,
    "scenario": "bearing_wear",
    "step_index": 0,
    "step_title": "Idle",
    "step_narrative": "",
    "started_at": None,
    "elapsed_sec": 0,
    "total_sec": 45,
}
_demo_task: asyncio.Task[None] | None = None


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await worker.start()
    try:
        yield
    finally:
        if _demo_task and not _demo_task.done():
            _demo_task.cancel()
        await worker.stop()
        storage.close()


app = FastAPI(
    title="SentinelSCADA ML Anomaly & PdM Engine",
    version="2.0.0",
    description="1 Hz Closed-Loop Predictive Maintenance Engine with XAI, RUL, ISA-18.2 & CMMS.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class WorkOrderUpdate(BaseModel):
    status: Literal["OPEN", "IN_PROGRESS", "RESOLVED"] | None = None
    notes: str | None = None


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "ml-engine",
        "model_loaded": bool(worker.bundle),
        "modbus_connection": worker.connection_status,
        "plc_target": f"{worker.plc_host}:{worker.plc_port}",
        "ml_heartbeat": worker.ml_heartbeat,
        "reconnect_attempts": worker.reconnect_attempts,
        "uptime_sec": round(time.time() - worker.started_at, 1),
    }


@app.get("/api/latest")
async def get_latest():
    if worker.latest_frame is None:
        return {"status": "initializing"}
    return {**worker.latest_frame, "guided_demo": _get_demo_status()}


@app.get("/api/stream")
async def stream_telemetry():
    queue = worker.subscribe()

    async def event_generator():
        try:
            if worker.latest_frame is not None:
                payload = {**worker.latest_frame, "guided_demo": _get_demo_status()}
                yield f"data: {json.dumps(payload)}\n\n"
            while True:
                try:
                    frame = await asyncio.wait_for(queue.get(), timeout=5.0)
                    payload = {**frame, "guided_demo": _get_demo_status()}
                    yield f"data: {json.dumps(payload)}\n\n"
                except asyncio.TimeoutError:
                    yield ": keepalive\n\n"
        finally:
            worker.unsubscribe(queue)

    return StreamingResponse(
        event_generator(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@app.get("/api/history")
async def get_history(minutes: int = Query(default=15, ge=1, le=1440)):
    return {"samples": storage.get_recent_telemetry(minutes=minutes)}


@app.get("/api/incidents")
async def list_incidents(limit: int = Query(default=50, ge=1, le=200)):
    return {"incidents": storage.list_incidents(limit=limit)}


@app.post("/api/incidents/{incident_id}/ack")
async def ack_incident(incident_id: int):
    updated = storage.acknowledge_incident(incident_id)
    if not updated:
        raise HTTPException(status_code=404, detail="Incident not found")
    return updated


@app.get("/api/work-orders")
async def list_work_orders(limit: int = Query(default=50, ge=1, le=200)):
    return {"work_orders": storage.list_work_orders(limit=limit)}


@app.patch("/api/work-orders/{wo_id}")
async def update_work_order(wo_id: int, req: WorkOrderUpdate):
    updated = storage.update_work_order(wo_id, status=req.status, notes=req.notes)
    if not updated:
        raise HTTPException(status_code=404, detail="Work order not found")
    return updated


@app.get("/api/metrics")
async def get_metrics():
    if not worker.metrics:
        raise HTTPException(status_code=503, detail="Metrics not ready yet")
    return worker.metrics


@app.post("/api/benchmark/run")
async def rerun_benchmark():
    if not worker.bundle:
        raise HTTPException(status_code=503, detail="ML model bundle not loaded")
    report = await asyncio.to_thread(run_and_save_benchmark, worker.bundle)
    worker.metrics = report
    storage.save_benchmark_run(report)
    return report


@app.get("/api/export/csv")
async def export_csv(minutes: int = Query(default=60, ge=1, le=1440)):
    csv_text = storage.export_telemetry_csv(minutes=minutes)
    return PlainTextResponse(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="sentinel-scada-telemetry.csv"'},
    )


def _get_demo_status() -> dict[str, Any]:
    out = dict(demo_state)
    if out["active"] and out["started_at"]:
        out["elapsed_sec"] = min(out["total_sec"], int(time.time() - out["started_at"]))
    return out


class GuidedDemoRequest(BaseModel):
    scenario: Literal["bearing_wear", "sensor_fault", "valve_blockage"] = "bearing_wear"


async def _run_guided_demo(scenario: str = "bearing_wear") -> None:
    """Multi-scenario scripted storyboard demonstrating closed-loop PdM, XAI & Instrument Validation."""
    global demo_state

    scenario_configs: dict[str, tuple[int, list[tuple[int, int, str, str, Any]]]] = {
        "bearing_wear": (
            45,
            [
                (
                    0,
                    1,
                    "Normal Baseline & Auto-Protect Armed",
                    "Resetting PUMP-101 to nominal operation (1485 RPM, Auto-Protect ON) to establish a clean baseline.",
                    lambda c: _plc_reset_normal(c),
                ),
                (
                    6,
                    2,
                    "Injecting Gradual Bearing Wear",
                    "Injecting progressive drive-end bearing degradation — sensors still look green to traditional SCADA thresholds.",
                    lambda c: c.post(
                        f"{PLC_API_URL}/api/fault",
                        json={"mode": 1, "severity": 1.0, "ramp_speed": "fast"},
                    ),
                ),
                (
                    14,
                    3,
                    "AI Early Warning & XAI Sensor Attribution",
                    "Hybrid IsoForest + rolling-slope features flag the anomaly early! Watch the live Lead-Time Counter & Radar Fingerprint.",
                    None,
                ),
                (
                    24,
                    4,
                    "Critical RUL Countdown & Static Threshold Breached",
                    "Vibration & Bearing Temp cross ISO 10816 Zone C/D. AI RUL counts down toward 0s while tracking critical streak.",
                    None,
                ),
                (
                    33,
                    5,
                    "Closed-Loop Auto-Trip Saves PUMP-101 & CMMS Ticket Created",
                    "ML Engine writes Coil 00004 (AI_AUTO_TRIP=1) via Modbus TCP -> PLC drops PUMP-101 to SAFE_IDLE & logs a CMMS ticket!",
                    None,
                ),
                (
                    43,
                    6,
                    "Bearing Wear Demo Complete — Ready for Operator Reset",
                    "Inspect Alarms & CMMS for the auto-generated ticket, or click Reset Trip to restart PUMP-101.",
                    None,
                ),
            ],
        ),
        "sensor_fault": (
            26,
            [
                (
                    0,
                    1,
                    "Normal Baseline & Auto-Protect Armed",
                    "Establishing nominal operation before testing Instrument Validation against a faulty RTD temperature sensor.",
                    lambda c: _plc_reset_normal(c),
                ),
                (
                    5,
                    2,
                    "Injecting Frozen RTD Sensor Fault (TT-101)",
                    "Bearing Temp jumps +19.5 °C and freezes flat (std=0) while Vibration, Flow, Pressure & Current stay 100% healthy.",
                    lambda c: c.post(
                        f"{PLC_API_URL}/api/fault",
                        json={"mode": 6, "severity": 1.0, "ramp_speed": "fast"},
                    ),
                ),
                (
                    11,
                    3,
                    "AI Classifies RTD Sensor Fault (Single-Axis Needle)",
                    "Watch the 6-Axis Radar Fingerprint spike ONLY on Bearing Temp while mechanical axes stay flat.",
                    None,
                ),
                (
                    17,
                    4,
                    "Instrument Validation Guard Suppresses False Auto-Trip!",
                    "Instead of shutting down a healthy pump, ML raises an advisory warning and suppresses mechanical Coil 00004 trip!",
                    None,
                ),
                (
                    24,
                    6,
                    "Sensor Fault Demo Complete — Restoring Normal",
                    "Clearing simulated RTD fault and returning TT-101 to normal operation.",
                    lambda c: c.post(
                        f"{PLC_API_URL}/api/fault",
                        json={"mode": 0, "severity": 1.0, "ramp_speed": "normal"},
                    ),
                ),
            ],
        ),
        "valve_blockage": (
            35,
            [
                (
                    0,
                    1,
                    "Nominal Operating Point on Pump H–Q Curve (BEP)",
                    "PUMP-101 operating right on the Best Efficiency Point (132 L/min, 4.50 Bar).",
                    lambda c: _plc_reset_normal(c),
                ),
                (
                    5,
                    2,
                    "Injecting Discharge Valve Blockage (Dead-Heading)",
                    "VLV-101 restricts downstream flow — watch Discharge Pressure climb while Flow Rate drops sharply!",
                    lambda c: c.post(
                        f"{PLC_API_URL}/api/fault",
                        json={"mode": 5, "severity": 1.0, "ramp_speed": "fast"},
                    ),
                ),
                (
                    13,
                    3,
                    "H–Q Operating Dot Shifts into Dead-Head Danger Zone",
                    "Look at the Pump Curve chart: the live operating point climbs UP & LEFT off the BEP into dead-heading.",
                    None,
                ),
                (
                    23,
                    5,
                    "Closed-Loop Protection Trips Before Relief Valve Lift",
                    "AI detects the inverse Pressure/Flow signature and transitions PUMP-101 safely to SAFE_IDLE.",
                    None,
                ),
                (
                    33,
                    6,
                    "Valve Blockage Demo Complete",
                    "Click Reset Trip or launch another scenario from the Guided Demo menu.",
                    None,
                ),
            ],
        ),
    }

    total_sec, steps = scenario_configs.get(scenario, scenario_configs["bearing_wear"])
    demo_state.update(
        {
            "active": True,
            "scenario": scenario,
            "started_at": time.time(),
            "elapsed_sec": 0,
            "total_sec": total_sec,
        }
    )

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            start_t = time.monotonic()
            for trigger_sec, idx, title, narrative, action_fn in steps:
                wait_for = trigger_sec - (time.monotonic() - start_t)
                if wait_for > 0:
                    await asyncio.sleep(wait_for)
                demo_state["step_index"] = idx
                demo_state["step_title"] = title
                demo_state["step_narrative"] = narrative
                if action_fn is not None:
                    try:
                        await action_fn(client)
                    except Exception as exc:
                        logger.warning("Guided demo action warning: %s", exc)
            await asyncio.sleep(2.5)
    except asyncio.CancelledError:
        pass
    finally:
        demo_state["active"] = False


async def _plc_reset_normal(client: httpx.AsyncClient) -> None:
    await client.post(f"{PLC_API_URL}/api/control", json={"action": "set_auto_protect", "value": True})
    await client.post(f"{PLC_API_URL}/api/control", json={"action": "reset_trip", "value": True})
    await client.post(f"{PLC_API_URL}/api/fault", json={"mode": 0, "severity": 1.0, "ramp_speed": "normal"})


@app.post("/api/demo/guided")
async def start_guided_demo(req: GuidedDemoRequest | None = None):
    global _demo_task
    scenario = req.scenario if req else "bearing_wear"
    if _demo_task and not _demo_task.done():
        _demo_task.cancel()
        try:
            await _demo_task
        except asyncio.CancelledError:
            pass
    _demo_task = asyncio.create_task(_run_guided_demo(scenario=scenario))
    await asyncio.sleep(0.1)
    return _get_demo_status()


@app.post("/api/demo/stop")
async def stop_guided_demo():
    global _demo_task
    if _demo_task and not _demo_task.done():
        _demo_task.cancel()
    demo_state["active"] = False
    return _get_demo_status()


@app.get("/api/demo/status")
async def get_demo_status():
    return _get_demo_status()
