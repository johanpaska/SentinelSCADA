# SentinelSCADA — Predictive Maintenance for Industrial Pumps

**How early can a maintenance team spot a worn bearing?** In three simulated bearing-wear runs, SentinelSCADA raised a warning **13.3 seconds earlier on average** than a fixed sensor threshold. [See the benchmark data](docs/benchmark.json).

I built this industrial informatics project to connect equipment monitoring with maintenance planning. A virtual PLC simulates a centrifugal pump and cooling loop. Every second, a Python service reads six sensors over Modbus TCP, estimates the likely fault and sends the result to a Next.js control room.

![Control room showing six live measurements, the cooling loop and pump health](docs/screenshots/overview.png)

## From alarm to work order

1. **Monitor the pump.** Open Overview and select Bearing Wear in the fault controls. Watch vibration rise as the health score falls.
2. **Investigate the alarm.** Open Diagnostics & Curves to compare the pump operating point, sensor deviations and event timeline.
3. **Hand over the repair.** Open Alarms & CMMS after a critical alarm or trip. Review the inspection checklist, mark the ticket in progress and filter for unresolved work. The handover count covers the latest 50 tickets.

![Bearing wear in the simulator with a changing vibration trend and trip events](docs/screenshots/diagnostics.png)

![Maintenance ticket with inspection steps and one urgent item in the shift handover](docs/screenshots/handover.png)

**What if the sensor fails?** In the frozen temperature sensor test, the system flagged an instrumentation fault and kept the virtual pump running. The [end-to-end test](scripts/verify_e2e.py) checks both this case and a bearing fault that stops the pump.

All measurements come from a software simulator with six fault modes. Timing reflects the simulated fault ramps. This educational project has no field validation and should run only on an isolated development machine.

[Architecture notes](docs/architecture.md) · [Register map](shared/modbus_spec.json) · [MIT license](LICENSE)

## System Architecture

```mermaid
flowchart LR
    subgraph OT["OT Layer — Modbus TCP (:5020)"]
        PLC["virtual-plc (pymodbus + Physics Twin)\nHR 40001-40018 | Coils 00001-00008"]
        FUXA["FUXA Web SCADA/HMI (:1881)\nISA-101 P&ID + Trends + Alarms"]
    end

    subgraph AI["AI & Data Layer (:8002)"]
        ML["ml-engine (1 Hz Closed-Loop Worker)\n30 Features -> IsoForest + RF + RUL + XAI"]
        DB[("SQLite WAL\nTelemetry, ISA-18.2 Incidents,\nCMMS Work Orders, Benchmarks")]
    end

    subgraph UI["Operator Control Room (:3000)"]
        WEB["Next.js Console\nSSE Stream + Fault Lab + Modbus Inspector + Scenario Runner"]
    end

    PLC <-->|"Modbus TCP (FC01/03/05/16)"| FUXA
    ML -->|"1. Read Sensors & State (40001-40009)"| PLC
    ML -->|"2. Write Health, RUL, Alarms & Auto-Trip (40010-40016, Coils)"| PLC
    ML <-->|"Persist & Query"| DB
    WEB <-->|"Control & Fault API (:8001)"| PLC
    WEB <-->|"SSE Stream + REST (:8002)"| ML
```

---

## Quick Start (Single Command)

### Option A — Full Docker Stack (Recommended: Modbus TCP + FUXA SCADA + ML + Next.js)
```bash
git clone https://github.com/johanpaska/SentinelSCADA.git SentinelSCADA
cd SentinelSCADA
docker compose up --build
```

| Service | URL / Port | Purpose |
| :--- | :--- | :--- |
| **AI Control Room (Next.js)** | `http://localhost:3000` | Live 1 Hz SSE Dashboard, Fault Lab, Guided Demo, Modbus Inspector, CMMS & Benchmarks |
| **FUXA Web SCADA / HMI** | `http://localhost:1881` | Optional HMI after importing the template and connecting to `virtual-plc:5020` via Modbus TCP |
| **ML Engine API & SSE** | `http://localhost:8002/docs` | FastAPI OpenAPI docs, `/api/stream`, `/api/metrics`, `/api/export/csv` |
| **Virtual PLC API** | `http://localhost:8001/docs` | Fault Injection, Setpoint, Start/Stop/E-Stop/Reset Control API |
| **Virtual PLC Modbus TCP** | `localhost:5020` (Unit ID `1`) | Raw Modbus TCP server (connectable from FUXA, QModMaster, pymodbus, Node-RED) |

### Option B — Local Python + Node Development (Without Docker)
Run each terminal from the repository root with the virtual environment activated.
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r services/virtual-plc/requirements.txt -r services/ml-engine/requirements.txt pytest

# Terminal 1 — Virtual PLC (:5020 Modbus TCP + :8001 API)
(cd services/virtual-plc && MODBUS_HOST=127.0.0.1 uvicorn main:app --host 127.0.0.1 --port 8001)

# Terminal 2 — ML Anomaly & PdM Engine (:8002 API + SSE)
(cd services/ml-engine && uvicorn main:app --host 127.0.0.1 --port 8002)

# Terminal 3 — Next.js Control Room (:3000)
(cd apps/web-console && npm ci && npm run dev)
```

### Option C — Browser-Only Static Showcase (Vercel / Cloudflare Pages)
Set `NEXT_PUBLIC_DEMO_MODE=static` when deploying `apps/web-console` to run the client-side physics & anomaly simulator directly in the browser with zero backend required.

---

## Machine Learning Benchmark Results

Evaluated automatically by [`services/ml-engine/benchmark_eval.py`](services/ml-engine/benchmark_eval.py) on **unseen hold-out simulation episodes** (separate RNG seeds, including normal pump warm-up and mid-run setpoint/valve load shifts):

| Metric | Measured Result | Target NFR |
| :--- | :---: | :---: |
| **7-Class Macro F1-Score** | **99.93%** | ≥ 93.0% |
| **Anomaly Detection ROC-AUC** | **1.0000** | ≥ 0.97 |
| **Anomaly Detection PR-AUC** | **1.0000** | — |
| **False Alarm Rate (Normal + Load Shifts)** | **0.65%** | < 1.0% |
| **CPU Inference Latency (p50 / p95 / p99)** | **9.82 / 12.20 / 14.74 ms** | p95 < 30 ms |
| **Automated Cold-Start Training Time (CPU)** | **0.93 s** | < 10 s |

### Early warning compared with fixed thresholds

Each row averages three runs. Time differences are calculated before rounding. The screenshots show a separate fast-ramp test.

| Fault Scenario | AI Warning | Static SCADA Warn | Static SCADA Critical | AI Lead vs Static Warn | AI Lead vs Static Crit |
| :--- | :---: | :---: | :---: | :---: | :---: |
| **Bearing Wear (Gradual Drift)** | **2.3 s** | 15.7 s | 31.0 s | **+13.3 s earlier** | **+28.7 s earlier** |
| **Cooling Fouling (Overheat)** | **3.0 s** | 17.0 s | 26.0 s | **+14.0 s earlier** | **+23.0 s earlier** |
| **Valve Blockage (Dead-Head)** | **2.7 s** | 10.7 s | 17.0 s | **+8.0 s earlier** | **+14.3 s earlier** |
| **Pump Cavitation** | **1.7 s** | 4.3 s | 8.3 s | **+2.7 s earlier** | **+6.7 s earlier** |
| **Shaft Overload (Jam)** | **2.0 s** | 2.0 s | 4.0 s | Same time | **+2.0 s earlier** |
| **RTD Sensor Fault (Frozen)** | **1.0 s** | 1.0 s | N/A | **Auto-Trip Safely Suppressed** | Prevents False Shutdown |

---

## Modbus TCP Register & Coil Map

Single source of truth: [`shared/modbus_spec.json`](shared/modbus_spec.json) (Unit ID = `1`, all decimals scaled to `uint16`).

### Holding Registers (`40001–40018`)
| 0-Idx | Modbus | Tag Name | Scale | Direction | Description |
| :---: | :---: | :--- | :---: | :---: | :--- |
| `0` | `40001` | `PUMP_RPM` | ×1 | PLC → All | Motor speed (RPM) |
| `1` | `40002` | `BEARING_TEMP` | ×10 | PLC → All | Bearing temperature (`625` = `62.5 °C`) |
| `2` | `40003` | `VIBRATION_RMS` | ×100 | PLC → All | ISO 10816-3 RMS vibration (`185` = `1.85 mm/s`) |
| `3` | `40004` | `DISCHARGE_PRESS` | ×100 | PLC → All | Discharge pressure (`450` = `4.50 Bar`) |
| `4` | `40005` | `FLOW_RATE` | ×10 | PLC → All | Cooling loop flow rate (`1320` = `132.0 L/min`) |
| `5` | `40006` | `MOTOR_CURRENT` | ×10 | PLC → All | 3-phase motor current (`138` = `13.8 A`) |
| `6` | `40007` | `PLC_FAULT_MODE` | ×1 | PLC → All | Active fault mode (`0`..`6`) |
| `7` | `40008` | `PLC_HEARTBEAT` | ×1 | PLC → All | PLC watchdog counter (`0–65535`) |
| `8` | `40009` | `PLC_STATE` | ×1 | PLC → All | `0=STOP, 1=START, 2=RUN, 3=SAFE_IDLE, 4=TRIP` |
| `9` | `40010` | `AI_HEALTH_SCORE` | ×1 | ML → PLC | Calibrated machine health (`0–100%`) |
| `10` | `40011` | `AI_ANOMALY_SCORE` | ×1 | ML → PLC | Normalized anomaly score (`0–100`) |
| `11` | `40012` | `AI_FAULT_PRED` | ×1 | ML → PLC | Predicted fault (`0–6`, `99=UNKNOWN_ANOMALY`) |
| `12` | `40013` | `AI_CONFIDENCE` | ×1 | ML → PLC | Classifier confidence (`0–100%`) |
| `13` | `40014` | `AI_TOP_SENSOR` | ×1 | ML → PLC | Primary XAI sensor (`1=RPM..6=CURR`) |
| `14` | `40015` | `AI_RUL_SECONDS` | ×1 | ML → PLC | Remaining Useful Life to Critical (`65535=N/A`) |
| `15` | `40016` | `ML_HEARTBEAT` | ×1 | ML → PLC | ML engine watchdog counter (`0–65535`) |
| `16` | `40017` | `RPM_SETPOINT` | ×1 | SCADA/UI → PLC | Target pump RPM (`1200–1550`) |
| `17` | `40018` | `VALVE_OPENING_PCT` | ×1 | SCADA/UI → PLC | Valve `VLV-101` opening (`20–100%`) |

### Coils (`00001–00008`)
| 0-Idx | Modbus | Tag Name | Direction | Description |
| :---: | :---: | :--- | :---: | :--- |
| `0` | `00001` | `PUMP_RUN_CMD` | SCADA/UI → PLC | `1` = Run, `0` = Normal Stop |
| `1` | `00002` | `AI_WARNING_ALARM` | ML → PLC | `1` when Health < 70% (deadband clear > 75%) |
| `2` | `00003` | `AI_CRITICAL_ALARM` | ML → PLC | `1` when Health < 40% (deadband clear > 48%) |
| `3` | `00004` | `AI_AUTO_TRIP` | ML → PLC | `1` when Auto-Protect=1 & Health < 35% ≥ 5s |
| `4` | `00005` | `AUTO_PROTECT_EN` | SCADA/UI → ML | `1` = Closed-loop trip armed, `0` = Advisory only |
| `5` | `00006` | `STATIC_ALARM_ANY` | PLC → All | `1` when any ISO/OEM static threshold violated |
| `6` | `00007` | `TRIP_RESET_CMD` | SCADA/UI → PLC | Pulse `1` to reset `SAFE_IDLE` / `TRIPPED` |
| `7` | `00008` | `EMERGENCY_STOP` | SCADA/UI → PLC | `1` = Immediate hardware-style E-Stop |

---

## FUXA Web SCADA / HMI
Import [`scada/fuxa/fuxa-project.json`](scada/fuxa/fuxa-project.json) inside FUXA Editor (`http://localhost:1881/editor`) for an instant ISA-101 P&ID view bound to `virtual-plc:5020`. See [`scada/fuxa/README.md`](scada/fuxa/README.md) for step-by-step instructions.

---

## Automated Verification & Testing
```bash
# Unit & live Modbus TCP + closed-loop ML integration tests (10 tests)
pytest -v services/virtual-plc/tests services/ml-engine/tests

# End-to-End verification against running live stack
python scripts/verify_e2e.py

# Frontend TypeScript & production build check
(cd apps/web-console && npm run typecheck && npm run build)
```

---

## License

[MIT](LICENSE) © 2026 Johan Paska
