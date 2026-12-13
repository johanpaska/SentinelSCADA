# SentinelSCADA v2.0 — System Architecture Deep-Dive

## 1. Design Philosophy: Authentic IT–OT Separation
SentinelSCADA mirrors real industrial automation architecture rather than taking web-app shortcuts:
- **Modbus TCP (`:5020`) is the OT Source of Truth.** `frangoteam/FUXA` SCADA reads sensor telemetry and AI diagnostics directly from `virtual-plc` over standard Modbus Holding Registers (`40001–40018`) and Coils (`00001–00008`), never via REST.
- **Single Schema Contract (`shared/modbus_spec.json`).** All services derive register offsets, `uint16` scaling multipliers, ISO 10816-3 / OEM static thresholds, and state enumerations from one file, preventing address drift.
- **Fail-Safe OT Resilience.** A bidirectional heartbeat watchdog (`PLC_HEARTBEAT` `40008` ↔ `ML_HEARTBEAT` `40016`) allows the PLC to detect if `ml-engine` loses connectivity (> 5s stale heartbeat) and automatically fall back to local static safety trips, while `ml-engine` uses exponential-backoff auto-reconnect (`1s → 10s`).

## 2. Physics Digital Twin (`services/virtual-plc/`)
The simulated process unit (`TK-101 → PUMP-101 → VLV-101 → HX-101`) is governed by:
- **Pump Affinity Laws:** $Q \propto N$, $H \propto N^2$, $P \propto N^3$, modulated by discharge valve opening $v \in [0.2, 1.0]$ and a ±3.2% cyclic plant demand curve.
- **First-Order Thermal Inertia:** $\tau_T = 8\text{ s}$ ensures realistic heating/cooling dynamics rather than instantaneous jumps.
- **PLC State Machine:** `STOPPED (0) → STARTING (1) → RUNNING (2) → SAFE_IDLE (3) / TRIPPED (4)` with explicit interlock reset (`TRIP_RESET_CMD`) and hardware-style `EMERGENCY_STOP`.
- **6 Fault Physics Models:** `BEARING_WEAR`, `CAVITATION`, `COOLING_FOULING`, `SHAFT_OVERLOAD`, `VALVE_BLOCKAGE` (dead-heading), and `SENSOR_FAULT` (frozen/drifted RTD).

## 3. Predictive Maintenance & XAI Engine (`services/ml-engine/`)
1. **30 Physics-Informed Features:** 6 raw signals + 6 rolling means (10s) + 6 rolling standard deviations (10s, vital for Cavitation & Frozen RTD) + 6 rolling 5s slopes (vital for early drift detection) + 6 physics residuals (`hydraulic_power_kw`, `electrical_power_kw`, `efficiency_proxy`, `flow_per_rpm`, `head_per_rpm2`, `thermal_vib_index`).
2. **State-Aware Gate:** Startup blanking suppresses false alarms during normal start/stop ramps.
3. **Hybrid Anomaly Scoring:** Combines calibrated unsupervised `IsolationForest` (novelty detection) with supervised `RandomForestClassifier` fault posterior (`1 - P(NORMAL)`) smoothed via EWMA ($\alpha = 0.35$) and ISA-18.2 deadband hysteresis.
4. **Out-of-Distribution Fallback:** Low-confidence anomalies (`max_proba < 55%`) emit `UNKNOWN_ANOMALY (99)` instead of forcing an inaccurate fault label.
5. **Instrument Validation Guard:** When `SENSOR_FAULT (6)` is diagnosed with high confidence, `AI_WARNING_ALARM` notifies instrumentation technicians while mechanical `AI_AUTO_TRIP` is safely suppressed to avoid unnecessary plant downtime.
6. **RUL & XAI:** Linear health-slope regression estimates Remaining Useful Life (`AI_RUL_SECONDS`, `40015`), while 72% Z-magnitude + 28% Z-slope attribution explains per-sensor contributions and populates CMMS Work Orders in SQLite WAL.
