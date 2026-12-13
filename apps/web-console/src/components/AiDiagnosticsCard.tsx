"use client";

import React from "react";
import Panel from "@/components/Panel";
import { C } from "@/lib/theme";
import { FAULT_LABEL_MAP, TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
}

export default function AiDiagnosticsCard({ frame }: Props) {
  const ai = frame?.ai;
  const health = ai?.health_score ?? 100;
  const isFault = (ai?.fault_pred ?? 0) !== 0;

  const healthBarColor =
    health >= 75 ? C.ok : health >= 45 ? C.warn : C.alarm;

  const rulText =
    ai?.rul_seconds === null || ai?.rul_seconds === undefined
      ? "Stable / N/A"
      : ai.rul_seconds === 0
      ? "0 s (Critical)"
      : `${ai.rul_seconds} s`;

  return (
    <Panel
      title="ML Diagnostics & Attribution"
      meta={<span className="font-mono text-[11px]">HR 40010–40015</span>}
      bodyClass="space-y-3.5 p-3"
    >
      {/* Health Bar + Classification */}
      <div className="grid grid-cols-12 gap-3 rounded-sm border border-line-soft bg-sunken p-3">
        <div className="col-span-5">
          <div className="text-[11px] text-ink-3">Health Index</div>
          <div className="mt-0.5 flex items-baseline gap-1.5 font-mono">
            <span
              className={`text-2xl font-semibold ${
                health < 45
                  ? "text-alarm"
                  : health < 75
                  ? "text-warn"
                  : "text-ink"
              }`}
            >
              {health}%
            </span>
            <span className="text-[11px] text-ink-3">
              anom {ai?.anomaly_score ?? 0}
            </span>
          </div>
          <div className="mt-2 h-1.5 w-full bg-track">
            <div
              className="h-full transition-all duration-300"
              style={{ width: `${health}%`, backgroundColor: healthBarColor }}
            />
          </div>
        </div>

        <div className="col-span-7 border-l border-line-soft pl-3">
          <div className="flex items-center justify-between text-[11px] text-ink-3">
            <span>Classification</span>
            <span className="font-mono text-ink-2">{ai?.confidence ?? 100}% conf</span>
          </div>
          <div
            className={`mt-0.5 text-[13px] font-semibold ${
              !isFault
                ? "text-ink"
                : ai?.critical_alarm
                ? "text-red-300"
                : "text-amber-200"
            }`}
          >
            {ai?.fault_pred_label ?? "Initializing..."}
          </div>
          <div className="mt-1.5 flex items-center justify-between font-mono text-[11px]">
            <span className="text-ink-3">Est. RUL</span>
            <span
              className={
                ai?.rul_seconds !== null && ai?.rul_seconds !== undefined
                  ? "font-semibold text-warn"
                  : "text-ink-2"
              }
            >
              {rulText}
            </span>
          </div>
        </div>
      </div>

      {ai?.trip_suppressed_sensor_fault && (
        <div className="rounded-sm border border-accent/50 bg-[#18222d] px-3 py-2 text-[12px] text-ink">
          <strong>Instrument Validation Active:</strong> Isolated RTD sensor fault — mechanical Auto-Trip (Coil 00004) suppressed.
        </div>
      )}

      {/* Sensor Attribution */}
      <div>
        <div className="mb-2 flex items-center justify-between text-[12px]">
          <span className="font-medium text-ink-2">Sensor Attribution (Z-Score + Slope)</span>
          <span className="font-mono text-[11px] text-ink-3">
            {ai?.attribution?.[0]?.tag ?? "--"}
          </span>
        </div>
        <div className="space-y-1.5 font-mono text-[11px]">
          {(ai?.attribution ?? []).map((item, idx) => {
            const highlight = isFault && idx === 0;
            return (
              <div key={item.key} className="grid grid-cols-12 items-center gap-2">
                <span className="col-span-5 truncate text-ink-2">
                  <span className={highlight ? "font-semibold text-ink" : ""}>
                    {item.label}
                  </span>
                </span>
                <div className="col-span-5 h-1.5 bg-track">
                  <div
                    className="h-full transition-all duration-300"
                    style={{
                      width: `${Math.min(100, item.pct)}%`,
                      backgroundColor: highlight
                        ? ai?.critical_alarm
                          ? C.alarm
                          : C.warn
                        : C.band,
                    }}
                  />
                </div>
                <span
                  className={`col-span-2 text-right ${
                    highlight ? "font-semibold text-ink" : "text-ink-3"
                  }`}
                >
                  {item.pct.toFixed(0)}%
                </span>
              </div>
            );
          })}
        </div>
      </div>

      {/* Top 3 Classifier Posterior */}
      <div className="border-t border-line-soft pt-3">
        <div className="mb-1.5 text-[11px] font-medium text-ink-3">
          Classifier Posterior (Top 3)
        </div>
        <div className="space-y-1 font-mono text-[11px]">
          {(ai?.top_probabilities ?? []).map((p) => (
            <div key={p.code} className="flex items-center justify-between text-ink-2">
              <span className="truncate">{FAULT_LABEL_MAP[p.code] ?? `Class ${p.code}`}</span>
              <span className="text-ink">{p.prob.toFixed(1)}%</span>
            </div>
          ))}
        </div>
      </div>

      {/* SOP */}
      {ai?.playbook && (
        <div className="border-t border-line-soft pt-3">
          <div className="flex items-center justify-between">
            <span className="text-[12px] font-medium text-ink-2">Recommended Action</span>
            <span
              className={`rounded-sm px-1.5 py-0.5 font-mono text-[10px] font-semibold ${
                ai.playbook.priority === "P1-URGENT"
                  ? "bg-alarm/20 text-red-200"
                  : ai.playbook.priority === "P2-HIGH"
                  ? "bg-warn/20 text-amber-200"
                  : "bg-raised text-ink-3"
              }`}
            >
              {ai.playbook.priority}
            </span>
          </div>
          <ul className="mt-1.5 list-disc space-y-1 pl-4 text-[12px] text-ink-2">
            {ai.playbook.actions.map((act, i) => (
              <li key={i}>{act}</li>
            ))}
          </ul>
        </div>
      )}
    </Panel>
  );
}
