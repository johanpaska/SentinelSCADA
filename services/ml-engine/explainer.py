"""Explainable AI (XAI) Sensor Attribution, RUL Estimation & CMMS Maintenance Playbooks."""

from __future__ import annotations

from typing import Any, Sequence

import numpy as np

SENSOR_META = [
    {"id": 1, "key": "rpm", "tag": "PUMP_RPM", "label": "Motor Speed", "unit": "RPM"},
    {"id": 2, "key": "temp", "tag": "BEARING_TEMP", "label": "Bearing Temp", "unit": "°C"},
    {"id": 3, "key": "vib", "tag": "VIBRATION_RMS", "label": "Vibration RMS", "unit": "mm/s"},
    {"id": 4, "key": "press", "tag": "DISCHARGE_PRESS", "label": "Discharge Press", "unit": "Bar"},
    {"id": 5, "key": "flow", "tag": "FLOW_RATE", "label": "Flow Rate", "unit": "L/min"},
    {"id": 6, "key": "curr", "tag": "MOTOR_CURRENT", "label": "Motor Current", "unit": "A"},
]

FAULT_PLAYBOOKS: dict[int, dict[str, Any]] = {
    0: {
        "key": "NORMAL",
        "label": "Normal Operation",
        "priority": "INFO",
        "root_cause": "All 6 process sensors operate within nominal pump affinity curves.",
        "risk": "None — healthy steady-state cooling loop.",
        "actions": [
            "Continue automated 1 Hz predictive health monitoring.",
            "No manual intervention required.",
        ],
        "spare_parts": [],
        "suppress_auto_trip": False,
    },
    1: {
        "key": "BEARING_WEAR",
        "label": "Bearing Wear (Gradual Drift)",
        "priority": "P1-URGENT",
        "root_cause": "Progressive raceway fatigue / lubrication degradation on PUMP-101 drive-end bearing causing correlated RMS vibration & temperature rise.",
        "risk": "Catastrophic bearing seizure and shaft fracture if operated past ISO 10816 Zone D (> 7.1 mm/s).",
        "actions": [
            "Perform ultrasonic/FFT vibration spectrum check on DE & NDE bearing housings.",
            "Inspect bearing grease condition for metallic wear particles & regrease per OEM schedule.",
            "Schedule planned bearing replacement (SKF 6308-2Z) & laser shaft realignment.",
        ],
        "spare_parts": ["SKF 6308-2Z Bearing Kit", "High-Temp Polyurea Grease", "Mechanical Seal Kit"],
        "suppress_auto_trip": False,
    },
    2: {
        "key": "CAVITATION",
        "label": "Pump Cavitation (Hydraulic Instability)",
        "priority": "P1-URGENT",
        "root_cause": "Insufficient Net Positive Suction Head (NPSHa < NPSHr) or suction strainer blockage causing vapor bubble implosion.",
        "risk": "Rapid impeller pitting, seal face damage, and violent hydraulic vibration.",
        "actions": [
            "Check suction tank level and clean suction strainer ST-101 immediately.",
            "Verify suction isolation valve is 100% open and inspect for air ingress at flange gaskets.",
            "Reduce pump RPM setpoint temporarily until suction pressure stabilizes.",
        ],
        "spare_parts": ["Suction Strainer Basket", "EPDM Suction Flange Gasket"],
        "suppress_auto_trip": False,
    },
    3: {
        "key": "COOLING_FOULING",
        "label": "Heat-Exchanger Fouling (Thermal Overheat)",
        "priority": "P2-HIGH",
        "root_cause": "Scaling/fouling inside HX-101 tubes or secondary cooling water loss reducing heat rejection efficiency.",
        "risk": "Lubricant viscosity breakdown and accelerated thermal aging of motor windings & bearings.",
        "actions": [
            "Verify HX-101 secondary cooling water supply valve and temperature differential (Delta-T).",
            "Schedule chemical backflush / mechanical tube descaling on HX-101.",
            "Inspect bearing cooling jacket passages for mineral deposits.",
        ],
        "spare_parts": ["HX-101 Tube Gasket Set", "Descaling Chemical Kit"],
        "suppress_auto_trip": False,
    },
    4: {
        "key": "SHAFT_OVERLOAD",
        "label": "Shaft Overload (Mechanical Jam)",
        "priority": "P1-URGENT",
        "root_cause": "Mechanical binding, foreign debris inside impeller volute, or coupling misalignment causing locked-rotor overcurrent and RPM sag.",
        "risk": "Motor stator burnout, coupling shear, or tripped main MCC breaker.",
        "actions": [
            "Lockout/Tagout (LOTO) PUMP-101 main breaker before physical inspection.",
            "Manually bar pump shaft to check for binding or foreign object lodged in impeller.",
            "Inspect flexible coupling elastomer and verify motor phase resistance balance.",
        ],
        "spare_parts": ["Flexible Coupling Insert", "Impeller Wear Ring"],
        "suppress_auto_trip": False,
    },
    5: {
        "key": "VALVE_BLOCKAGE",
        "label": "Discharge Valve Blockage (Dead-Heading)",
        "priority": "P2-HIGH",
        "root_cause": "Discharge control valve VLV-101 jammed partially closed or downstream line obstruction driving dead-head pressure.",
        "risk": "Excessive radial thrust on shaft, relief valve lift, and fluid churning overheat.",
        "actions": [
            "Verify VLV-101 actuator position feedback (4-20 mA / limit switch) vs command setpoint.",
            "Inspect downstream check valve CV-101 and manifold for debris blockage.",
            "Test actuator pneumatic/electric supply and recalibrate valve positioner.",
        ],
        "spare_parts": ["VLV-101 Positioner Seal Kit", "Check Valve Disc"],
        "suppress_auto_trip": False,
    },
    6: {
        "key": "SENSOR_FAULT",
        "label": "RTD Sensor Fault (Frozen / Drift)",
        "priority": "P3-MEDIUM",
        "root_cause": "Bearing temperature RTD (TT-101) signal frozen or exhibiting non-physical jump while vibration, current, and hydraulics remain healthy.",
        "risk": "Loss of thermal visibility or nuisance false trip if treated as mechanical failure (Auto-Trip safely suppressed).",
        "actions": [
            "Verify RTD Pt100 resistance and 4-20 mA transmitter loop health at PLC analog input card.",
            "Cross-check bearing housing temperature manually using calibrated IR pyrometer.",
            "Replace faulty RTD probe / recalibrate transmitter during next maintenance window.",
        ],
        "spare_parts": ["Pt100 3-Wire RTD Probe", "4-20mA Head-Mount Transmitter"],
        "suppress_auto_trip": True,
    },
    99: {
        "key": "UNKNOWN_ANOMALY",
        "label": "Unknown / Novel Anomaly",
        "priority": "P2-HIGH",
        "root_cause": "Out-of-distribution multivariate deviation detected by Isolation Forest below fault-classifier confidence threshold.",
        "risk": "Unmodeled process disturbance or compound fault condition requiring engineer review.",
        "actions": [
            "Inspect top contributing sensors in the XAI Attribution chart immediately.",
            "Perform physical walkdown of PUMP-101, VLV-101, and HX-101 loop.",
            "Export CSV telemetry window and tag incident for future ML model retraining.",
        ],
        "spare_parts": [],
        "suppress_auto_trip": False,
    },
}


def compute_sensor_attribution(
    raw: np.ndarray,
    slopes: np.ndarray,
    baseline: dict[str, list[float]],
    readings_dict: dict[str, float],
    sensor_stds_window: np.ndarray | None = None,
) -> tuple[list[dict[str, Any]], int]:
    """Compute normalized per-sensor attribution percentages combining Z-score magnitude & slope."""
    mean_raw = np.asarray(baseline["mean_raw"], dtype=np.float64)
    std_raw = np.maximum(np.asarray(baseline["std_raw"], dtype=np.float64), 1e-3)
    std_slope = np.maximum(np.asarray(baseline["std_slope"], dtype=np.float64), 1e-3)

    z_mag = np.abs(raw - mean_raw) / std_raw
    z_slope = np.abs(slopes) / std_slope

    weights = 0.72 * z_mag + 0.28 * z_slope

    # Boost frozen-sensor attribution if temp window std collapses to ~0 while offset
    if sensor_stds_window is not None and sensor_stds_window[1] < 0.015 and z_mag[1] > 3.0:
        weights[1] *= 1.8

    total = float(np.sum(weights))
    if total <= 1e-6:
        pcts = np.full(6, 100.0 / 6.0)
    else:
        pcts = (weights / total) * 100.0

    items: list[dict[str, Any]] = []
    for i, meta in enumerate(SENSOR_META):
        items.append(
            {
                "id": meta["id"],
                "key": meta["key"],
                "tag": meta["tag"],
                "label": meta["label"],
                "unit": meta["unit"],
                "value": round(float(readings_dict[meta["key"]]), 2),
                "pct": round(float(pcts[i]), 1),
                "z_mag": round(float(z_mag[i]), 2),
                "z_slope": round(float(z_slope[i]), 2),
            }
        )

    items.sort(key=lambda x: x["pct"], reverse=True)
    top_sensor_id = int(items[0]["id"]) if items else 0
    return items, top_sensor_id


def estimate_rul_seconds(
    health_history: Sequence[float],
    current_health: float,
    critical_threshold: float = 35.0,
) -> int | None:
    """Estimate Remaining Useful Life (seconds to critical threshold) via linear health trend."""
    if current_health <= critical_threshold:
        return 0
    if current_health >= 90.0 or len(health_history) < 5:
        return None

    y = np.asarray(health_history[-10:], dtype=np.float64)
    x = np.arange(len(y), dtype=np.float64)
    slope = float(np.polyfit(x, y, 1)[0])  # health % per second

    if slope >= -0.20:
        return None

    rul = (current_health - critical_threshold) / abs(slope)
    return int(round(float(np.clip(rul, 0.0, 3600.0))))


def get_playbook(fault_pred: int) -> dict[str, Any]:
    return FAULT_PLAYBOOKS.get(int(fault_pred), FAULT_PLAYBOOKS[99])


def build_work_order_payload(
    incident_id: int,
    fault_pred: int,
    confidence: int,
    health_score: int,
    attribution: list[dict[str, Any]],
    auto_tripped: bool,
    lead_time_sec: float | None,
) -> dict[str, Any]:
    playbook = get_playbook(fault_pred)
    top_three = attribution[:3]
    summary_sensors = ", ".join(f"{s['label']} ({s['pct']}%)" for s in top_three)
    notes = (
        f"Auto-generated by SentinelSCADA PdM Engine. Health dropped to {health_score}% "
        f"(Confidence: {confidence}%). Primary contributors: {summary_sensors}."
    )
    if lead_time_sec is not None and lead_time_sec > 0:
        notes += f" AI early warning beat static SCADA threshold by {lead_time_sec:.1f}s."
    if auto_tripped:
        notes += " Closed-loop AI_AUTO_TRIP safely transitioned PUMP-101 to SAFE_IDLE."

    return {
        "incident_id": incident_id,
        "priority": playbook["priority"],
        "equipment_tag": "PUMP-101 / HX-101",
        "predicted_root_cause": f"{playbook['label']} — {playbook['root_cause']}",
        "sensor_evidence": top_three,
        "recommended_actions": playbook["actions"],
        "spare_parts": playbook["spare_parts"],
        "notes": notes,
    }
