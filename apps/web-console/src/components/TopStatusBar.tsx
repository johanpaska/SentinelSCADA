"use client";

import React, { useEffect, useState } from "react";
import {
  Check,
  ChevronDown,
  ExternalLink,
  Play,
  RotateCcw,
  Square,
  Volume2,
  VolumeX,
} from "lucide-react";
import { GuidedScenario, IncidentRecord, TelemetryFrame } from "@/lib/types";

export type ViewId = "overview" | "diagnostics" | "modbus" | "alarms" | "benchmark";

interface Props {
  activeView: ViewId;
  onSelectView: (view: ViewId) => void;
  frame: TelemetryFrame | null;
  incidents: IncidentRecord[];
  onAckIncident: (id: number) => void;
  demoMode: "live" | "static";
  onToggleDemoMode: () => void;
  soundEnabled: boolean;
  onToggleSound: () => void;
  onStartGuidedDemo: (scenario: GuidedScenario) => void;
  onStopGuidedDemo: () => void;
  onResetTrip: () => void;
  onToggleAutoProtect: () => void;
  fuxaUrl: string;
}

const TABS: { id: ViewId; label: string }[] = [
  { id: "overview", label: "Overview" },
  { id: "diagnostics", label: "Diagnostics & Curves" },
  { id: "modbus", label: "Modbus Registers" },
  { id: "alarms", label: "Alarms & CMMS" },
  { id: "benchmark", label: "Model Benchmark" },
];

const DEMO_SCENARIOS: { id: GuidedScenario; title: string; subtitle: string; duration: string }[] = [
  {
    id: "bearing_wear",
    title: "Bearing Wear → Auto-Trip",
    subtitle: "Gradual drift, early warning lead time & CMMS ticket",
    duration: "45s",
  },
  {
    id: "sensor_fault",
    title: "RTD Sensor Fault Guard",
    subtitle: "Frozen RTD isolated without false plant shutdown",
    duration: "26s",
  },
  {
    id: "valve_blockage",
    title: "Valve Blockage (Dead-Head)",
    subtitle: "H–Q operating point shifts into dead-head zone",
    duration: "35s",
  },
];

/**
 * Authentic Industrial SCADA Application Shell (WinCC / Ignition / AVEVA pattern):
 * 1. Top Title & Plant Path bar (no fake app logo box, live clock, PLC state, comms link)
 * 2. ISA-18.2 Top Alarm Banner (1-line active alarm summary with direct ACK)
 * 3. Plain underline tab navigation + operational controls
 */
export default function TopStatusBar({
  activeView,
  onSelectView,
  frame,
  incidents,
  onAckIncident,
  demoMode,
  onToggleDemoMode,
  soundEnabled,
  onToggleSound,
  onStartGuidedDemo,
  onStopGuidedDemo,
  onResetTrip,
  onToggleAutoProtect,
  fuxaUrl,
}: Props) {
  const [menuOpen, setMenuOpen] = useState(false);
  const [clock, setClock] = useState("");

  useEffect(() => {
    const update = () =>
      setClock(new Date().toLocaleTimeString([], { hour12: false }));
    update();
    const id = setInterval(update, 1000);
    return () => clearInterval(id);
  }, []);

  const isGuidedActive = frame?.guided_demo?.active ?? false;
  const connStatus = frame?.connection.status ?? "CONNECTING";
  const isConnected = connStatus === "CONNECTED" || connStatus === "BROWSER_SIM";
  const state = frame?.plc.state ?? 2;
  const stateLabel = frame?.plc.state_label ?? "RUNNING";
  const autoProtect = frame?.plc.auto_protect_en ?? true;

  const activeAlarms = incidents.filter(
    (i) => i.status === "ACTIVE_UNACK" || i.status === "ACTIVE_ACK" || i.status === "RTN_UNACK"
  );
  const latestUnacked = incidents.find(
    (i) => i.status === "ACTIVE_UNACK" || i.status === "RTN_UNACK"
  );
  const bannerIncident = latestUnacked ?? activeAlarms[0] ?? null;

  return (
    <header className="sticky top-0 z-30 border-b border-line bg-panel">
      {/* Row 1: Plant Breadcrumb, Link Health, PLC State & Clock */}
      <div className="flex min-h-10 flex-wrap items-center justify-between gap-3 border-b border-line-soft bg-sunken px-4 py-1.5">
        <div className="flex items-center gap-2 text-[12px]">
          <span className="font-semibold tracking-tight text-ink">SentinelSCADA</span>
          <span className="text-ink-3">/</span>
          <span className="font-mono text-[11px] text-ink-2">
            PLANT-01 / COOLING-LOOP / PUMP-101
          </span>
          <span
            className={`ml-1.5 inline-flex items-center gap-1.5 rounded-sm border px-2 py-0.5 font-mono text-[11px] font-medium ${
              state === 4
                ? "border-alarm/60 bg-alarm/15 text-red-200"
                : state === 3
                ? "border-warn/60 bg-warn/15 text-amber-200"
                : "border-line bg-raised text-ink"
            }`}
          >
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                state === 4
                  ? "bg-alarm"
                  : state === 3
                  ? "bg-warn"
                  : state === 2
                  ? "bg-ok"
                  : "bg-ink-3"
              }`}
            />
            PLC: {stateLabel}
          </span>
        </div>

        <div className="flex flex-wrap items-center gap-3 font-mono text-[11px] text-ink-2">
          <span className="hidden items-center gap-1.5 md:inline-flex">
            <span
              className={`h-1.5 w-1.5 rounded-full ${
                isConnected ? "bg-ok" : "bg-warn"
              }`}
            />
            {connStatus === "CONNECTED"
              ? `Modbus ${frame?.connection.plc_host}`
              : connStatus === "BROWSER_SIM"
              ? "Browser Sim"
              : connStatus}
          </span>

          <span className="hidden text-ink-3 lg:inline">|</span>
          <span className="hidden text-ink-2 lg:inline">
            HB {frame?.connection.plc_heartbeat ?? "--"}/{frame?.connection.ml_heartbeat ?? "--"}
          </span>
          <span className="hidden text-ink-3 lg:inline">|</span>
          <span className="hidden text-ink-2 lg:inline">
            ML {frame ? `${frame.connection.inference_ms.toFixed(1)} ms` : "--"}
          </span>
          <span className="hidden text-ink-3 sm:inline">|</span>
          <span className="text-ink-2">{clock || "--:--:--"}</span>

          <button
            onClick={onToggleDemoMode}
            className="rounded-sm border border-line bg-raised px-2 py-0.5 text-[11px] text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
            title="Switch between Live Modbus TCP backend and Browser Simulation"
          >
            {demoMode === "live" ? "Live" : "Sim"}
          </button>

          <button
            onClick={onToggleSound}
            title={soundEnabled ? "Mute Alarm Audio" : "Enable Alarm Audio"}
            className={`rounded-sm border p-1 transition-colors ${
              soundEnabled
                ? "border-warn/60 bg-warn/15 text-warn"
                : "border-line bg-raised text-ink-3 hover:text-ink"
            }`}
          >
            {soundEnabled ? <Volume2 className="h-3.5 w-3.5" /> : <VolumeX className="h-3.5 w-3.5" />}
          </button>

          <a
            href={fuxaUrl}
            target="_blank"
            rel="noopener noreferrer"
            className="inline-flex items-center gap-1 rounded-sm border border-line bg-raised px-2 py-0.5 text-[11px] text-ink-2 transition-colors hover:border-ink-3 hover:text-ink"
          >
            FUXA HMI
            <ExternalLink className="h-3 w-3" />
          </a>
        </div>
      </div>

      {/* Row 2: ISA-18.2 Single-Line Alarm Banner */}
      <div
        className={`flex min-h-8 items-center justify-between gap-3 border-b px-4 py-1 font-mono text-[11px] ${
          bannerIncident
            ? bannerIncident.severity === "TRIP" || bannerIncident.severity === "CRITICAL"
              ? "border-alarm/40 bg-[#271817] text-red-100"
              : "border-warn/40 bg-[#251f15] text-amber-100"
            : "border-line-soft bg-canvas text-ink-3"
        }`}
      >
        {bannerIncident ? (
          <>
            <div className="flex min-w-0 items-center gap-2 truncate">
              <span
                className={`shrink-0 rounded-sm px-1.5 py-0.2 text-[10px] font-semibold ${
                  bannerIncident.severity === "TRIP" || bannerIncident.severity === "CRITICAL"
                    ? "bg-alarm text-white"
                    : "bg-warn text-black"
                }`}
              >
                {bannerIncident.severity}
              </span>
              <span className="shrink-0 text-ink-2">
                {new Date(bannerIncident.started_at * 1000).toLocaleTimeString([], {
                  hour12: false,
                })}
              </span>
              <span className="truncate font-sans text-[12px] font-medium text-ink">
                PUMP-101 — {bannerIncident.fault_label} (Health {bannerIncident.min_health_score}%,{" "}
                {bannerIncident.status})
              </span>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              {latestUnacked && (
                <button
                  onClick={() => onAckIncident(latestUnacked.id)}
                  className="inline-flex items-center gap-1 rounded-sm border border-line bg-raised px-2 py-0.5 text-[10px] font-medium text-ink hover:border-ink-2"
                >
                  <Check className="h-3 w-3" />
                  Acknowledge
                </button>
              )}
              <button
                onClick={() => onSelectView("alarms")}
                className="text-[10px] text-ink-2 underline hover:text-ink"
              >
                View all ({activeAlarms.length})
              </button>
            </div>
          </>
        ) : (
          <div className="flex w-full items-center justify-between">
            <span>Alarm Banner: No active process or ML alarms — normal steady-state monitoring</span>
            <span className="hidden sm:inline">
              ISO 10816-3 Zone {frame?.physics_derived?.iso_10816_zone ?? "A"} · Efficiency{" "}
              {frame?.physics_derived ? `${frame.physics_derived.efficiency_pct.toFixed(1)}%` : "--"}
            </span>
          </div>
        )}
      </div>

      {/* Row 3: Standard Engineering Tab Bar + Interlock Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-4">
        <nav className="-mb-px flex items-center gap-1 overflow-x-auto">
          {TABS.map((tab) => {
            const active = activeView === tab.id;
            const showBadge = tab.id === "alarms" && activeAlarms.length > 0;
            return (
              <button
                key={tab.id}
                onClick={() => onSelectView(tab.id)}
                className={`relative shrink-0 border-b-2 px-3 py-2.5 text-[13px] font-medium transition-colors ${
                  active
                    ? "border-accent text-ink"
                    : "border-transparent text-ink-2 hover:text-ink"
                }`}
              >
                {tab.label}
                {showBadge && (
                  <span className="ml-1.5 rounded-sm bg-alarm px-1.5 py-0.2 font-mono text-[10px] text-white">
                    {activeAlarms.length}
                  </span>
                )}
              </button>
            );
          })}
        </nav>

        <div className="flex items-center gap-2 py-1.5">
          {(state === 3 || state === 4) && (
            <button
              onClick={onResetTrip}
              className="inline-flex items-center gap-1 rounded-sm border border-warn/60 bg-warn/15 px-2.5 py-1 text-[12px] font-medium text-amber-200 hover:bg-warn/25"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              Reset Trip
            </button>
          )}

          <button
            onClick={onToggleAutoProtect}
            title="Toggle Closed-Loop Auto-Trip (Modbus Coil 00005)"
            className={`rounded-sm border px-2.5 py-1 font-mono text-[11px] transition-colors ${
              autoProtect
                ? "border-line bg-raised text-ink-2 hover:text-ink"
                : "border-warn/50 bg-warn/10 text-warn"
            }`}
          >
            Auto-Protect: {autoProtect ? "ON" : "OFF"}
          </button>

          {isGuidedActive ? (
            <button
              onClick={onStopGuidedDemo}
              className="inline-flex items-center gap-1.5 rounded-sm border border-alarm/60 bg-alarm/20 px-2.5 py-1 text-[12px] font-medium text-red-200 hover:bg-alarm/30"
            >
              <Square className="h-3 w-3 fill-current" />
              Stop Scenario
            </button>
          ) : (
            <div className="relative">
              <button
                onClick={() => setMenuOpen((o) => !o)}
                className="inline-flex items-center gap-1.5 rounded-sm border border-line bg-raised px-2.5 py-1 text-[12px] font-medium text-ink transition-colors hover:border-accent"
              >
                <Play className="h-3 w-3 fill-current text-accent" />
                Run Scenario
                <ChevronDown className="h-3.5 w-3.5 text-ink-3" />
              </button>

              {menuOpen && (
                <div className="absolute right-0 mt-1.5 w-72 rounded-sm border border-line bg-panel p-1 shadow-xl shadow-black/70">
                  <div className="border-b border-line-soft px-2.5 py-1.5 text-[11px] font-medium text-ink-3">
                    Automated Test Scenarios
                  </div>
                  {DEMO_SCENARIOS.map((sc) => (
                    <button
                      key={sc.id}
                      onClick={() => {
                        setMenuOpen(false);
                        onStartGuidedDemo(sc.id);
                      }}
                      className="flex w-full items-start justify-between gap-2 rounded-sm px-2.5 py-2 text-left transition-colors hover:bg-raised"
                    >
                      <div>
                        <div className="text-[12px] font-medium text-ink">
                          {sc.title}
                        </div>
                        <div className="text-[11px] text-ink-3">{sc.subtitle}</div>
                      </div>
                      <span className="shrink-0 font-mono text-[11px] text-ink-2">
                        {sc.duration}
                      </span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>
      </div>
    </header>
  );
}
