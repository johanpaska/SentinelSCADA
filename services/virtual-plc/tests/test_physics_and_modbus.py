"""Unit & live Modbus TCP integration tests for SentinelSCADA Virtual PLC."""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import pytest
from pymodbus.client import AsyncModbusTcpClient

PLC_DIR = Path(__file__).resolve().parent.parent
if str(PLC_DIR) not in sys.path:
    sys.path.insert(0, str(PLC_DIR))

from modbus_server import VirtualPLCServer
from physics_sim import PumpPhysicsSimulator
from register_map import (
    COIL_AI_AUTO_TRIP,
    COIL_AI_WARNING_ALARM,
    COIL_EMERGENCY_STOP,
    COIL_TRIP_RESET_CMD,
    FAULT_BEARING_WEAR,
    FAULT_CAVITATION,
    FAULT_COOLING_FOULING,
    FAULT_NORMAL,
    FAULT_SENSOR_FAULT,
    FAULT_SHAFT_OVERLOAD,
    FAULT_VALVE_BLOCKAGE,
    HR_AI_HEALTH_SCORE,
    HR_ML_HEARTBEAT,
    HR_PLC_HEARTBEAT,
    HR_PLC_STATE,
    STATE_RUNNING,
    STATE_SAFE_IDLE,
    STATE_STOPPED,
    STATE_TRIPPED,
    decode_u16,
    encode_u16,
)


def test_uint16_encoding_and_clamping():
    assert encode_u16(62.5, 10) == 625
    assert decode_u16(625, 10) == 62.5
    assert encode_u16(1.85, 100) == 185
    assert decode_u16(185, 100) == 1.85
    assert encode_u16(-5.0, 10) == 0
    assert encode_u16(99999.0, 10) == 65535


def test_normal_operation_within_nominal_bounds():
    sim = PumpPhysicsSimulator(seed=42)
    for _ in range(60):
        snap = sim.step(1.0)
        r = snap["readings"]
        assert 1455.0 <= r["rpm"] <= 1515.0
        assert 55.0 <= r["temp"] <= 68.0
        assert 1.0 <= r["vib"] <= 2.4
        assert 4.1 <= r["press"] <= 4.9
        assert 122.0 <= r["flow"] <= 142.0
        assert 12.0 <= r["curr"] <= 15.5
        assert not snap["static_alarms"]["any_warning"]


def test_all_six_fault_physics_signatures():
    # 1. Bearing Wear: high vib & temp, stable flow/press
    sim = PumpPhysicsSimulator(seed=1)
    sim.set_fault(FAULT_BEARING_WEAR, severity=1.0)
    for _ in range(40):
        snap = sim.step(1.0)
    assert snap["readings"]["vib"] > 6.5
    assert snap["readings"]["temp"] > 85.0
    assert snap["readings"]["flow"] > 120.0

    # 2. Cavitation: low pressure & flow, high erratic vib
    sim = PumpPhysicsSimulator(seed=2)
    sim.set_fault(FAULT_CAVITATION, severity=1.0)
    for _ in range(15):
        snap = sim.step(1.0)
    assert snap["readings"]["press"] < 3.5
    assert snap["readings"]["flow"] < 100.0
    assert snap["readings"]["vib"] > 4.5

    # 3. Cooling Fouling: high temp, normal vib & flow
    sim = PumpPhysicsSimulator(seed=3)
    sim.set_fault(FAULT_COOLING_FOULING, severity=1.0)
    for _ in range(38):
        snap = sim.step(1.0)
    assert snap["readings"]["temp"] > 88.0
    assert snap["readings"]["vib"] < 2.6
    assert snap["readings"]["flow"] > 120.0

    # 4. Shaft Overload: high current, low RPM & flow
    sim = PumpPhysicsSimulator(seed=4)
    sim.set_fault(FAULT_SHAFT_OVERLOAD, severity=1.0)
    for _ in range(15):
        snap = sim.step(1.0)
    assert snap["readings"]["curr"] > 20.0
    assert snap["readings"]["rpm"] < 1300.0
    assert snap["readings"]["flow"] < 115.0

    # 5. Valve Blockage: HIGH discharge pressure + LOW flow (dead-heading!)
    sim = PumpPhysicsSimulator(seed=5)
    sim.set_fault(FAULT_VALVE_BLOCKAGE, severity=1.0)
    for _ in range(28):
        snap = sim.step(1.0)
    assert snap["readings"]["press"] > 5.8
    assert snap["readings"]["flow"] < 85.0

    # 6. Sensor Fault: frozen elevated temp (zero variance), healthy vib/flow/press
    sim = PumpPhysicsSimulator(seed=6)
    sim.set_fault(FAULT_SENSOR_FAULT, severity=1.0)
    temps = []
    for _ in range(12):
        snap = sim.step(1.0)
        temps.append(snap["readings"]["temp"])
    assert len(set(temps)) == 1  # frozen completely flat!
    assert temps[0] > 76.0
    assert snap["readings"]["vib"] < 2.5
    assert snap["readings"]["flow"] > 120.0


def test_state_machine_transitions():
    sim = PumpPhysicsSimulator(seed=7, state=STATE_STOPPED)
    snap = sim.step(1.0)
    assert snap["readings"]["rpm"] == 0.0
    sim.command_start()
    for _ in range(8):
        snap = sim.step(1.0)
    assert sim.state == STATE_RUNNING
    assert snap["readings"]["rpm"] > 1400.0
    sim.command_safe_idle()
    for _ in range(5):
        snap = sim.step(1.0)
    assert sim.state == STATE_SAFE_IDLE
    assert 580.0 <= snap["readings"]["rpm"] <= 620.0
    sim.command_trip()
    for _ in range(4):
        snap = sim.step(1.0)
    assert sim.state == STATE_TRIPPED
    assert snap["readings"]["rpm"] == 0.0


def test_live_modbus_tcp_closed_loop_and_interlocks():
    async def _run():
        plc = VirtualPLCServer(
            modbus_host="127.0.0.1",
            modbus_port=15029,
            tick_interval=0.1,
            seed=10,
        )
        await plc.start()
        await asyncio.sleep(0.35)

        client = AsyncModbusTcpClient("127.0.0.1", port=15029)
        connected = await client.connect()
        assert connected

        try:
            # Verify PLC registers are live and heartbeat increments
            rr1 = await client.read_holding_registers(0, count=18, device_id=1)
            assert not rr1.isError()
            hb1 = rr1.registers[HR_PLC_HEARTBEAT]
            assert rr1.registers[0] > 1400  # PUMP_RPM
            await asyncio.sleep(0.25)
            rr2 = await client.read_holding_registers(0, count=18, device_id=1)
            assert rr2.registers[HR_PLC_HEARTBEAT] > hb1

            # ML writes AI_HEALTH_SCORE, ML_HEARTBEAT, and AI_WARNING_ALARM
            await client.write_registers(HR_AI_HEALTH_SCORE, [45, 55, 1, 92, 3, 25, 1], device_id=1)
            await client.write_coil(COIL_AI_WARNING_ALARM, True, device_id=1)
            await asyncio.sleep(0.25)
            assert plc.ml_watchdog_ok is True

            # ML triggers AI_AUTO_TRIP -> PLC transitions to SAFE_IDLE
            await client.write_coil(COIL_AI_AUTO_TRIP, True, device_id=1)
            await asyncio.sleep(0.25)
            rr3 = await client.read_holding_registers(HR_PLC_STATE, count=1, device_id=1)
            assert rr3.registers[0] == STATE_SAFE_IDLE

            # Pulse TRIP_RESET_CMD -> PLC leaves SAFE_IDLE and clears AI_AUTO_TRIP
            await client.write_coil(COIL_TRIP_RESET_CMD, True, device_id=1)
            await asyncio.sleep(0.3)
            rc = await client.read_coils(0, count=8, device_id=1)
            assert rc.bits[COIL_AI_AUTO_TRIP] is False
            assert rc.bits[COIL_TRIP_RESET_CMD] is False

            # Trigger EMERGENCY_STOP -> PLC transitions to TRIPPED
            await client.write_coil(COIL_EMERGENCY_STOP, True, device_id=1)
            await asyncio.sleep(0.25)
            rr4 = await client.read_holding_registers(HR_PLC_STATE, count=1, device_id=1)
            assert rr4.registers[0] == STATE_TRIPPED
            assert rr4.registers[0] != STATE_RUNNING
        finally:
            client.close()
            await plc.stop()

    asyncio.run(_run())
