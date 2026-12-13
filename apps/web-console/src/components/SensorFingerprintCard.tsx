"use client";

import React from "react";
import {
  PolarAngleAxis,
  PolarGrid,
  PolarRadiusAxis,
  Radar,
  RadarChart,
  ResponsiveContainer,
  Tooltip,
} from "recharts";
import Panel from "@/components/Panel";
import { C, TOOLTIP_STYLE } from "@/lib/theme";
import { TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
}

const AXES = [
  { key: "rpm" as const, label: "RPM" },
  { key: "temp" as const, label: "Temp" },
  { key: "vib" as const, label: "Vib" },
  { key: "press" as const, label: "Press" },
  { key: "flow" as const, label: "Flow" },
  { key: "curr" as const, label: "Curr" },
];

export default function SensorFingerprintCard({ frame }: Props) {
  const attrMap = new Map((frame?.ai.attribution ?? []).map((a) => [a.key, a]));

  const data = AXES.map((ax) => {
    const item = attrMap.get(ax.key);
    const devScore = item
      ? Math.min(100, Math.round(18 + item.z_mag * 11 + item.z_slope * 6))
      : 18;
    return { axis: ax.label, Normal: 22, Live: devScore };
  });

  const isFault = (frame?.ai.fault_pred ?? 0) !== 0;

  return (
    <Panel
      title="Multivariate Deviation Profile (6-Axis)"
      meta={
        <span className={`font-mono text-[11px] ${isFault ? "font-semibold text-warn" : "text-ink-3"}`}>
          {frame?.ai.fault_pred_key ?? "NORMAL"}
        </span>
      }
      bodyClass="p-3"
    >
      <div className="h-[260px] w-full">
        <ResponsiveContainer width="100%" height="100%">
          <RadarChart data={data} cx="50%" cy="52%" outerRadius="72%">
            <PolarGrid stroke={C.line} />
            <PolarAngleAxis dataKey="axis" tick={{ fill: C.ink2, fontSize: 11, fontFamily: "monospace" }} />
            <PolarRadiusAxis angle={30} domain={[0, 100]} tick={false} axisLine={false} />
            <Tooltip contentStyle={TOOLTIP_STYLE} />
            <Radar
              name="Normal Envelope"
              dataKey="Normal"
              stroke={C.ink3}
              fill={C.band}
              fillOpacity={0.22}
              strokeDasharray="3 3"
              isAnimationActive={false}
            />
            <Radar
              name="Live Z-Deviation"
              dataKey="Live"
              stroke={isFault ? C.alarm : C.accent}
              fill={isFault ? C.alarm : C.accent}
              fillOpacity={0.2}
              strokeWidth={1.6}
              isAnimationActive={false}
            />
          </RadarChart>
        </ResponsiveContainer>
      </div>
      <div className="mt-1 flex items-center justify-between font-mono text-[10px] text-ink-3">
        <span>Dashed: normal operating envelope</span>
        <span>Solid: live Z-magnitude + slope</span>
      </div>
    </Panel>
  );
}
