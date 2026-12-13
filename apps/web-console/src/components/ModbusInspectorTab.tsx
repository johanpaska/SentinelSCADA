"use client";

import React, { useState } from "react";
import Panel from "@/components/Panel";
import { TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
  onControl?: (action: "start" | "stop" | "reset_trip" | "e_stop" | "set_auto_protect", value?: boolean) => void;
}

export default function ModbusInspectorTab({ frame, onControl }: Props) {
  const [dirFilter, setDirFilter] = useState<"ALL" | "PLC" | "ML" | "SCADA">("ALL");
  const allRegisters = frame?.modbus.registers ?? [];
  const registers = allRegisters.filter((r) =>
    dirFilter === "ALL" ? true : r.direction.startsWith(dirFilter)
  );
  const coils = frame?.modbus.coils ?? [];
  const plcHb = frame?.connection.plc_heartbeat ?? 0;
  const mlHb = frame?.connection.ml_heartbeat ?? 0;

  const handleCoilClick = (name: string, currentVal: boolean) => {
    if (!onControl) return;
    if (name === "PUMP_RUN_CMD") onControl(currentVal ? "stop" : "start");
    else if (name === "AUTO_PROTECT_EN") onControl("set_auto_protect", !currentVal);
    else if (name === "TRIP_RESET_CMD") onControl("reset_trip", true);
    else if (name === "EMERGENCY_STOP") onControl("e_stop", !currentVal);
  };

  const isWritableCoil = (name: string) =>
    ["PUMP_RUN_CMD", "AUTO_PROTECT_EN", "TRIP_RESET_CMD", "EMERGENCY_STOP"].includes(name);

  return (
    <div className="space-y-3">
      {/* Live Transaction Summary */}
      <div className="grid grid-cols-1 divide-y divide-line-soft rounded-sm border border-line bg-panel font-mono text-[11px] sm:grid-cols-4 sm:divide-x sm:divide-y-0">
        <div className="px-3.5 py-2.5">
          <div className="text-[10px] text-ink-3">MODBUS TARGET</div>
          <div className="mt-0.5 font-semibold text-ink">
            {frame?.connection.plc_host ?? "127.0.0.1:5020"} (UID 1)
          </div>
        </div>
        <div className="px-3.5 py-2.5">
          <div className="text-[10px] text-ink-3">FC03 READ HR[0..17]</div>
          <div className="mt-0.5 text-ink-2">OK · 36 bytes · PLC HB #{plcHb}</div>
        </div>
        <div className="px-3.5 py-2.5">
          <div className="text-[10px] text-ink-3">FC16 WRITE HR[9..15]</div>
          <div className="mt-0.5 text-ink-2">ML → PLC · ML HB #{mlHb}</div>
        </div>
        <div className="px-3.5 py-2.5">
          <div className="text-[10px] text-ink-3">FC05 WRITE CO[1..3]</div>
          <div
            className={`mt-0.5 font-semibold ${
              frame?.ai.auto_tripped
                ? "text-alarm"
                : frame?.ai.warning_alarm
                ? "text-warn"
                : "text-ink-2"
            }`}
          >
            {frame?.ai.auto_tripped
              ? "AUTO_TRIP = 1"
              : frame?.ai.warning_alarm
              ? "WARNING = 1"
              : "ALL ALARMS = 0"}
          </div>
        </div>
      </div>

      <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
        {/* Holding Registers */}
        <Panel
          className="xl:col-span-8"
          title="Holding Registers (FC03 / FC06 / FC16) — 40001..40018"
          meta={
            <div className="flex items-center gap-1 font-mono text-[10px]">
              {(["ALL", "PLC", "ML", "SCADA"] as const).map((f) => (
                <button
                  key={f}
                  onClick={() => setDirFilter(f)}
                  className={`rounded-sm border px-2 py-0.5 transition-colors ${
                    dirFilter === f
                      ? "border-accent bg-raised text-ink"
                      : "border-line-soft bg-sunken text-ink-3 hover:text-ink"
                  }`}
                >
                  {f}
                </button>
              ))}
            </div>
          }
          bodyClass="p-0 overflow-x-auto"
        >
          <table className="w-full text-left font-mono text-[11px]">
            <thead className="border-b border-line-soft bg-sunken text-[10px] uppercase text-ink-3">
              <tr>
                <th className="px-3 py-2">Addr</th>
                <th className="px-3 py-2">0-Idx</th>
                <th className="px-3 py-2">Tag</th>
                <th className="px-3 py-2 text-right">Raw</th>
                <th className="px-3 py-2 text-right">Hex</th>
                <th className="px-3 py-2 text-right">Scale</th>
                <th className="px-3 py-2 text-right">Value</th>
                <th className="px-3 py-2">Direction</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line-soft">
              {registers.map((r) => (
                <tr key={r.address} className="hover:bg-raised/60">
                  <td className="px-3 py-1.5 text-ink-2">{r.modbus_addr}</td>
                  <td className="px-3 py-1.5 text-ink-3">{r.address}</td>
                  <td className="px-3 py-1.5 font-medium text-ink">{r.name}</td>
                  <td className="px-3 py-1.5 text-right text-ink">{r.raw}</td>
                  <td className="px-3 py-1.5 text-right text-ink-3">
                    0x{r.raw.toString(16).toUpperCase().padStart(4, "0")}
                  </td>
                  <td className="px-3 py-1.5 text-right text-ink-3">÷{r.scale}</td>
                  <td className="px-3 py-1.5 text-right font-semibold text-ink">
                    {r.eng_value}{" "}
                    <span className="text-[10px] font-normal text-ink-3">{r.unit}</span>
                  </td>
                  <td className="px-3 py-1.5 text-[10px] text-ink-2">{r.direction}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>

        {/* Coils */}
        <Panel
          className="xl:col-span-4"
          title="Coils (FC01 / FC05) — 00001..00008"
          meta={<span className="font-mono text-[10px]">Click writable coils</span>}
          bodyClass="p-0 divide-y divide-line-soft"
        >
          {coils.map((c) => {
            const isAlarmCoil =
              c.name.includes("ALARM") ||
              c.name.includes("TRIP") ||
              c.name.includes("EMERGENCY");
            const writable = isWritableCoil(c.name) && Boolean(onControl);
            return (
              <div
                key={c.address}
                className="flex items-center justify-between px-3 py-2 font-mono text-[11px]"
              >
                <div>
                  <div className="flex items-center gap-2">
                    <span className="text-ink-3">{c.modbus_addr}</span>
                    <span className="font-medium text-ink">{c.name}</span>
                  </div>
                  <div className="text-[10px] text-ink-3">{c.direction}</div>
                </div>
                {writable ? (
                  <button
                    onClick={() => handleCoilClick(c.name, c.value)}
                    className={`rounded-sm border px-2.5 py-1 text-[10px] font-semibold transition-colors ${
                      c.value
                        ? isAlarmCoil
                          ? "border-alarm bg-alarm/20 text-red-200 hover:bg-alarm/30"
                          : "border-ok/60 bg-ok/15 text-emerald-200 hover:bg-ok/25"
                        : "border-line bg-raised text-ink-2 hover:border-ink-2 hover:text-ink"
                    }`}
                  >
                    {c.name === "TRIP_RESET_CMD" ? "PULSE" : c.value ? "1 (ON)" : "0 (OFF)"}
                  </button>
                ) : (
                  <span
                    className={`rounded-sm border px-2 py-0.5 text-[10px] font-semibold ${
                      c.value
                        ? isAlarmCoil
                          ? "border-alarm bg-alarm/20 text-red-200"
                          : "border-ok/60 bg-ok/15 text-emerald-200"
                        : "border-line-soft bg-sunken text-ink-3"
                    }`}
                  >
                    {c.value ? "1 (TRUE)" : "0 (FALSE)"}
                  </span>
                )}
              </div>
            );
          })}
        </Panel>
      </div>
    </div>
  );
}
