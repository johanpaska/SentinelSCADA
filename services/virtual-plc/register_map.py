"""Shared Modbus TCP register & coil specification loader and uint16 codecs."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

# Holding Register 0-based addresses (Modbus 40001..40018)
HR_PUMP_RPM = 0
HR_BEARING_TEMP = 1
HR_VIBRATION_RMS = 2
HR_DISCHARGE_PRESS = 3
HR_FLOW_RATE = 4
HR_MOTOR_CURRENT = 5
HR_PLC_FAULT_MODE = 6
HR_PLC_HEARTBEAT = 7
HR_PLC_STATE = 8
HR_AI_HEALTH_SCORE = 9
HR_AI_ANOMALY_SCORE = 10
HR_AI_FAULT_PRED = 11
HR_AI_CONFIDENCE = 12
HR_AI_TOP_SENSOR = 13
HR_AI_RUL_SECONDS = 14
HR_ML_HEARTBEAT = 15
HR_RPM_SETPOINT = 16
HR_VALVE_OPENING_PCT = 17
HR_TOTAL_COUNT = 18

# Coil 0-based addresses (Modbus 00001..00008)
COIL_PUMP_RUN_CMD = 0
COIL_AI_WARNING_ALARM = 1
COIL_AI_CRITICAL_ALARM = 2
COIL_AI_AUTO_TRIP = 3
COIL_AUTO_PROTECT_EN = 4
COIL_STATIC_ALARM_ANY = 5
COIL_TRIP_RESET_CMD = 6
COIL_EMERGENCY_STOP = 7
COIL_TOTAL_COUNT = 8

# PLC Operating States
STATE_STOPPED = 0
STATE_STARTING = 1
STATE_RUNNING = 2
STATE_SAFE_IDLE = 3
STATE_TRIPPED = 4

STATE_LABELS = {
    STATE_STOPPED: "STOPPED",
    STATE_STARTING: "STARTING",
    STATE_RUNNING: "RUNNING",
    STATE_SAFE_IDLE: "SAFE_IDLE",
    STATE_TRIPPED: "TRIPPED",
}

# Fault Mode Codes
FAULT_NORMAL = 0
FAULT_BEARING_WEAR = 1
FAULT_CAVITATION = 2
FAULT_COOLING_FOULING = 3
FAULT_SHAFT_OVERLOAD = 4
FAULT_VALVE_BLOCKAGE = 5
FAULT_SENSOR_FAULT = 6
FAULT_UNKNOWN_ANOMALY = 99

SENSOR_KEYS = ("rpm", "temp", "vib", "press", "flow", "curr")
SENSOR_SCALES = {
    "rpm": 1,
    "temp": 10,
    "vib": 100,
    "press": 100,
    "flow": 10,
    "curr": 10,
}

RUL_NA_SENTINEL = 65535


def _resolve_spec_path() -> Path:
    env_path = os.getenv("MODBUS_SPEC_PATH")
    candidates = []
    if env_path:
        candidates.append(Path(env_path))
    here = Path(__file__).resolve().parent
    candidates.extend(
        [
            here / "shared" / "modbus_spec.json",
            here.parent.parent / "shared" / "modbus_spec.json",
            Path("/app/shared/modbus_spec.json"),
        ]
    )
    for path in candidates:
        if path.is_file():
            return path
    raise FileNotFoundError(f"modbus_spec.json not found in {candidates}")


def load_modbus_spec() -> dict[str, Any]:
    with _resolve_spec_path().open("r", encoding="utf-8") as fh:
        return json.load(fh)


MODBUS_SPEC: dict[str, Any] = load_modbus_spec()
SENSOR_SPECS: dict[str, dict[str, Any]] = MODBUS_SPEC["sensors"]
FAULT_MODES: dict[int, dict[str, Any]] = {
    int(k): v for k, v in MODBUS_SPEC["fault_modes"].items()
}


def encode_u16(value: float, scale: int = 1) -> int:
    """Scale engineering value and clamp to 16-bit unsigned integer."""
    scaled = int(round(value * scale))
    return max(0, min(65535, scaled))


def decode_u16(raw: int, scale: int = 1) -> float:
    """Decode 16-bit unsigned integer back to engineering units."""
    if scale == 1:
        return float(raw)
    return round(raw / float(scale), 2)


def evaluate_static_alarms(readings: dict[str, float]) -> dict[str, Any]:
    """Evaluate traditional static ISO 10816-3 / OEM SCADA thresholds."""
    warnings: list[str] = []
    criticals: list[str] = []

    for key in SENSOR_KEYS:
        val = float(readings[key])
        spec = SENSOR_SPECS[key]
        crit_low = spec.get("crit_low")
        crit_high = spec.get("crit_high")
        warn_low = spec.get("warn_low")
        warn_high = spec.get("warn_high")

        is_crit = (crit_low is not None and val < crit_low) or (
            crit_high is not None and val > crit_high
        )
        is_warn = (warn_low is not None and val < warn_low) or (
            warn_high is not None and val > warn_high
        )
        if is_crit:
            criticals.append(key)
        if is_warn or is_crit:
            warnings.append(key)

    return {
        "any_warning": len(warnings) > 0,
        "any_critical": len(criticals) > 0,
        "warning_sensors": warnings,
        "critical_sensors": criticals,
    }
