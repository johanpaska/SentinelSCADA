"use client";

import React, { useState } from "react";
import Panel from "@/components/Panel";
import { C } from "@/lib/theme";
import { TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
}

type EquipId = "TK-101" | "PUMP-101" | "VLV-101" | "HX-101" | null;

/**
 * Standard ISA-101 Engineering P&ID (flat neutral grey equipment symbols;
 * color appears strictly when an abnormal process/alarm state occurs).
 */
export default function MiniPidDiagram({ frame }: Props) {
  const [selected, setSelected] = useState<EquipId>(null);

  const state = frame?.plc.state ?? 2;
  const r = frame?.readings;
  const ai = frame?.ai;
  const phys = frame?.physics_derived;
  const valvePct = frame?.plc.valve_opening_pct ?? 100;
  const faultActual = frame?.plc.fault_mode_actual ?? 0;

  const rpm = r?.rpm ?? 1485;
  const temp = r?.temp ?? 61;
  const vib = r?.vib ?? 1.65;
  const press = r?.press ?? 4.5;
  const flow = r?.flow ?? 132;
  const curr = r?.curr ?? 13.8;

  const isRunning = state === 2 || state === 1;
  const isSafeIdle = state === 3;
  const isTripped = state === 4;

  const pumpStroke = isTripped
    ? C.alarm
    : isSafeIdle || ai?.warning_alarm
    ? C.warn
    : ai?.critical_alarm
    ? C.alarm
    : isRunning
    ? C.ink2
    : C.pipeIdle;

  const pumpFill = isTripped
    ? "#2c1919"
    : isSafeIdle
    ? "#262116"
    : isRunning
    ? C.equip
    : C.sunken;

  const pipeStroke = isTripped || state === 0 ? C.pipeIdle : C.pipe;
  const hxStroke = temp >= 88 ? C.alarm : temp >= 76 ? C.warn : C.ink2;
  const valveStroke = faultActual === 5 || ai?.fault_pred === 5 ? C.warn : C.ink2;
  const fluidLevelH = faultActual === 2 ? 42 : 66;
  const fluidY = 178 - fluidLevelH;

  const equipDetails: Record<Exclude<EquipId, null>, { tag: string; spec: string; metrics: string }> = {
    "TK-101": {
      tag: "TK-101 · Suction Surge Reservoir",
      spec: "Closed Glycol/Water Loop · Suction Strainer ST-101",
      metrics: `Suction Level: ${faultActual === 2 ? "44% (Low NPSHa)" : "76% (Nominal)"}`,
    },
    "PUMP-101": {
      tag: "PUMP-101 / MTR-101 · 11 kW Centrifugal Pump",
      spec: `Speed ${rpm.toFixed(0)} RPM (SP ${frame?.plc.rpm_setpoint ?? 1485}) · Current ${curr.toFixed(1)} A`,
      metrics: `ISO 10816-3 Zone ${phys?.iso_10816_zone ?? "A"} (${vib.toFixed(2)} mm/s) · Efficiency ${phys?.efficiency_pct ?? "--"}%`,
    },
    "VLV-101": {
      tag: "VLV-101 · Motorized Discharge Control Valve",
      spec: `Commanded Position ${valvePct}% · Pressure ${press.toFixed(2)} Bar`,
      metrics: `Line Resistance: ${faultActual === 5 ? "Restricted (Dead-Head)" : "Nominal"}`,
    },
    "HX-101": {
      tag: "HX-101 · Shell-and-Tube Heat Exchanger",
      spec: `Outlet Temp ${temp.toFixed(1)} °C · Flow ${flow.toFixed(1)} L/min`,
      metrics: `Thermal Status: ${temp >= 88 ? "Critical Overheat" : temp >= 76 ? "Elevated" : "Normal"}`,
    },
  };

  return (
    <Panel
      title="P&ID — Cooling Loop Schematic (ISA-101)"
      meta={<span className="text-[11px] text-ink-3">Click equipment to inspect</span>}
      bodyClass="p-3"
    >
      <svg
        viewBox="0 0 860 248"
        className="h-[240px] w-full rounded-sm border border-line-soft bg-sunken"
      >
        {/* Return Header */}
        <polyline
          points="780,142 780,34 98,34 98,74"
          fill="none"
          stroke={pipeStroke}
          strokeWidth="2"
          strokeDasharray="6 4"
        />
        <polygon points="445,29 435,34 445,39" fill={pipeStroke} />
        <text x="454" y="27" fill={C.ink3} fontSize="9" fontFamily="monospace">
          RETURN HEADER
        </text>

        {/* Process Piping (Clean 2.5px orthogonal industrial lines) */}
        <line x1="148" y1="142" x2="236" y2="142" stroke={pipeStroke} strokeWidth="2.5" />
        <line x1="342" y1="142" x2="450" y2="142" stroke={pipeStroke} strokeWidth="2.5" />
        <line x1="506" y1="142" x2="600" y2="142" stroke={pipeStroke} strokeWidth="2.5" />
        <line x1="742" y1="142" x2="780" y2="142" stroke={pipeStroke} strokeWidth="2.5" />

        {/* Flow Direction Arrows */}
        <polygon points="188,137 198,142 188,147" fill={pipeStroke} />
        <polygon points="392,137 402,142 392,147" fill={pipeStroke} />
        <polygon points="550,137 560,142 550,147" fill={pipeStroke} />

        {/* Instrument Tap Lines */}
        <line x1="292" y1="112" x2="292" y2="74" stroke={C.line} strokeWidth="1" strokeDasharray="2 2" />
        <line x1="410" y1="142" x2="410" y2="74" stroke={C.line} strokeWidth="1" strokeDasharray="2 2" />
        <line x1="553" y1="142" x2="553" y2="74" stroke={C.line} strokeWidth="1" strokeDasharray="2 2" />
        <line x1="672" y1="98" x2="672" y2="74" stroke={C.line} strokeWidth="1" strokeDasharray="2 2" />

        {/* ISA Instrument Tag Callouts */}
        <g fontFamily="monospace" textAnchor="middle">
          <rect x="232" y="50" width="120" height="23" rx="2" fill={C.panel} stroke={vib > 4.5 ? C.warn : C.line} strokeWidth="1" />
          <text x="292" y="65" fill={vib > 4.5 ? C.warn : C.ink} fontSize="10">
            VT-101 {vib.toFixed(2)} mm/s
          </text>

          <rect x="358" y="50" width="104" height="23" rx="2" fill={C.panel} stroke={press > 5.5 || press < 3.4 ? C.warn : C.line} strokeWidth="1" />
          <text x="410" y="65" fill={press > 5.5 || press < 3.4 ? C.warn : C.ink} fontSize="10">
            PT-101 {press.toFixed(2)} Bar
          </text>

          <rect x="494" y="50" width="118" height="23" rx="2" fill={C.panel} stroke={flow < 104 && isRunning ? C.warn : C.line} strokeWidth="1" />
          <text x="553" y="65" fill={flow < 104 && isRunning ? C.warn : C.ink} fontSize="10">
            FT-101 {flow.toFixed(1)} L/min
          </text>

          <rect x="620" y="50" width="104" height="23" rx="2" fill={C.panel} stroke={temp >= 76 ? C.warn : C.line} strokeWidth="1" />
          <text x="672" y="65" fill={temp >= 76 ? C.warn : C.ink} fontSize="10">
            TT-101 {temp.toFixed(1)} °C
          </text>
        </g>

        {/* TK-101 Suction Tank */}
        <g onClick={() => setSelected(selected === "TK-101" ? null : "TK-101")} className="cursor-pointer">
          <rect
            x="48"
            y="74"
            width="100"
            height="108"
            rx="2"
            fill={C.raised}
            stroke={selected === "TK-101" ? C.accent : C.ink2}
            strokeWidth={selected === "TK-101" ? "2" : "1.5"}
          />
          <rect x="52" y={fluidY} width="92" height={fluidLevelH} fill="#2a3542" />
          <line x1="52" y1={fluidY} x2="144" y2={fluidY} stroke={C.ink2} strokeWidth="1" />
          {[98, 120, 142, 164].map((ty) => (
            <line key={ty} x1="136" y1={ty} x2="144" y2={ty} stroke={C.ink3} strokeWidth="1" />
          ))}
          <text x="98" y="96" textAnchor="middle" fill={C.ink} fontSize="11" fontFamily="monospace" fontWeight="600">
            TK-101
          </text>
          <text x="98" y="198" textAnchor="middle" fill={C.ink3} fontSize="9.5" fontFamily="monospace">
            SUCTION TANK
          </text>
        </g>

        {/* Motor + Pump Assembly */}
        <g onClick={() => setSelected(selected === "PUMP-101" ? null : "PUMP-101")} className="cursor-pointer">
          <rect x="234" y="176" width="114" height="6" fill={C.raised} stroke={C.line} strokeWidth="1" />
          <rect x="236" y="122" width="40" height="40" rx="2" fill={C.raised} stroke={C.ink2} strokeWidth="1.3" />
          {[129, 136, 143, 150, 157].map((fy) => (
            <line key={fy} x1="241" y1={fy} x2="271" y2={fy} stroke={C.line} strokeWidth="1" />
          ))}
          <rect x="276" y="139" width="10" height="6" fill={C.ink3} />
          <circle
            cx="314"
            cy="142"
            r="30"
            fill={pumpFill}
            stroke={selected === "PUMP-101" ? C.accent : pumpStroke}
            strokeWidth="2"
          />
          <polygon points="302,126 334,142 302,158" fill="none" stroke={pumpStroke} strokeWidth="1.8" />
          <circle cx="314" cy="142" r="3.5" fill={pumpStroke} />
          <text x="292" y="198" textAnchor="middle" fill={C.ink} fontSize="11" fontFamily="monospace" fontWeight="600">
            PUMP-101
          </text>
          <text x="292" y="212" textAnchor="middle" fill={C.ink2} fontSize="9.5" fontFamily="monospace">
            {Math.round(rpm)} RPM · {curr.toFixed(1)} A
          </text>
        </g>

        {/* Control Valve VLV-101 */}
        <g onClick={() => setSelected(selected === "VLV-101" ? null : "VLV-101")} className="cursor-pointer">
          <polygon points="450,126 478,142 450,158" fill={C.raised} stroke={selected === "VLV-101" ? C.accent : valveStroke} strokeWidth="1.6" />
          <polygon points="506,126 478,142 506,158" fill={C.raised} stroke={selected === "VLV-101" ? C.accent : valveStroke} strokeWidth="1.6" />
          <line x1="478" y1="142" x2="478" y2="108" stroke={valveStroke} strokeWidth="1.8" />
          <rect x="462" y="92" width="32" height="16" rx="2" fill={C.raised} stroke={valveStroke} strokeWidth="1.3" />
          <text x="478" y="103" textAnchor="middle" fill={C.ink} fontSize="9" fontFamily="monospace">
            M
          </text>
          <text x="478" y="177" textAnchor="middle" fill={C.ink} fontSize="11" fontFamily="monospace" fontWeight="600">
            VLV-101
          </text>
          <text x="478" y="191" textAnchor="middle" fill={C.ink2} fontSize="9.5" fontFamily="monospace">
            POS {valvePct}%
          </text>
        </g>

        {/* Heat Exchanger HX-101 */}
        <g onClick={() => setSelected(selected === "HX-101" ? null : "HX-101")} className="cursor-pointer">
          <rect
            x="600"
            y="98"
            width="142"
            height="86"
            rx="3"
            fill={C.raised}
            stroke={selected === "HX-101" ? C.accent : hxStroke}
            strokeWidth="1.6"
          />
          <line x1="642" y1="100" x2="642" y2="164" stroke={C.line} strokeWidth="1.2" />
          <line x1="674" y1="118" x2="674" y2="182" stroke={C.line} strokeWidth="1.2" />
          <line x1="706" y1="100" x2="706" y2="164" stroke={C.line} strokeWidth="1.2" />
          <polyline
            points="612,118 730,118 730,141 612,141 612,164 730,164"
            fill="none"
            stroke={hxStroke}
            strokeWidth="1.8"
          />
          <line x1="628" y1="184" x2="628" y2="202" stroke={C.ink3} strokeWidth="1.3" />
          <line x1="714" y1="184" x2="714" y2="202" stroke={C.ink3} strokeWidth="1.3" />
          <text x="628" y="213" textAnchor="middle" fill={C.ink3} fontSize="8.5" fontFamily="monospace">
            CW IN 24°C
          </text>
          <text x="714" y="213" textAnchor="middle" fill={C.ink3} fontSize="8.5" fontFamily="monospace">
            CW OUT
          </text>
          <text x="671" y="90" textAnchor="middle" fill={C.ink} fontSize="11" fontFamily="monospace" fontWeight="600">
            HX-101 COOLER
          </text>
        </g>

        {/* Bottom Status Bar inside CAD frame */}
        <rect x="0" y="224" width="860" height="24" fill={C.panel} />
        <line x1="0" y1="224" x2="860" y2="224" stroke={C.lineSoft} strokeWidth="1" />
        <g fontFamily="monospace" fontSize="10" fill={C.ink2}>
          <text x="14" y="240">
            HYD: {phys ? `${phys.hydraulic_power_kw.toFixed(2)} kW` : "--"}
          </text>
          <text x="132" y="240">
            ELEC: {phys ? `${phys.electrical_power_kw.toFixed(2)} kW` : "--"}
          </text>
          <text x="256" y="240">
            EFF: {phys ? `${phys.efficiency_pct.toFixed(1)}%` : "--"}
          </text>
          <text x="366" y="240">
            ISO 10816-3: Zone {phys?.iso_10816_zone ?? "A"}
          </text>
          <text x="846" y="240" textAnchor="end" fill={C.ink}>
            MODE: {frame?.plc.fault_actual_label ?? "Normal Operation"}
          </text>
        </g>
      </svg>

      {selected && (
        <div className="mt-2.5 flex items-start justify-between gap-3 rounded-sm border border-line bg-sunken px-3 py-2 font-mono text-[11px]">
          <div>
            <div className="font-semibold text-ink">{equipDetails[selected].tag}</div>
            <div className="mt-0.5 text-ink-2">{equipDetails[selected].spec}</div>
            <div className="text-ink-3">{equipDetails[selected].metrics}</div>
          </div>
          <button
            onClick={() => setSelected(null)}
            className="rounded-sm border border-line bg-raised px-2 py-0.5 text-[11px] text-ink-2 hover:text-ink"
          >
            Close
          </button>
        </div>
      )}
    </Panel>
  );
}
