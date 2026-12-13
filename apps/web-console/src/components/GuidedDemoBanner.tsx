"use client";

import React from "react";
import { X } from "lucide-react";
import { GuidedDemoStatus } from "@/lib/types";

interface Props {
  demo: GuidedDemoStatus | undefined;
  onStop: () => void;
}

export default function GuidedDemoBanner({ demo, onStop }: Props) {
  if (!demo || !demo.active) return null;

  const pct = Math.min(100, Math.round((demo.elapsed_sec / Math.max(1, demo.total_sec)) * 100));

  return (
    <div className="mb-3 rounded-sm border border-accent/50 bg-panel px-3.5 py-2.5">
      <div className="flex items-start justify-between gap-3">
        <div>
          <div className="font-mono text-[11px] text-accent">
            Scenario Step {demo.step_index}/6 · {demo.elapsed_sec}s / {demo.total_sec}s
          </div>
          <div className="mt-0.5 text-[13px] font-medium text-ink">{demo.step_title}</div>
          <div className="text-[12px] text-ink-2">{demo.step_narrative}</div>
        </div>
        <button
          onClick={onStop}
          className="rounded-sm border border-line bg-raised p-1 text-ink-3 hover:text-ink"
          title="Stop automated scenario"
        >
          <X className="h-3.5 w-3.5" />
        </button>
      </div>
      <div className="mt-2 h-1 w-full bg-sunken">
        <div
          className="h-full bg-accent transition-all duration-500"
          style={{ width: `${pct}%` }}
        />
      </div>
    </div>
  );
}
