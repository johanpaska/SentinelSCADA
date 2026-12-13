"""Industrial Centrifugal Pump & Heat-Exchanger Loop Physics Digital Twin.

Models PUMP-101, VLV-101, and HX-101 using:
- Pump Affinity Laws (Q ~ N, H ~ N^2, P ~ N^3)
- First-order thermal inertia (tau = 8s)
- PLC Operating State Machine (STOPPED, STARTING, RUNNING, SAFE_IDLE, TRIPPED)
- 6 realistic industrial fault modes with parameterized severity & ramp speed
"""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Any

import numpy as np

from register_map import (
    FAULT_BEARING_WEAR,
    FAULT_CAVITATION,
    FAULT_COOLING_FOULING,
    FAULT_NORMAL,
    FAULT_SENSOR_FAULT,
    FAULT_SHAFT_OVERLOAD,
    FAULT_VALVE_BLOCKAGE,
    STATE_RUNNING,
    STATE_SAFE_IDLE,
    STATE_STARTING,
    STATE_STOPPED,
    STATE_TRIPPED,
    evaluate_static_alarms,
)

RAMP_SPEED_MULTIPLIERS = {
    "slow": 0.6,
    "normal": 1.0,
    "fast": 1.8,
}


@dataclass
class PumpPhysicsSimulator:
    """Deterministic-seedable physics twin of PUMP-101 + VLV-101 + HX-101."""

    seed: int | None = None
    nominal_rpm: float = 1485.0
    nominal_flow: float = 132.0
    nominal_press: float = 4.50
    nominal_curr: float = 13.8
    idle_curr: float = 4.2
    nominal_temp: float = 61.0
    ambient_temp: float = 28.0
    nominal_vib: float = 1.65
    thermal_tau: float = 8.0

    # Controllable operating parameters
    rpm_setpoint: float = 1485.0
    valve_opening_pct: float = 100.0

    # Runtime states
    state: int = STATE_RUNNING
    fault_mode: int = FAULT_NORMAL
    fault_severity: float = 1.0
    fault_ramp_speed: str = "normal"
    fault_elapsed: float = 0.0
    tick: int = 0
    state_elapsed: float = 10.0

    # Continuous physical state variables
    rpm: float = 1485.0
    temp: float = 61.0
    vib: float = 1.65
    press: float = 4.50
    flow: float = 132.0
    curr: float = 13.8

    # Sensor fault latch
    _frozen_temp_value: float | None = field(default=None, init=False, repr=False)
    _rng: np.random.Generator = field(init=False, repr=False)

    def __post_init__(self) -> None:
        self._rng = np.random.default_rng(self.seed)
        if self.state == STATE_STOPPED:
            self.rpm = 0.0
            self.temp = self.ambient_temp
            self.vib = 0.08
            self.press = 0.0
            self.flow = 0.0
            self.curr = 0.0

    def set_fault(
        self,
        mode: int,
        severity: float = 1.0,
        ramp_speed: str = "normal",
    ) -> None:
        mode = int(mode)
        if mode not in range(0, 7):
            raise ValueError(f"Unsupported fault mode: {mode}")
        if ramp_speed not in RAMP_SPEED_MULTIPLIERS:
            raise ValueError(f"Unsupported ramp_speed: {ramp_speed}")

        self.fault_mode = mode
        self.fault_severity = float(np.clip(severity, 0.3, 1.2))
        self.fault_ramp_speed = ramp_speed
        self.fault_elapsed = 0.0
        self._frozen_temp_value = None

    def set_setpoints(
        self,
        rpm_setpoint: float | None = None,
        valve_opening_pct: float | None = None,
    ) -> None:
        if rpm_setpoint is not None:
            self.rpm_setpoint = float(np.clip(rpm_setpoint, 1200.0, 1550.0))
        if valve_opening_pct is not None:
            self.valve_opening_pct = float(np.clip(valve_opening_pct, 20.0, 100.0))

    def command_start(self) -> None:
        if self.state in (STATE_STOPPED,):
            self.state = STATE_STARTING
            self.state_elapsed = 0.0

    def command_stop(self) -> None:
        if self.state in (STATE_RUNNING, STATE_STARTING, STATE_SAFE_IDLE):
            self.state = STATE_STOPPED
            self.state_elapsed = 0.0

    def command_safe_idle(self) -> None:
        if self.state in (STATE_RUNNING, STATE_STARTING):
            self.state = STATE_SAFE_IDLE
            self.state_elapsed = 0.0

    def command_trip(self) -> None:
        self.state = STATE_TRIPPED
        self.state_elapsed = 0.0

    def command_reset_trip(self, clear_fault: bool = False) -> bool:
        """Reset from SAFE_IDLE or TRIPPED back to STARTING (or STOPPED if fault remains)."""
        if clear_fault:
            self.set_fault(FAULT_NORMAL)
        if self.state in (STATE_SAFE_IDLE, STATE_TRIPPED):
            self.state = STATE_STARTING
            self.state_elapsed = 0.0
            return True
        return False

    def _fault_progress(self, full_scale_seconds: float) -> float:
        mult = RAMP_SPEED_MULTIPLIERS.get(self.fault_ramp_speed, 1.0)
        return float(np.clip((self.fault_elapsed * mult) / max(full_scale_seconds, 1.0), 0.0, 1.0))

    def step(self, dt: float = 1.0) -> dict[str, Any]:
        """Advance physics simulation by dt seconds and return engineering snapshot."""
        self.tick += 1
        self.state_elapsed += dt
        if self.fault_mode != FAULT_NORMAL and self.state == STATE_RUNNING:
            self.fault_elapsed += dt

        # Diurnal / cyclic plant demand variation (+/- 3.2% over 180s period)
        load_factor = 1.0 + 0.032 * math.sin(2.0 * math.pi * self.tick / 180.0)
        valve_frac = self.valve_opening_pct / 100.0

        # 1. Target RPM based on PLC State Machine
        if self.state == STATE_STOPPED:
            target_rpm = 0.0
        elif self.state == STATE_TRIPPED:
            target_rpm = 0.0
        elif self.state == STATE_SAFE_IDLE:
            target_rpm = 600.0
        elif self.state == STATE_STARTING:
            target_rpm = self.rpm_setpoint
        else:  # STATE_RUNNING
            target_rpm = self.rpm_setpoint * (1.0 - 0.004 * (load_factor - 1.0))

        # Apply shaft overload RPM sag while running
        overload_p = 0.0
        if self.state == STATE_RUNNING and self.fault_mode == FAULT_SHAFT_OVERLOAD:
            overload_p = self._fault_progress(6.0)
            target_rpm -= 310.0 * overload_p * self.fault_severity

        # Smooth mechanical inertia for RPM ramp
        max_rpm_step = 320.0 * dt
        rpm_delta = float(np.clip(target_rpm - self.rpm, -max_rpm_step, max_rpm_step))
        self.rpm = max(0.0, self.rpm + rpm_delta)

        if self.state == STATE_STARTING and self.rpm >= 0.95 * self.rpm_setpoint:
            self.state = STATE_RUNNING
            self.state_elapsed = 0.0

        # Add tiny realistic encoder noise when rotating
        rpm_measured = (
            max(0.0, self.rpm + float(self._rng.normal(0.0, 2.2)))
            if self.rpm > 10.0
            else 0.0
        )

        # 2. Pump Affinity Laws Baseline
        r_n = self.rpm / self.nominal_rpm
        eff_valve = valve_frac

        # Valve blockage progressively restricts discharge opening
        blockage_p = 0.0
        if self.state == STATE_RUNNING and self.fault_mode == FAULT_VALVE_BLOCKAGE:
            blockage_p = self._fault_progress(22.0)
            eff_valve = max(0.18, valve_frac * (1.0 - 0.62 * blockage_p * self.fault_severity))

        if r_n < 0.02:
            eq_flow = 0.0
            eq_press = 0.0
            eq_curr = 0.0
            eq_vib = 0.08
            eq_temp = self.ambient_temp
        else:
            eq_flow = self.nominal_flow * r_n * (eff_valve**0.85) * load_factor
            eq_press = self.nominal_press * (r_n**2) * (1.0 + 0.55 * (1.0 - eff_valve))
            eq_curr = (
                self.idle_curr * min(1.0, r_n * 2.5)
                + (self.nominal_curr - self.idle_curr)
                * (r_n**3)
                * (0.72 + 0.28 * eff_valve)
                * load_factor
            )
            eq_vib = self.nominal_vib * (r_n**1.3) * (0.95 + 0.05 * load_factor)
            eq_temp = self.ambient_temp + (self.nominal_temp - self.ambient_temp) * (
                0.35 + 0.65 * (r_n**1.5) * load_factor
            )

        # 3. Apply Fault Physics Overlays (active during RUNNING)
        vib_noise_std = 0.09
        press_noise_std = 0.045
        flow_noise_std = 0.85
        curr_noise_std = 0.14
        temp_noise_std = 0.16

        if self.state == STATE_RUNNING:
            if self.fault_mode == FAULT_BEARING_WEAR:
                # Gradual mechanical degradation over ~36s -> ideal for Early Warning & RUL
                p = self._fault_progress(36.0)
                sev = self.fault_severity
                eq_vib += 6.6 * p * sev
                eq_temp += 34.0 * p * sev
                eq_curr += 2.1 * p * sev
                vib_noise_std = 0.12 + 0.20 * p

            elif self.fault_mode == FAULT_CAVITATION:
                # Rapid hydraulic instability: pressure drops & oscillates, flow drops, erratic vib
                p = self._fault_progress(7.0)
                sev = self.fault_severity
                osc = math.sin(self.tick * 1.9) * 0.42 * p * sev
                eq_press -= 1.65 * p * sev + osc
                eq_flow -= 46.0 * p * sev
                eq_vib += 4.6 * p * sev
                eq_curr -= 0.8 * p * sev
                press_noise_std = 0.05 + 0.38 * p * sev
                flow_noise_std = 1.0 + 4.8 * p * sev
                vib_noise_std = 0.12 + 0.85 * p * sev
                curr_noise_std = 0.16 + 1.35 * p * sev

            elif self.fault_mode == FAULT_COOLING_FOULING:
                # Pure thermal loop degradation: temp climbs steadily, hydraulics & vib stay normal
                p = self._fault_progress(30.0)
                sev = self.fault_severity
                eq_temp += 42.0 * p * sev
                eq_curr += 0.35 * p * sev

            elif self.fault_mode == FAULT_SHAFT_OVERLOAD:
                # Mechanical jam: high locked-rotor current spike (23-26 A), RPM sag, rapid heating
                sev = self.fault_severity
                eq_curr += 15.5 * overload_p * sev
                eq_temp += 29.0 * overload_p * sev
                eq_vib += 2.2 * overload_p * sev
                curr_noise_std = 0.25 + 0.55 * overload_p

            elif self.fault_mode == FAULT_VALVE_BLOCKAGE:
                # Dead-heading already applied via eff_valve -> extra thermal & slight vib rise
                sev = self.fault_severity
                eq_press += 0.75 * blockage_p * sev
                eq_curr += 3.4 * blockage_p * sev
                eq_temp += 13.0 * blockage_p * sev
                eq_vib += 1.25 * blockage_p * sev

        # 4. Dynamic Lag & Measurement Noise
        # First-order thermal inertia (tau = 8s)
        alpha_t = min(1.0, dt / self.thermal_tau)
        self.temp = self.temp + alpha_t * (eq_temp - self.temp)

        # Fast hydraulic/mechanical dynamics (tau = 1.5s)
        alpha_fast = min(1.0, dt / 1.5)
        self.flow = max(0.0, self.flow + alpha_fast * (eq_flow - self.flow))
        self.press = max(0.0, self.press + alpha_fast * (eq_press - self.press))
        self.curr = max(0.0, self.curr + alpha_fast * (eq_curr - self.curr))
        self.vib = max(0.05, self.vib + alpha_fast * (eq_vib - self.vib))

        measured_temp = self.temp + float(self._rng.normal(0.0, temp_noise_std))
        measured_vib = max(0.05, self.vib + float(self._rng.normal(0.0, vib_noise_std)))
        measured_press = max(0.0, self.press + float(self._rng.normal(0.0, press_noise_std)))
        measured_flow = max(0.0, self.flow + float(self._rng.normal(0.0, flow_noise_std)))
        measured_curr = max(0.0, self.curr + float(self._rng.normal(0.0, curr_noise_std)))

        # 5. RTD Sensor Fault Overlay (Instrument Fault: sudden jump + frozen flat signal)
        if self.state == STATE_RUNNING and self.fault_mode == FAULT_SENSOR_FAULT:
            if self._frozen_temp_value is None:
                self._frozen_temp_value = round(
                    self.temp + 19.5 * self.fault_severity, 1
                )
            measured_temp = self._frozen_temp_value

        readings = {
            "rpm": round(rpm_measured, 1),
            "temp": round(measured_temp, 1),
            "vib": round(measured_vib, 2),
            "press": round(measured_press, 2),
            "flow": round(measured_flow, 1),
            "curr": round(measured_curr, 1),
        }

        static_eval = (
            evaluate_static_alarms(readings)
            if self.state == STATE_RUNNING
            else {
                "any_warning": False,
                "any_critical": False,
                "warning_sensors": [],
                "critical_sensors": [],
            }
        )

        return {
            "tick": self.tick,
            "state": self.state,
            "fault_mode": self.fault_mode,
            "fault_severity": self.fault_severity,
            "fault_ramp_speed": self.fault_ramp_speed,
            "fault_elapsed": round(self.fault_elapsed, 1),
            "rpm_setpoint": round(self.rpm_setpoint, 1),
            "valve_opening_pct": round(self.valve_opening_pct, 1),
            "readings": readings,
            "static_alarms": static_eval,
        }
