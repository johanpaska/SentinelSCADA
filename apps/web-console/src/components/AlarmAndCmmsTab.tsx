"use client";

import React from "react";
import { Check, Download, FileText } from "lucide-react";
import Panel from "@/components/Panel";
import { IncidentRecord, WorkOrderRecord } from "@/lib/types";

interface Props {
  incidents: IncidentRecord[];
  workOrders: WorkOrderRecord[];
  onAckIncident: (id: number) => void;
  onUpdateWorkOrder: (id: number, status: WorkOrderRecord["status"]) => void;
  onExportCsv: () => void;
}

function fmtTs(ts: number | null): string {
  if (!ts) return "—";
  return new Date(ts * 1000).toLocaleTimeString([], { hour12: false });
}

export default function AlarmAndCmmsTab({
  incidents,
  workOrders,
  onAckIncident,
  onUpdateWorkOrder,
  onExportCsv,
}: Props) {
  const [pendingOnly, setPendingOnly] = React.useState(false);
  const pending = workOrders.filter((wo) => wo.status !== "RESOLVED");
  const urgent = pending.filter((wo) => wo.priority === "P1-URGENT");
  const visibleOrders = pendingOnly ? pending : workOrders;

  const downloadWorkOrderJson = (wo: WorkOrderRecord) => {
    const blob = new Blob([JSON.stringify(wo, null, 2)], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url;
    a.download = `${wo.ticket_code}.json`;
    a.click();
    URL.revokeObjectURL(url);
  };

  return (
    <div className="space-y-3">
      <Panel
        title={`ISA-18.2 Alarm & Incident Log (${incidents.length})`}
        meta={
          <button
            onClick={onExportCsv}
            className="inline-flex items-center gap-1.5 rounded-sm border border-line bg-raised px-2.5 py-1 font-mono text-[11px] font-medium text-ink hover:border-accent"
          >
            <Download className="h-3.5 w-3.5" />
            Export Telemetry CSV
          </button>
        }
        bodyClass="p-0 overflow-x-auto"
      >
        {incidents.length === 0 ? (
          <div className="p-8 text-center text-[12px] text-ink-3">
            No alarms recorded. Inject a fault or run an automated scenario to generate ISA-18.2 alarm records.
          </div>
        ) : (
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-line-soft bg-sunken text-[10px] uppercase text-ink-3">
              <tr>
                <th className="px-3 py-2">ID</th>
                <th className="px-3 py-2">Time</th>
                <th className="px-3 py-2">Severity</th>
                <th className="px-3 py-2">State</th>
                <th className="px-3 py-2">Predicted Fault</th>
                <th className="px-3 py-2 text-right">Min Health</th>
                <th className="px-3 py-2 text-right">AI Lead</th>
                <th className="px-3 py-2">Auto-Trip</th>
                <th className="px-3 py-2 text-right">Ack</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {incidents.map((inc) => {
                const needsAck =
                  inc.status === "ACTIVE_UNACK" || inc.status === "RTN_UNACK";
                return (
                  <tr key={inc.id} className="hover:bg-raised/60">
                    <td className="px-3 py-2 text-ink-3">#{inc.id}</td>
                    <td className="px-3 py-2 text-ink-2">{fmtTs(inc.started_at)}</td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-sm px-1.5 py-0.5 text-[10px] font-semibold ${
                          inc.severity === "TRIP" || inc.severity === "CRITICAL"
                            ? "bg-alarm/20 text-red-200"
                            : "bg-warn/20 text-amber-200"
                        }`}
                      >
                        {inc.severity}
                      </span>
                    </td>
                    <td className="px-3 py-2">
                      <span
                        className={`rounded-sm border px-1.5 py-0.5 text-[10px] ${
                          inc.status === "ACTIVE_UNACK"
                            ? "border-alarm bg-alarm/15 text-red-200"
                            : inc.status === "ACTIVE_ACK"
                            ? "border-warn/60 bg-warn/10 text-amber-200"
                            : "border-line-soft bg-sunken text-ink-3"
                        }`}
                      >
                        {inc.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 font-sans text-[12px] font-medium text-ink">
                      {inc.fault_label}{" "}
                      <span className="font-mono text-[10px] text-ink-3">
                        ({inc.confidence}%)
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right text-ink">
                      {inc.min_health_score}%
                    </td>
                    <td className="px-3 py-2 text-right text-ink-2">
                      {inc.lead_time_vs_static_sec !== null
                        ? `${inc.lead_time_vs_static_sec >= 0 ? "+" : ""}${inc.lead_time_vs_static_sec.toFixed(1)}s`
                        : "—"}
                    </td>
                    <td className="px-3 py-2">
                      {inc.auto_tripped ? (
                        <span className="font-semibold text-alarm">YES</span>
                      ) : (
                        <span className="text-ink-3">No</span>
                      )}
                    </td>
                    <td className="px-3 py-2 text-right">
                      {needsAck ? (
                        <button
                          onClick={() => onAckIncident(inc.id)}
                          className="inline-flex items-center gap-1 rounded-sm border border-line bg-raised px-2 py-0.5 text-[10px] font-medium text-ink hover:border-accent"
                        >
                          <Check className="h-3 w-3" /> ACK
                        </button>
                      ) : (
                        <span className="text-[10px] text-ink-3">
                          {fmtTs(inc.acknowledged_at)}
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        )}
      </Panel>

      <Panel
        title={`CMMS Maintenance Work Orders (${workOrders.length})`}
        meta={<span className="font-mono text-[11px]">Auto-generated on Critical / Trip</span>}
        bodyClass="p-3"
      >
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-[12px]">
          <div className="flex flex-wrap items-center gap-3">
            <strong>Shift handover</strong>
            <span aria-live="polite" className="font-mono text-ink-2">
              {pending.length} unresolved ·{" "}
              <span className={urgent.length ? "text-alarm" : ""}>{urgent.length} urgent</span>
            </span>
          </div>
          <label className="flex cursor-pointer items-center gap-2 text-ink-2">
            <input type="checkbox" checked={pendingOnly}
              onChange={(event) => setPendingOnly(event.target.checked)} />
            Unresolved only
          </label>
        </div>
        {visibleOrders.length === 0 ? (
          <div className="rounded-sm border border-dashed border-line p-6 text-center text-[12px] text-ink-3">
            {workOrders.length ? "All listed work orders are resolved." : "No maintenance tickets generated yet."}
          </div>
        ) : (
          <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
            {visibleOrders.map((wo) => (
              <div
                key={wo.id}
                className="rounded-sm border border-line bg-sunken p-3.5"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2 font-mono">
                    <span className="text-[12px] font-semibold text-ink">
                      {wo.ticket_code}
                    </span>
                    <span
                      className={`rounded-sm px-1.5 py-0.5 text-[10px] font-semibold ${
                        wo.priority === "P1-URGENT"
                          ? "bg-alarm/20 text-red-200"
                          : wo.priority === "P2-HIGH"
                          ? "bg-warn/20 text-amber-200"
                          : "bg-raised text-ink-2"
                      }`}
                    >
                      {wo.priority}
                    </span>
                    <span className="text-[10px] text-ink-3">
                      {wo.equipment_tag}
                    </span>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <select
                      aria-label={`Status of ${wo.ticket_code}`}
                      value={wo.status}
                      onChange={(e) =>
                        onUpdateWorkOrder(
                          wo.id,
                          e.target.value as WorkOrderRecord["status"]
                        )
                      }
                      className="rounded-sm border border-line bg-raised px-2 py-0.5 font-mono text-[10px] text-ink"
                    >
                      <option value="OPEN">OPEN</option>
                      <option value="IN_PROGRESS">IN_PROGRESS</option>
                      <option value="RESOLVED">RESOLVED</option>
                    </select>
                    <button
                      onClick={() => downloadWorkOrderJson(wo)}
                      className="rounded-sm border border-line bg-raised p-1 text-ink-2 hover:text-ink"
                      title="Export Work Order JSON"
                    >
                      <FileText className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <p className="mt-2 text-[12px] font-medium text-ink">
                  {wo.predicted_root_cause}
                </p>
                <p className="mt-1 text-[11px] text-ink-2">{wo.notes}</p>

                <div className="mt-2.5 border-t border-line-soft pt-2">
                  <div className="font-mono text-[10px] uppercase text-ink-3">
                    Inspection SOP
                  </div>
                  <ul className="mt-1 list-disc space-y-0.5 pl-4 text-[12px] text-ink-2">
                    {wo.recommended_actions.map((a, idx) => (
                      <li key={idx}>{a}</li>
                    ))}
                  </ul>
                </div>

                {wo.spare_parts.length > 0 && (
                  <div className="mt-2.5 flex flex-wrap gap-1.5">
                    {wo.spare_parts.map((part) => (
                      <span
                        key={part}
                        className="rounded-sm border border-line-soft bg-panel px-2 py-0.5 font-mono text-[10px] text-ink-2"
                      >
                        {part}
                      </span>
                    ))}
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </Panel>
    </div>
  );
}
