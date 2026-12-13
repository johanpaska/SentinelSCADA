"use client";

import React from "react";
import Panel from "@/components/Panel";
import { AuditEvent } from "@/lib/types";

interface Props {
  events: AuditEvent[];
}

export default function EventFeedCard({ events }: Props) {
  return (
    <Panel
      title="OT–AI Event & State Audit Log"
      meta={<span className="font-mono text-[11px]">{events.length} entries</span>}
      bodyClass="p-0"
    >
      <div className="max-h-[240px] divide-y divide-line-soft overflow-y-auto font-mono text-[11px]">
        {events.length === 0 ? (
          <div className="p-4 text-center text-ink-3">
            No state or alarm transitions logged yet.
          </div>
        ) : (
          events.slice(0, 18).map((ev) => (
            <div key={ev.id} className="flex items-start gap-2.5 px-3 py-1.5">
              <span className="shrink-0 text-[10px] text-ink-3">
                {new Date(ev.ts * 1000).toLocaleTimeString([], { hour12: false })}
              </span>
              <span className="w-14 shrink-0 text-[10px] font-medium text-ink-3">
                [{ev.source}]
              </span>
              <span
                className={
                  ev.level === "crit"
                    ? "text-red-300"
                    : ev.level === "warn"
                    ? "text-amber-200"
                    : "text-ink-2"
                }
              >
                {ev.message}
              </span>
            </div>
          ))
        )}
      </div>
    </Panel>
  );
}
