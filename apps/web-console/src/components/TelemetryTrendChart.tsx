"use client";

import React, { useState } from "react";
import {
  CartesianGrid,
  Legend,
  Line,
  LineChart,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import Panel from "@/components/Panel";
import { AXIS_TICK, C, TOOLTIP_STYLE } from "@/lib/theme";
import { ChartPoint, TelemetryFrame } from "@/lib/types";

interface Props {
  history: ChartPoint[];
  frame: TelemetryFrame | null;
  height?: number;
}

const VIEW_PRESETS = [
  { id: "vib", label: "Vibration", key: "vib" as const, name: "Vibration (mm/s)", color: C.alarm },
  { id: "temp", label: "Temp", key: "temp" as const, name: "Bearing Temp (°C)", color: C.warn },
  { id: "press", label: "Pressure", key: "press" as const, name: "Discharge Press (Bar)", color: C.accent },
  { id: "flow", label: "Flow", key: "flow" as const, name: "Flow Rate (L/min)", color: C.ok },
  { id: "curr", label: "Current", key: "curr" as const, name: "Motor Current (A)", color: C.ink2 },
] as const;

export default function TelemetryTrendChart({ history, frame, height = 240 }: Props) {
  const [presetId, setPresetId] = useState<(typeof VIEW_PRESETS)[number]["id"]>("vib");
  const active = VIEW_PRESETS.find((p) => p.id === presetId) ?? VIEW_PRESETS[0];
  const lead = frame?.lead_time;

  return (
    <Panel
      title="Historian — AI Health vs Process Variable (1 Hz)"
      meta={
        <div className="flex flex-wrap items-center gap-1">
          {VIEW_PRESETS.map((opt) => (
            <button
              key={opt.id}
              onClick={() => setPresetId(opt.id)}
              className={`rounded-sm border px-2 py-0.5 font-mono text-[10px] transition-colors ${
                presetId === opt.id
                  ? "border-accent bg-raised text-ink"
                  : "border-line-soft bg-sunken text-ink-3 hover:text-ink"
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
      }
      bodyClass="p-3"
    >
      {lead && lead.active_fault_mode !== 0 && lead.ai_detected_sec !== null && (
        <div className="mb-2.5 flex flex-wrap items-center justify-between gap-2 rounded-sm border border-warn/50 bg-[#251f15] px-3 py-1.5 font-mono text-[11px] text-amber-200">
          <span>
            AI Warning: +{lead.ai_detected_sec}s{" "}
            {lead.static_detected_sec !== null
              ? `| Static SCADA: +${lead.static_detected_sec}s`
              : "| Static SCADA: Not triggered"}
          </span>
          {lead.lead_time_sec !== null && (
            <span className="font-semibold">
              Lead Time: {lead.lead_time_sec >= 0 ? "+" : ""}
              {lead.lead_time_sec.toFixed(1)}s
            </span>
          )}
        </div>
      )}

      <div style={{ height }} className="w-full">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={history} margin={{ top: 6, right: 8, left: -14, bottom: 0 }}>
            <CartesianGrid strokeDasharray="2 3" stroke={C.lineSoft} />
            <XAxis dataKey="time" stroke={C.line} tick={AXIS_TICK} minTickGap={28} />
            <YAxis yAxisId="health" domain={[0, 100]} stroke={C.line} tick={AXIS_TICK} unit="%" />
            <YAxis yAxisId="sensor" orientation="right" stroke={C.line} tick={AXIS_TICK} domain={["auto", "auto"]} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Legend wrapperStyle={{ fontSize: 11, fontFamily: "monospace" }} />
            <ReferenceLine yAxisId="health" y={70} stroke={C.warn} strokeOpacity={0.7} strokeDasharray="4 4" />
            <ReferenceLine yAxisId="health" y={40} stroke={C.alarm} strokeOpacity={0.75} strokeDasharray="4 4" />
            <Line
              yAxisId="health"
              type="monotone"
              dataKey="health"
              name="AI Health (%)"
              stroke={C.accent}
              strokeWidth={1.8}
              dot={false}
              isAnimationActive={false}
            />
            <Line
              yAxisId="sensor"
              type="monotone"
              dataKey={active.key}
              name={active.name}
              stroke={active.color}
              strokeWidth={1.6}
              dot={false}
              isAnimationActive={false}
            />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </Panel>
  );
}
