"""FastAPI Control API (:8001) + Async Modbus TCP Server (:5020) for SentinelSCADA Virtual PLC."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from modbus_server import VirtualPLCServer
from register_map import MODBUS_SPEC, STATE_LABELS

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)

plc_server = VirtualPLCServer()


@asynccontextmanager
async def lifespan(_app: FastAPI):
    await plc_server.start()
    try:
        yield
    finally:
        await plc_server.stop()


app = FastAPI(
    title="SentinelSCADA Virtual PLC",
    version="2.0.0",
    description="Industrial Centrifugal Pump & Cooling Loop Physics Twin with Modbus TCP Server.",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class FaultRequest(BaseModel):
    mode: int = Field(..., ge=0, le=6, description="0=Normal, 1..6=Fault scenarios")
    severity: float = Field(default=1.0, ge=0.3, le=1.2)
    ramp_speed: Literal["slow", "normal", "fast"] = "normal"


class ControlRequest(BaseModel):
    action: Literal["start", "stop", "reset_trip", "e_stop", "set_auto_protect"]
    value: bool | None = None


class SetpointRequest(BaseModel):
    rpm_setpoint: float | None = Field(default=None, ge=1200.0, le=1550.0)
    valve_opening_pct: float | None = Field(default=None, ge=20.0, le=100.0)


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "service": "virtual-plc",
        "modbus_port": plc_server.modbus_port,
        "plc_state": plc_server.sim.state,
        "plc_state_label": STATE_LABELS.get(plc_server.sim.state, "UNKNOWN"),
        "plc_heartbeat": plc_server.plc_heartbeat,
        "ml_watchdog_ok": plc_server.ml_watchdog_ok,
        "local_failsafe_active": plc_server.local_failsafe_active,
    }


@app.get("/api/spec")
async def get_spec():
    return MODBUS_SPEC


@app.get("/api/state")
async def get_state():
    return await plc_server.get_state_snapshot()


@app.post("/api/fault")
async def inject_fault(req: FaultRequest):
    try:
        return await plc_server.inject_fault(
            mode=req.mode,
            severity=req.severity,
            ramp_speed=req.ramp_speed,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/control")
async def control_plc(req: ControlRequest):
    try:
        return await plc_server.control_action(action=req.action, value=req.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@app.post("/api/setpoint")
async def update_setpoint(req: SetpointRequest):
    return await plc_server.update_setpoints(
        rpm_setpoint=req.rpm_setpoint,
        valve_opening_pct=req.valve_opening_pct,
    )
