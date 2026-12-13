"use client";

import React from "react";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Legend,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { RefreshCw } from "lucide-react";
import Panel from "@/components/Panel";
import { AXIS_TICK, C, TOOLTIP_STYLE } from "@/lib/theme";
import { BenchmarkMetrics } from "@/lib/types";

interface Props {
  metrics: BenchmarkMetrics | null;
  running: boolean;
  onRerun: () => void;
}

const SHORT_CLASS: Record<string, string> = {
  NORMAL: "NORM",
  BEARING_WEAR: "BEAR",
  CAVITATION: "CAVI",
  COOLING_FOULING: "COOL",
  SHAFT_OVERLOAD: "OVER",
  VALVE_BLOCKAGE: "VALV",
  SENSOR_FAULT: "SENS",
};

export default function BenchmarkTab({ metrics, running, onRerun }: Props) {
  if (!metrics) {
    return (
      <div className="rounded-sm border border-line bg-panel p-8 text-center text-[12px] text-ink-3">
        Loading hold-out benchmark metrics...
      </div>
    );
  }

  const leadData = metrics.lead_time_comparison.map((row) => ({
    name: SHORT_CLASS[row.fault_key] ?? row.fault_key,
    "AI Warning (s)": row.t_ai_warning_sec ?? 0,
    "Static Warning (s)": row.t_static_warning_sec ?? 0,
    "Static Critical (s)": row.t_static_critical_sec ?? 0,
  }));

  const cm = metrics.classification.confusion_matrix;
  const classes = metrics.classification.classes;

  return (
    <div className="space-y-3">
      {/* Header Bar */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-sm border border-line bg-panel px-4 py-3">
        <div>
          <div className="text-[13px] font-semibold text-ink">
            Hold-Out Model Evaluation — AI Predictive Maintenance vs Static Thresholds
          </div>
          <div className="font-mono text-[11px] text-ink-3">
            {metrics.feature_count} features · trained in {metrics.train_duration_sec}s on CPU · IsoForest ({metrics.train_samples.normal_iso_forest}) + RF ({metrics.train_samples.labeled_rf_classifier})
          </div>
        </div>
        <button
          onClick={onRerun}
          disabled={running}
          className="inline-flex items-center gap-1.5 rounded-sm border border-line bg-raised px-3 py-1.5 font-mono text-[11px] font-medium text-ink hover:border-accent disabled:opacity-50"
        >
          <RefreshCw className={`h-3.5 w-3.5 ${running ? "animate-spin" : ""}`} />
          {running ? "Running..." : "Re-Run Benchmark"}
        </button>
      </div>

      {/* 4 KPI Blocks */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <div className="rounded-sm border border-line bg-panel p-3.5">
          <div className="text-[11px] text-ink-3">7-Class Macro F1</div>
          <div className="mt-1 font-mono text-2xl font-semibold text-ink">
            {metrics.classification.macro_f1_pct.toFixed(2)}%
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-ink-3">
            RandomForest hold-out
          </div>
        </div>

        <div className="rounded-sm border border-line bg-panel p-3.5">
          <div className="text-[11px] text-ink-3">ROC-AUC / PR-AUC</div>
          <div className="mt-1 font-mono text-2xl font-semibold text-ink">
            {metrics.anomaly_detection.roc_auc.toFixed(4)}
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-ink-3">
            PR-AUC {metrics.anomaly_detection.pr_auc.toFixed(4)}
          </div>
        </div>

        <div className="rounded-sm border border-line bg-panel p-3.5">
          <div className="text-[11px] text-ink-3">False Alarm Rate</div>
          <div className="mt-1 font-mono text-2xl font-semibold text-ink">
            {metrics.anomaly_detection.false_alarm_rate_pct.toFixed(2)}%
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-ink-3">
            {metrics.anomaly_detection.normal_eval_steps}s normal + load shifts
          </div>
        </div>

        <div className="rounded-sm border border-line bg-panel p-3.5">
          <div className="text-[11px] text-ink-3">CPU Latency (p95)</div>
          <div className="mt-1 font-mono text-2xl font-semibold text-ink">
            {metrics.latency_ms.p95.toFixed(1)} ms
          </div>
          <div className="mt-0.5 font-mono text-[10px] text-ink-3">
            p50 {metrics.latency_ms.p50.toFixed(1)}ms · p99 {metrics.latency_ms.p99.toFixed(1)}ms
          </div>
        </div>
      </div>

      {/* Lead Time Chart & Table */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        <Panel
          className="xl:col-span-7"
          title="Time-to-Detect Comparison (Seconds — Lower is Faster)"
          bodyClass="h-[260px] p-3"
        >
          <ResponsiveContainer width="100%" height="100%">
            <BarChart data={leadData} margin={{ top: 6, right: 8, left: -14, bottom: 0 }}>
              <CartesianGrid strokeDasharray="2 3" stroke={C.lineSoft} />
              <XAxis dataKey="name" tick={AXIS_TICK} stroke={C.line} />
              <YAxis tick={AXIS_TICK} stroke={C.line} unit="s" />
              <Tooltip contentStyle={TOOLTIP_STYLE} />
              <Legend wrapperStyle={{ fontSize: 11, fontFamily: "monospace" }} />
              <Bar dataKey="AI Warning (s)" fill={C.accent} radius={[2, 2, 0, 0]} />
              <Bar dataKey="Static Warning (s)" fill={C.warn} radius={[2, 2, 0, 0]} />
              <Bar dataKey="Static Critical (s)" fill={C.alarm} radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer>
        </Panel>

        <Panel
          className="xl:col-span-5"
          title="Early Warning Lead-Time Advantage"
          bodyClass="p-0 overflow-x-auto"
        >
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-line-soft bg-sunken text-[10px] uppercase text-ink-3">
              <tr>
                <th className="px-3 py-2">Fault</th>
                <th className="px-3 py-2 text-right">AI</th>
                <th className="px-3 py-2 text-right">Static</th>
                <th className="px-3 py-2 text-right">vs Warn</th>
                <th className="px-3 py-2 text-right">vs Crit</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {metrics.lead_time_comparison.map((row) => (
                <tr key={row.fault_code} className="hover:bg-raised/60">
                  <td className="px-3 py-1.5 font-medium text-ink">{row.fault_key}</td>
                  <td className="px-3 py-1.5 text-right text-accent">
                    {row.t_ai_warning_sec !== null ? `${row.t_ai_warning_sec}s` : "—"}
                  </td>
                  <td className="px-3 py-1.5 text-right text-ink-2">
                    {row.t_static_warning_sec !== null ? `${row.t_static_warning_sec}s` : "—"}
                  </td>
                  <td className="px-3 py-1.5 text-right font-semibold text-ok">
                    {row.lead_time_vs_static_warning_sec !== null
                      ? `+${row.lead_time_vs_static_warning_sec}s`
                      : "—"}
                  </td>
                  <td className="px-3 py-1.5 text-right font-semibold text-ok">
                    {row.lead_time_vs_static_critical_sec !== null
                      ? `+${row.lead_time_vs_static_critical_sec}s`
                      : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>

      {/* Confusion Matrix & Per-Class */}
      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        <Panel
          className="xl:col-span-7"
          title="7×7 Hold-Out Confusion Matrix (Rows: Actual, Cols: Predicted)"
          bodyClass="p-3 overflow-x-auto"
        >
          <table className="w-full border-collapse text-center font-mono text-[10px]">
            <thead>
              <tr>
                <th className="p-1.5 text-left text-ink-3">Actual \ Pred</th>
                {classes.map((c) => (
                  <th key={c} className="p-1.5 text-ink-2">
                    {SHORT_CLASS[c] ?? c.slice(0, 4)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {cm.map((row, rIdx) => (
                <tr key={classes[rIdx]}>
                  <td className="p-1.5 text-left font-medium text-ink-2">
                    {classes[rIdx]}
                  </td>
                  {row.map((val, cIdx) => {
                    const isDiag = rIdx === cIdx;
                    const cellClass =
                      val === 0
                        ? "bg-sunken text-ink-3"
                        : isDiag
                        ? "bg-raised text-ink font-semibold"
                        : "bg-alarm/25 text-red-200 font-semibold";
                    return (
                      <td
                        key={cIdx}
                        className={`border border-line-soft p-1.5 ${cellClass}`}
                      >
                        {val}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        <Panel
          className="xl:col-span-5"
          title="Per-Class Precision / Recall / F1"
          bodyClass="p-0 overflow-x-auto"
        >
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-line-soft bg-sunken text-[10px] uppercase text-ink-3">
              <tr>
                <th className="px-3 py-2">Class</th>
                <th className="px-3 py-2 text-right">Prec</th>
                <th className="px-3 py-2 text-right">Rec</th>
                <th className="px-3 py-2 text-right">F1</th>
                <th className="px-3 py-2 text-right">N</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {metrics.classification.per_class.map((c) => (
                <tr key={c.code} className="hover:bg-raised/60">
                  <td className="px-3 py-1.5 font-medium text-ink">{c.key}</td>
                  <td className="px-3 py-1.5 text-right text-ink-2">{c.precision_pct.toFixed(1)}%</td>
                  <td className="px-3 py-1.5 text-right text-ink-2">{c.recall_pct.toFixed(1)}%</td>
                  <td className="px-3 py-1.5 text-right font-semibold text-ink">{c.f1_pct.toFixed(1)}%</td>
                  <td className="px-3 py-1.5 text-right text-ink-3">{c.support}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
      </div>
    </div>
  );
}
