"use client";

import React from "react";
import Panel from "@/components/Panel";
import { C } from "@/lib/theme";
import { ChartPoint, TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
  history?: ChartPoint[];
}

export default function PumpCurveCard({ frame, history = [] }: Props) {
  const flow = frame?.readings.flow ?? 132;
  const press = frame?.readings.press ?? 4.5;
  const vib = frame?.readings.vib ?? 1.65;
  const phys = frame?.physics_derived;
  const state = frame?.plc.state ?? 2;

  const toX = (q: number) => 46 + (Math.max(0, Math.min(180, q)) / 180) * 304;
  const toY = (p: number) => 172 - (Math.max(0, Math.min(7.5, p)) / 7.5) * 152;

  const pumpPts1485: string[] = [];
  for (let q = 0; q <= 175; q += 5) {
    const h = Math.max(0.4, 6.45 - 0.000112 * q * q);
    pumpPts1485.push(`${toX(q).toFixed(1)},${toY(h).toFixed(1)}`);
  }

  const pumpPts1200: string[] = [];
  const r12 = 1200 / 1485;
  for (let q = 0; q <= 145; q += 5) {
    const h = Math.max(0.3, (6.45 - 0.000112 * (q / r12) * (q / r12)) * r12 * r12);
    pumpPts1200.push(`${toX(q).toFixed(1)},${toY(h).toFixed(1)}`);
  }

  const sysPts: string[] = [];
  for (let q = 0; q <= 170; q += 5) {
    const s = Math.min(7.3, 1.2 + 0.00019 * q * q);
    sysPts.push(`${toX(q).toFixed(1)},${toY(s).toFixed(1)}`);
  }

  const trail = history.slice(-15);
  const trailLine = trail
    .map((pt) => `${toX(pt.flow).toFixed(1)},${toY(pt.press).toFixed(1)}`)
    .join(" ");

  const dotX = toX(flow);
  const dotY = toY(press);
  const isDeadHead = state === 2 && press > 5.4 && flow < 110;
  const isCavitation = state === 2 && press < 3.6 && flow < 112;
  const dotColor =
    state !== 2
      ? C.ink3
      : isDeadHead || isCavitation || frame?.ai.critical_alarm
      ? C.alarm
      : frame?.ai.warning_alarm
      ? C.warn
      : C.accent;

  const vibPct = Math.min(100, (vib / 10.0) * 100);

  return (
    <Panel
      title="Pump H–Q Performance Curve"
      meta={
        <span
          className={`font-mono text-[11px] font-medium ${
            isDeadHead
              ? "text-alarm"
              : isCavitation
              ? "text-warn"
              : state !== 2
              ? "text-ink-3"
              : "text-ink-2"
          }`}
        >
          {isDeadHead
            ? "DEAD-HEAD"
            : isCavitation
            ? "CAVITATION"
            : state !== 2
            ? "OFF-CURVE"
            : "NOMINAL (BEP)"}
        </span>
      }
      bodyClass="p-3"
    >
      <svg
        viewBox="0 0 370 200"
        className="h-[212px] w-full rounded-sm border border-line-soft bg-sunken"
      >
        {[1.5, 3.0, 4.5, 6.0].map((p) => (
          <g key={p}>
            <line x1="46" y1={toY(p)} x2="350" y2={toY(p)} stroke={C.lineSoft} strokeDasharray="2 3" />
            <text x="40" y={toY(p) + 3} textAnchor="end" fill={C.ink3} fontSize="9" fontFamily="monospace">
              {p.toFixed(1)}
            </text>
          </g>
        ))}
        {[40, 80, 120, 160].map((q) => (
          <g key={q}>
            <line x1={toX(q)} y1="20" x2={toX(q)} y2="172" stroke={C.lineSoft} strokeDasharray="2 3" />
            <text x={toX(q)} y="185" textAnchor="middle" fill={C.ink3} fontSize="9" fontFamily="monospace">
              {q}
            </text>
          </g>
        ))}

        {/* Envelopes */}
        <rect x={toX(0)} y={toY(7.3)} width={toX(95) - toX(0)} height={toY(5.3) - toY(7.3)} fill={C.alarm} fillOpacity="0.08" />
        <text x={toX(6)} y={toY(6.85)} fill={C.ink2} fontSize="8" fontFamily="monospace">
          DEAD-HEAD
        </text>

        <rect x={toX(45)} y={toY(3.6)} width={toX(108) - toX(45)} height={toY(1.8) - toY(3.6)} fill={C.warn} fillOpacity="0.07" />
        <text x={toX(50)} y={toY(2.1)} fill={C.ink2} fontSize="8" fontFamily="monospace">
          CAVITATION
        </text>

        {/* BEP */}
        <ellipse cx={toX(132)} cy={toY(4.5)} rx="20" ry="13" fill={C.raised} fillOpacity="0.65" stroke={C.ink3} strokeDasharray="3 2" />
        <line x1={toX(132) - 5} y1={toY(4.5)} x2={toX(132) + 5} y2={toY(4.5)} stroke={C.ink3} strokeWidth="0.9" />
        <line x1={toX(132)} y1={toY(4.5) - 5} x2={toX(132)} y2={toY(4.5) + 5} stroke={C.ink3} strokeWidth="0.9" />
        <text x={toX(132)} y={toY(5.55)} textAnchor="middle" fill={C.ink2} fontSize="8" fontFamily="monospace">
          BEP 1485 RPM
        </text>
        <text x={toX(92)} y={toY(3.35)} fill={C.ink3} fontSize="7.5" fontFamily="monospace">
          1200 RPM
        </text>

        <line x1="46" y1="20" x2="46" y2="172" stroke={C.line} strokeWidth="1" />
        <line x1="46" y1="172" x2="350" y2="172" stroke={C.line} strokeWidth="1" />
        <text x="198" y="196" textAnchor="middle" fill={C.ink3} fontSize="8.5" fontFamily="monospace">
          Flow Q (L/min)
        </text>
        <text x="12" y="96" textAnchor="middle" fill={C.ink3} fontSize="8.5" fontFamily="monospace" transform="rotate(-90 12 96)">
          Head P (Bar)
        </text>

        <polyline fill="none" stroke={C.ink2} strokeWidth="1.5" points={pumpPts1485.join(" ")} />
        <polyline fill="none" stroke={C.ink3} strokeWidth="1.1" strokeDasharray="3 3" points={pumpPts1200.join(" ")} />
        <polyline fill="none" stroke={C.accent} strokeOpacity="0.65" strokeWidth="1.2" strokeDasharray="5 4" points={sysPts.join(" ")} />

        {trail.length > 1 && (
          <polyline fill="none" stroke={dotColor} strokeOpacity="0.45" strokeWidth="1.3" points={trailLine} />
        )}
        {trail.slice(0, -1).map((pt, idx) => (
          <circle
            key={pt.ts}
            cx={toX(pt.flow)}
            cy={toY(pt.press)}
            r="2"
            fill={dotColor}
            fillOpacity={0.12 + (idx / Math.max(1, trail.length)) * 0.45}
          />
        ))}

        <circle cx={dotX} cy={dotY} r="4.5" fill={dotColor} stroke={C.ink} strokeWidth="1.4" />
        <text
          x={Math.min(270, Math.max(54, dotX + 8))}
          y={Math.min(162, dotY + 14)}
          fill={C.ink}
          fontSize="8.5"
          fontFamily="monospace"
        >
          ({flow.toFixed(0)}, {press.toFixed(2)})
        </text>
      </svg>

      {/* Power Balance */}
      <div className="mt-3 grid grid-cols-3 gap-2 font-mono text-[11px]">
        <div className="rounded-sm border border-line-soft bg-sunken px-2.5 py-1.5">
          <div className="text-[10px] text-ink-3">Hydraulic</div>
          <div className="font-semibold text-ink">
            {phys ? `${phys.hydraulic_power_kw.toFixed(2)} kW` : "--"}
          </div>
        </div>
        <div className="rounded-sm border border-line-soft bg-sunken px-2.5 py-1.5">
          <div className="text-[10px] text-ink-3">Motor Input</div>
          <div className="font-semibold text-ink">
            {phys ? `${phys.electrical_power_kw.toFixed(2)} kW` : "--"}
          </div>
        </div>
        <div className="rounded-sm border border-line-soft bg-sunken px-2.5 py-1.5">
          <div className="text-[10px] text-ink-3">Efficiency (η)</div>
          <div className="font-semibold text-ink">
            {phys ? `${phys.efficiency_pct.toFixed(1)} %` : "--"}
          </div>
        </div>
      </div>

      {/* ISO 10816-3 Vibration Severity */}
      <div className="mt-3">
        <div className="mb-1 flex justify-between font-mono text-[11px] text-ink-2">
          <span>ISO 10816-3 Group 2 Vibration</span>
          <span className="font-semibold text-ink">
            {vib.toFixed(2)} mm/s · Zone {phys?.iso_10816_zone ?? "A"}
          </span>
        </div>
        <div className="relative h-2 w-full bg-track">
          <div className="absolute inset-y-0 left-0 w-[18%] bg-band" />
          <div className="absolute inset-y-0 left-[18%] w-[27%] bg-pipe" />
          <div className="absolute inset-y-0 left-[45%] w-[26%] bg-warn/80" />
          <div className="absolute inset-y-0 left-[71%] w-[29%] bg-alarm/85" />
          <div
            className="absolute -top-[2px] h-3 w-[3px] bg-ink transition-all duration-300"
            style={{ left: `calc(${vibPct}% - 1.5px)` }}
          />
        </div>
        <div className="mt-1 flex justify-between font-mono text-[9.5px] text-ink-3">
          <span>A (≤1.8)</span>
          <span>B (≤4.5)</span>
          <span>C (≤7.1)</span>
          <span>D (&gt;7.1)</span>
        </div>
      </div>
    </Panel>
  );
}
