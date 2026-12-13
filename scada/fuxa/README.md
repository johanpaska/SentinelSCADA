# FUXA Web SCADA / HMI Integration Guide

SentinelSCADA ships with a ready-to-import **ISA-101 High-Performance HMI** project template in [`fuxa-project.json`](./fuxa-project.json).

## What Is Pre-Configured Inside `fuxa-project.json`
1. **Modbus TCP Device (`PLC_PUMP_101`):**
   - Host: `virtual-plc:5020` (Unit ID = `1`, Polling = `1000 ms`)
   - Mapped to all **18 Holding Registers (`40001`–`40018`)** with exact engineering scale factors (`×0.1` for Temp/Flow/Current, `×0.01` for Vibration/Pressure) and all **8 Coils (`00001`–`00008`)**.
2. **Main P&ID View (`PUMP-101_Cooling_Loop`):**
   - Process schematic: Suction Tank `TK-101` → Centrifugal Pump `PUMP-101` → Control Valve `VLV-101` → Heat Exchanger `HX-101`.
   - Live sensor readouts, AI Health Score & RUL gauges, and ISA-18.2 alarm indicator lamps (`AI_WARNING_ALARM`, `AI_CRITICAL_ALARM`, `AI_AUTO_TRIP`, `STATIC_ALARM_ANY`).
   - Direct Modbus Coil control buttons: `PUMP_RUN_CMD`, `AUTO_PROTECT_EN`, `TRIP_RESET_CMD`, and `EMERGENCY_STOP`.
3. **SCADA Alarms & Trends:**
   - Pre-bound alarm definitions for AI Warning, AI Critical, AI Auto-Trip, and Static ISO 10816 Vibration/Temperature limits.

## How to Load into FUXA (`http://localhost:1881`)
1. Start the stack with `docker compose up --build`.
2. Open FUXA at `http://localhost:1881/editor`.
3. Click the top-left menu (**Project** → **Open / Import Project**) and select `scada/fuxa/fuxa-project.json` from this repository.
4. Click **Save** and switch to **Home / Runtime View** (`http://localhost:1881/home`) to watch live 1 Hz Modbus TCP data from `virtual-plc:5020`!

> **Running FUXA locally outside Docker?** Open **Devices → `PLC_PUMP_101`** in FUXA Editor and change the address from `virtual-plc:5020` to `127.0.0.1:5020`.
