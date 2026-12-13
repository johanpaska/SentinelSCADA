"use client";

import React from "react";
import { C } from "@/lib/theme";
import { ChartPoint, SensorReadings } from "@/lib/types";

interface Props {
  readings: SensorReadings | null;
  history: ChartPoint[];
  plcState?: number;
}

interface SensorMeta {
  key: keyof SensorReadings;
  reg: string;
  isaTag: string;
  label: string;
  unit: string;
  decimals: number;
  min: number;
  max: number;
  normLow: number;
  normHigh: number;
  warnLow?: number;
  warnHigh?: number;
  critLow?: number;
  critHigh?: number;
}

const SENSORS: SensorMeta[] = [
  { key: "rpm", reg: "40001", isaTag: "SI-101", label: "Motor Speed", unit: "RPM", decimals: 0, min: 0, max: 1700, normLow: 1465, normHigh: 1500, warnLow: 1410, critLow: 1300 },
  { key: "temp", reg: "40002", isaTag: "TT-101", label: "Bearing Temp", unit: "°C", decimals: 1, min: 20, max: 115, normLow: 56, normHigh: 66, warnHigh: 76, critHigh: 88 },
  { key: "vib", reg: "40003", isaTag: "VT-101", label: "Vibration RMS", unit: "mm/s", decimals: 2, min: 0, max: 10, normLow: 1.1, normHigh: 2.3, warnHigh: 4.5, critHigh: 7.1 },
  { key: "press", reg: "40004", isaTag: "PT-101", label: "Discharge Press", unit: "Bar", decimals: 2, min: 0, max: 7.5, normLow: 4.2, normHigh: 4.8, warnLow: 3.4, warnHigh: 5.5, critLow: 2.5, critHigh: 6.2 },
  { key: "flow", reg: "40005", isaTag: "FT-101", label: "Flow Rate", unit: "L/min", decimals: 1, min: 0, max: 170, normLow: 124, normHigh: 138, warnLow: 104, critLow: 80 },
  { key: "curr", reg: "40006", isaTag: "IT-101", label: "Motor Current", unit: "A", decimals: 1, min: 0, max: 28, normLow: 12.5, normHigh: 15.0, warnHigh: 17.5, critHigh: 21.0 },
];

function getSeverity(s: SensorMeta, val: number): "ok" | "warn" | "crit" {
  if ((s.critLow !== undefined && val < s.critLow) || (s.critHigh !== undefined && val > s.critHigh)) {
    return "crit";
  }
  if ((s.warnLow !== undefined && val < s.warnLow) || (s.warnHigh !== undefined && val > s.warnHigh)) {
    return "warn";
  }
  return "ok";
}

function FlatSparkline({
  values,
  min,
  max,
  stroke,
}: {
  values: number[];
  min: number;
  max: number;
  stroke: string;
}) {
  if (values.length < 2) return <div className="h-5 w-full" />;
  const w = 132;
  const h = 20;
  const slice = values.slice(-28);
  const span = Math.max(0.001, max - min);
  const pts = slice
    .map((v, i) => {
      const x = (i / Math.max(1, slice.length - 1)) * w;
      const y = h - ((Math.max(min, Math.min(max, v)) - min) / span) * (h - 2) - 1;
      return `${x.toFixed(1)},${y.toFixed(1)}`;
    })
    .join(" ");

  return (
    <svg viewBox={`0 0 ${w} ${h}`} className="h-5 w-full">
      <polyline fill="none" stroke={stroke} strokeWidth="1.25" points={pts} />
    </svg>
  );
}

/**
 * ISA-101 Instrument Faceplates with Moving Analog Indicators (MAI).
 * Neutral gray in normal steady state; amber/red strictly on threshold violations.
 */
export default function SensorKpiGrid({ readings, history, plcState = 2 }: Props) {
  const isRunning = plcState === 2;

  return (
    <div className="grid grid-cols-2 gap-2.5 sm:grid-cols-3 xl:grid-cols-6">
      {SENSORS.map((s) => {
        const val = readings ? readings[s.key] : 0;
        const sev = readings && isRunning ? getSeverity(s, val) : "ok";
        const span = s.max - s.min;
        const toPct = (v: number) => Math.max(0, Math.min(100, ((v - s.min) / span) * 100));

        const pct = toPct(val);
        const bandLeft = toPct(s.normLow);
        const bandWidth = Math.max(4, toPct(s.normHigh) - bandLeft);
        const sparkVals = history.map((pt) => pt[s.key]);

        let deltaPerSec: number | null = null;
        if (sparkVals.length >= 6) {
          deltaPerSec = (sparkVals[sparkVals.length - 1] - sparkVals[sparkVals.length - 6]) / 5;
        }

        const borderClass =
          sev === "crit"
            ? "border-alarm border-l-2 bg-[#231919]"
            : sev === "warn"
            ? "border-warn border-l-2 bg-[#211e16]"
            : "border-line bg-panel";

        const pointerColor =
          sev === "crit" ? C.alarm : sev === "warn" ? C.warn : C.ink;

        const sparkColor =
          sev === "crit" ? C.alarm : sev === "warn" ? C.warn : C.ink3;

        return (
          <div key={s.key} className={`rounded-sm border px-3 py-2.5 ${borderClass}`}>
            <div className="flex items-center justify-between font-mono text-[11px]">
              <span className="text-ink-3">
                {s.isaTag} · {s.reg}
              </span>
              {!isRunning ? (
                <span className="text-ink-3">
                  {plcState === 3 ? "IDLE" : plcState === 4 ? "TRIP" : plcState === 1 ? "START" : "STOP"}
                </span>
              ) : sev === "crit" ? (
                <span className="font-semibold text-alarm">CRIT</span>
              ) : sev === "warn" ? (
                <span className="font-semibold text-warn">WARN</span>
              ) : (
                <span className="text-ink-3">OK</span>
              )}
            </div>

            <div className="mt-1 flex items-center justify-between">
              <span className="text-[12px] text-ink-2">{s.label}</span>
              {deltaPerSec !== null && isRunning && (
                <span className="font-mono text-[10px] text-ink-3">
                  {deltaPerSec >= 0 ? "+" : ""}
                  {deltaPerSec.toFixed(s.decimals === 2 ? 2 : 1)}/s
                </span>
              )}
            </div>

            <div className="mt-0.5 flex items-baseline gap-1 font-mono">
              <span
                className={`text-[22px] font-semibold leading-tight tracking-tight ${
                  sev === "crit"
                    ? "text-red-200"
                    : sev === "warn"
                    ? "text-amber-200"
                    : "text-ink"
                }`}
              >
                {readings ? val.toFixed(s.decimals) : "--"}
              </span>
              <span className="text-[11px] text-ink-3">{s.unit}</span>
            </div>

            <div className="mt-1.5">
              <FlatSparkline
                values={sparkVals}
                min={s.min}
                max={s.max}
                stroke={sparkColor}
              />
            </div>

            {/* ISA-101 Moving Analog Indicator */}
            <div className="relative mt-2 h-2 w-full bg-track">
              <div
                className="absolute inset-y-0 bg-band"
                style={{ left: `${bandLeft}%`, width: `${bandWidth}%` }}
                title={`Nominal: ${s.normLow}–${s.normHigh} ${s.unit}`}
              />
              {s.warnHigh !== undefined && (
                <div
                  className="absolute inset-y-0 w-[1px] bg-warn/80"
                  style={{ left: `${toPct(s.warnHigh)}%` }}
                />
              )}
              {s.warnLow !== undefined && (
                <div
                  className="absolute inset-y-0 w-[1px] bg-warn/80"
                  style={{ left: `${toPct(s.warnLow)}%` }}
                />
              )}
              {s.critHigh !== undefined && (
                <div
                  className="absolute inset-y-0 w-[1.5px] bg-alarm"
                  style={{ left: `${toPct(s.critHigh)}%` }}
                />
              )}
              {s.critLow !== undefined && (
                <div
                  className="absolute inset-y-0 w-[1.5px] bg-alarm"
                  style={{ left: `${toPct(s.critLow)}%` }}
                />
              )}
              <div
                className="absolute -top-[2px] h-3 w-[3px] transition-all duration-300"
                style={{
                  left: `calc(${pct}% - 1.5px)`,
                  backgroundColor: pointerColor,
                }}
              />
            </div>

            <div className="mt-1 flex justify-between font-mono text-[10px] text-ink-3">
              <span>{s.normLow}–{s.normHigh}</span>
              <span>
                {s.critHigh !== undefined
                  ? `HH ${s.critHigh}`
                  : s.critLow !== undefined
                  ? `LL ${s.critLow}`
                  : ""}
              </span>
            </div>
          </div>
        );
      })}
    </div>
  );
}
