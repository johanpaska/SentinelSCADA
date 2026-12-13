"use client";

import React, { useState } from "react";
import { AlertOctagon, Play, RotateCcw, Square } from "lucide-react";
import Panel from "@/components/Panel";
import { FAULT_CATALOG, TelemetryFrame } from "@/lib/types";

interface Props {
  frame: TelemetryFrame | null;
  onInjectFault: (mode: number, severity: number, rampSpeed: "slow" | "normal" | "fast") => void;
  onControl: (action: "start" | "stop" | "reset_trip" | "e_stop" | "set_auto_protect", value?: boolean) => void;
  onSetpoint: (rpm: number, valve: number) => void;
}

export default function FaultInjectorLab({
  frame,
  onInjectFault,
  onControl,
  onSetpoint,
}: Props) {
  const [severity, setSeverity] = useState(1.0);
  const [rampSpeed, setRampSpeed] = useState<"slow" | "normal" | "fast">("normal");
  const [rpmSp, setRpmSp] = useState(1485);
  const [valveSp, setValveSp] = useState(100);

  const activeFault = frame?.plc.fault_mode_actual ?? 0;
  const plcState = frame?.plc.state ?? 2;

  return (
    <Panel
      title="Fault Injection & PLC Controls"
      meta={<span className="font-mono text-[11px]">HR 40007 = {activeFault}</span>}
      bodyClass="space-y-3 p-3"
    >
      {/* Fault Mode Selector */}
      <div>
        <div className="mb-1.5 text-[11px] font-medium text-ink-3">
          Simulation Fault Mode
        </div>
        <div className="grid grid-cols-2 gap-1.5">
          {FAULT_CATALOG.map((item) => {
            const isActive = activeFault === item.code;
            const isNormal = item.code === 0;
            return (
              <button
                key={item.code}
                onClick={() => onInjectFault(item.code, severity, rampSpeed)}
                className={`rounded-sm border px-2.5 py-1.5 text-left text-[12px] transition-colors ${
                  isActive
                    ? isNormal
                      ? "border-accent bg-raised font-medium text-ink"
                      : "border-warn bg-[#262015] font-medium text-amber-200"
                    : "border-line-soft bg-sunken text-ink-2 hover:border-line hover:text-ink"
                }`}
              >
                <span className="mr-1.5 font-mono text-[10px] text-ink-3">
                  {item.code}
                </span>
                {item.short}
              </button>
            );
          })}
        </div>
      </div>

      {/* Severity & Ramp */}
      <div className="grid grid-cols-2 gap-3 rounded-sm border border-line-soft bg-sunken p-2.5">
        <div>
          <div className="flex justify-between font-mono text-[11px] text-ink-2">
            <span>Severity</span>
            <span className="text-ink">{Math.round(severity * 100)}%</span>
          </div>
          <input
            type="range"
            min={0.4}
            max={1.15}
            step={0.05}
            value={severity}
            onChange={(e) => setSeverity(parseFloat(e.target.value))}
            className="mt-1.5 w-full"
          />
        </div>
        <div>
          <div className="font-mono text-[11px] text-ink-2">Ramp Rate</div>
          <div className="mt-1 grid grid-cols-3 gap-1">
            {(["slow", "normal", "fast"] as const).map((r) => (
              <button
                key={r}
                onClick={() => setRampSpeed(r)}
                className={`rounded-sm border py-0.5 font-mono text-[10px] uppercase transition-colors ${
                  rampSpeed === r
                    ? "border-accent bg-raised text-ink"
                    : "border-line-soft bg-panel text-ink-3 hover:text-ink"
                }`}
              >
                {r}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Process Setpoints */}
      <div className="rounded-sm border border-line-soft bg-sunken p-2.5">
        <div className="mb-1.5 flex items-center justify-between">
          <span className="font-mono text-[11px] text-ink-2">
            Setpoints (HR 40017 / 40018)
          </span>
          <button
            onClick={() => onSetpoint(rpmSp, valveSp)}
            className="rounded-sm border border-line bg-raised px-2 py-0.5 font-mono text-[10px] text-ink hover:border-accent"
          >
            Write PLC
          </button>
        </div>
        <div className="grid grid-cols-2 gap-3">
          <div>
            <div className="flex justify-between font-mono text-[10px] text-ink-3">
              <span>RPM SP</span>
              <span className="text-ink-2">{rpmSp}</span>
            </div>
            <input
              type="range"
              min={1250}
              max={1540}
              step={5}
              value={rpmSp}
              onChange={(e) => setRpmSp(parseInt(e.target.value, 10))}
              className="mt-1 w-full"
            />
          </div>
          <div>
            <div className="flex justify-between font-mono text-[10px] text-ink-3">
              <span>VLV-101</span>
              <span className="text-ink-2">{valveSp}%</span>
            </div>
            <input
              type="range"
              min={30}
              max={100}
              step={5}
              value={valveSp}
              onChange={(e) => setValveSp(parseInt(e.target.value, 10))}
              className="mt-1 w-full"
            />
          </div>
        </div>
      </div>

      {/* PLC Commands */}
      <div>
        <div className="mb-1.5 text-[11px] font-medium text-ink-3">
          PLC Commands &amp; Safety Interlocks
        </div>
        <div className="grid grid-cols-4 gap-1.5">
          <button
            onClick={() => onControl("start")}
            className="inline-flex items-center justify-center gap-1 rounded-sm border border-line bg-raised py-1.5 text-[12px] font-medium text-ink hover:border-ink-2"
          >
            <Play className="h-3 w-3" /> Start
          </button>
          <button
            onClick={() => onControl("stop")}
            className="inline-flex items-center justify-center gap-1 rounded-sm border border-line bg-raised py-1.5 text-[12px] font-medium text-ink-2 hover:border-ink-2 hover:text-ink"
          >
            <Square className="h-3 w-3" /> Stop
          </button>
          <button
            onClick={() => onControl("reset_trip", true)}
            className={`inline-flex items-center justify-center gap-1 rounded-sm border py-1.5 text-[12px] font-medium transition-colors ${
              plcState === 3 || plcState === 4
                ? "border-warn bg-warn/20 text-amber-200"
                : "border-line bg-raised text-ink-2 hover:border-ink-2 hover:text-ink"
            }`}
          >
            <RotateCcw className="h-3 w-3" /> Reset
          </button>
          <button
            onClick={() => onControl("e_stop", true)}
            className="inline-flex items-center justify-center gap-1 rounded-sm border border-alarm/70 bg-alarm/20 py-1.5 text-[12px] font-semibold text-red-200 hover:bg-alarm/30"
          >
            <AlertOctagon className="h-3 w-3" /> E-Stop
          </button>
        </div>
      </div>

      {frame?.ai.critical_streak_sec ? (
        <div className="flex items-center justify-between rounded-sm border border-alarm/60 bg-[#271817] px-2.5 py-1.5 font-mono text-[11px] text-red-200">
          <span>Auto-Trip Timer (Coil 00004)</span>
          <span className="font-semibold">{frame.ai.critical_streak_sec} / 5 s</span>
        </div>
      ) : null}
    </Panel>
  );
}
