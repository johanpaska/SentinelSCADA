"use client";

import React, { useCallback, useEffect, useRef, useState } from "react";
import AlarmAndCmmsTab from "@/components/AlarmAndCmmsTab";
import AiDiagnosticsCard from "@/components/AiDiagnosticsCard";
import BenchmarkTab from "@/components/BenchmarkTab";
import EventFeedCard from "@/components/EventFeedCard";
import FaultInjectorLab from "@/components/FaultInjectorLab";
import GuidedDemoBanner from "@/components/GuidedDemoBanner";
import MiniPidDiagram from "@/components/MiniPidDiagram";
import ModbusInspectorTab from "@/components/ModbusInspectorTab";
import PumpCurveCard from "@/components/PumpCurveCard";
import SensorFingerprintCard from "@/components/SensorFingerprintCard";
import SensorKpiGrid from "@/components/SensorKpiGrid";
import TelemetryTrendChart from "@/components/TelemetryTrendChart";
import TopStatusBar, { ViewId } from "@/components/TopStatusBar";
import { playControlRoomTone } from "@/lib/alarmAudio";
import {
  BrowserScadaSimulator,
  DEFAULT_BENCHMARK_METRICS,
} from "@/lib/browserSimulator";
import {
  BenchmarkMetrics,
  ChartPoint,
  GuidedScenario,
  IncidentRecord,
  TelemetryFrame,
  WorkOrderRecord,
} from "@/lib/types";

const INITIAL_DEMO_MODE: "live" | "static" =
  process.env.NEXT_PUBLIC_DEMO_MODE === "static" ? "static" : "live";
const FUXA_URL = process.env.NEXT_PUBLIC_FUXA_URL || "http://localhost:1881";

function toChartPoint(f: TelemetryFrame): ChartPoint {
  return {
    time: new Date(f.ts * 1000).toLocaleTimeString([], {
      hour12: false,
      minute: "2-digit",
      second: "2-digit",
    }),
    ts: f.ts,
    rpm: f.readings.rpm,
    temp: f.readings.temp,
    vib: f.readings.vib,
    press: f.readings.press,
    flow: f.readings.flow,
    curr: f.readings.curr,
    health: f.ai.health_score,
    aiWarn: f.ai.warning_alarm,
    staticWarn: f.plc.static_alarm_any,
  };
}

export default function ControlRoomPage() {
  const [activeView, setActiveView] = useState<ViewId>("overview");
  const [demoMode, setDemoMode] = useState<"live" | "static">(INITIAL_DEMO_MODE);
  const [soundEnabled, setSoundEnabled] = useState(false);
  const [frame, setFrame] = useState<TelemetryFrame | null>(null);
  const [history, setHistory] = useState<ChartPoint[]>([]);
  const [incidents, setIncidents] = useState<IncidentRecord[]>([]);
  const [workOrders, setWorkOrders] = useState<WorkOrderRecord[]>([]);
  const [metrics, setMetrics] = useState<BenchmarkMetrics | null>(null);
  const [benchmarkRunning, setBenchmarkRunning] = useState(false);

  const simRef = useRef<BrowserScadaSimulator | null>(null);
  const sseErrorCountRef = useRef(0);
  const prevAlarmStateRef = useRef({ warn: false, crit: false, trip: false });

  useEffect(() => {
    if (!frame) return;
    const prev = prevAlarmStateRef.current;
    const curr = {
      warn: frame.ai.warning_alarm,
      crit: frame.ai.critical_alarm,
      trip: frame.ai.auto_tripped,
    };
    if (soundEnabled) {
      if (curr.trip && !prev.trip) playControlRoomTone("trip");
      else if (curr.crit && !prev.crit) playControlRoomTone("critical");
      else if (curr.warn && !prev.warn) playControlRoomTone("warning");
    }
    prevAlarmStateRef.current = curr;
  }, [frame, soundEnabled]);

  const fetchAuxiliaryLive = useCallback(async () => {
    try {
      const [incRes, woRes, metRes] = await Promise.all([
        fetch("/api/proxy/ml/api/incidents"),
        fetch("/api/proxy/ml/api/work-orders"),
        fetch("/api/proxy/ml/api/metrics"),
      ]);
      if (incRes.ok) {
        const d = await incRes.json();
        setIncidents(d.incidents || []);
      }
      if (woRes.ok) {
        const d = await woRes.json();
        setWorkOrders(d.work_orders || []);
      }
      if (metRes.ok) {
        setMetrics(await metRes.json());
      }
    } catch {
      // Handled gracefully
    }
  }, []);

  useEffect(() => {
    if (demoMode === "static") {
      if (!simRef.current) simRef.current = new BrowserScadaSimulator();
      setMetrics(DEFAULT_BENCHMARK_METRICS);

      const tickOnce = () => {
        if (!simRef.current) return;
        const nextFrame = simRef.current.step();
        setFrame(nextFrame);
        setHistory((prev) => [...prev.slice(-89), toChartPoint(nextFrame)]);
        setIncidents([...simRef.current.incidents]);
        setWorkOrders([...simRef.current.workOrders]);
      };

      tickOnce();
      const timer = setInterval(tickOnce, 1000);
      return () => clearInterval(timer);
    }

    let closed = false;
    sseErrorCountRef.current = 0;

    fetchAuxiliaryLive();
    fetch("/api/proxy/ml/api/history?minutes=3")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (closed || !data?.samples?.length) return;
        const pts: ChartPoint[] = data.samples
          .slice(-90)
          .map((s: Record<string, number>) => ({
            time: new Date(s.ts * 1000).toLocaleTimeString([], {
              hour12: false,
              minute: "2-digit",
              second: "2-digit",
            }),
            ts: s.ts,
            rpm: s.rpm,
            temp: s.temp,
            vib: s.vib,
            press: s.press,
            flow: s.flow,
            curr: s.curr,
            health: s.health_score,
            aiWarn: Boolean(s.ai_warning),
            staticWarn: Boolean(s.static_alarm_any),
          }));
        setHistory(pts);
      })
      .catch(() => {});

    const es = new EventSource("/api/stream");
    es.onmessage = (evt) => {
      sseErrorCountRef.current = 0;
      try {
        const parsed: TelemetryFrame = JSON.parse(evt.data);
        setFrame(parsed);
        setHistory((prev) => [...prev.slice(-89), toChartPoint(parsed)]);
        if (parsed.new_work_order) {
          fetchAuxiliaryLive();
        }
      } catch {
        // Ignore keepalive
      }
    };

    es.onerror = () => {
      sseErrorCountRef.current += 1;
      if (sseErrorCountRef.current >= 4 && !closed) {
        es.close();
        setDemoMode("static");
      }
    };

    const auxInterval = setInterval(fetchAuxiliaryLive, 4000);
    return () => {
      closed = true;
      es.close();
      clearInterval(auxInterval);
    };
  }, [demoMode, fetchAuxiliaryLive]);

  const handleInjectFault = async (
    mode: number,
    severity: number,
    rampSpeed: "slow" | "normal" | "fast"
  ) => {
    if (demoMode === "static") {
      simRef.current?.injectFault(mode, severity, rampSpeed);
      return;
    }
    await fetch("/api/proxy/plc/api/fault", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ mode, severity, ramp_speed: rampSpeed }),
    });
  };

  const handleControl = async (
    action: "start" | "stop" | "reset_trip" | "e_stop" | "set_auto_protect",
    value?: boolean
  ) => {
    if (demoMode === "static") {
      simRef.current?.control(action, value);
      return;
    }
    await fetch("/api/proxy/plc/api/control", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ action, value }),
    });
  };

  const handleSetpoint = async (rpm: number, valve: number) => {
    if (demoMode === "static") {
      simRef.current?.setSetpoints(rpm, valve);
      return;
    }
    await fetch("/api/proxy/plc/api/setpoint", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ rpm_setpoint: rpm, valve_opening_pct: valve }),
    });
  };

  const handleStartGuidedDemo = async (scenario: GuidedScenario) => {
    if (scenario === "valve_blockage") setActiveView("diagnostics");
    else setActiveView("overview");

    if (demoMode === "static") {
      simRef.current?.startGuidedDemo(scenario);
      return;
    }
    await fetch("/api/proxy/ml/api/demo/guided", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ scenario }),
    });
  };

  const handleStopGuidedDemo = async () => {
    if (demoMode === "static") {
      simRef.current?.stopGuidedDemo();
      return;
    }
    await fetch("/api/proxy/ml/api/demo/stop", { method: "POST" });
  };

  const handleAckIncident = async (id: number) => {
    if (demoMode === "static") {
      simRef.current?.ackIncident(id);
      if (simRef.current) setIncidents([...simRef.current.incidents]);
      return;
    }
    await fetch(`/api/proxy/ml/api/incidents/${id}/ack`, { method: "POST" });
    fetchAuxiliaryLive();
  };

  const handleUpdateWorkOrder = async (
    id: number,
    status: WorkOrderRecord["status"]
  ) => {
    if (demoMode === "static") {
      simRef.current?.updateWorkOrder(id, status);
      if (simRef.current) setWorkOrders([...simRef.current.workOrders]);
      return;
    }
    await fetch(`/api/proxy/ml/api/work-orders/${id}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ status }),
    });
    fetchAuxiliaryLive();
  };

  const handleExportCsv = () => {
    if (demoMode === "static") {
      const header = "time,rpm,temp,vib,press,flow,curr,health_score\n";
      const rows = history
        .map(
          (p) =>
            `${p.time},${p.rpm},${p.temp},${p.vib},${p.press},${p.flow},${p.curr},${p.health}`
        )
        .join("\n");
      const blob = new Blob([header + rows], { type: "text/csv" });
      const url = URL.createObjectURL(blob);
      const a = document.createElement("a");
      a.href = url;
      a.download = "sentinel-scada-browser-sim.csv";
      a.click();
      URL.revokeObjectURL(url);
      return;
    }
    window.open("/api/proxy/ml/api/export/csv?minutes=60", "_blank");
  };

  const handleRerunBenchmark = async () => {
    if (demoMode === "static") {
      setMetrics({
        ...DEFAULT_BENCHMARK_METRICS,
        evaluated_at: Date.now() / 1000,
      });
      return;
    }
    setBenchmarkRunning(true);
    try {
      const res = await fetch("/api/proxy/ml/api/benchmark/run", {
        method: "POST",
      });
      if (res.ok) setMetrics(await res.json());
    } finally {
      setBenchmarkRunning(false);
    }
  };

  return (
    <div className="flex min-h-screen flex-col bg-canvas text-ink">
      <TopStatusBar
        activeView={activeView}
        onSelectView={setActiveView}
        frame={frame}
        incidents={incidents}
        onAckIncident={handleAckIncident}
        demoMode={demoMode}
        onToggleDemoMode={() =>
          setDemoMode((m) => (m === "live" ? "static" : "live"))
        }
        soundEnabled={soundEnabled}
        onToggleSound={() => setSoundEnabled((s) => !s)}
        onStartGuidedDemo={handleStartGuidedDemo}
        onStopGuidedDemo={handleStopGuidedDemo}
        onResetTrip={() => handleControl("reset_trip", true)}
        onToggleAutoProtect={() =>
          handleControl("set_auto_protect", !(frame?.plc.auto_protect_en ?? true))
        }
        fuxaUrl={FUXA_URL}
      />

      <main className="mx-auto w-full max-w-[1440px] flex-1 p-3.5">
        {demoMode === "static" && (
          <div className="mb-3 flex flex-wrap items-center justify-between gap-2 rounded-sm border border-line bg-panel px-3.5 py-2 text-[12px] text-ink-2">
            <span>
              <strong>Browser Simulation Mode:</strong> Client-side physics twin active. Run Docker stack for live Modbus TCP (:5020) &amp; FUXA SCADA (:1881).
            </span>
            <button
              onClick={() => setDemoMode("live")}
              className="rounded-sm border border-line bg-raised px-2.5 py-0.5 font-mono text-[11px] text-ink hover:border-accent"
            >
              Reconnect Live
            </button>
          </div>
        )}

        <GuidedDemoBanner
          demo={frame?.guided_demo}
          onStop={handleStopGuidedDemo}
        />

        {activeView === "overview" && (
          <div className="space-y-3">
            <SensorKpiGrid
              readings={frame?.readings ?? null}
              history={history}
              plcState={frame?.plc.state ?? 2}
            />

            <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
              <div className="space-y-3 xl:col-span-8">
                <MiniPidDiagram frame={frame} />
                <TelemetryTrendChart history={history} frame={frame} height={240} />
              </div>

              <div className="space-y-3 xl:col-span-4">
                <AiDiagnosticsCard frame={frame} />
                <FaultInjectorLab
                  frame={frame}
                  onInjectFault={handleInjectFault}
                  onControl={handleControl}
                  onSetpoint={handleSetpoint}
                />
              </div>
            </div>
          </div>
        )}

        {activeView === "diagnostics" && (
          <div className="space-y-3">
            <SensorKpiGrid
              readings={frame?.readings ?? null}
              history={history}
              plcState={frame?.plc.state ?? 2}
            />

            <div className="grid grid-cols-1 gap-3 lg:grid-cols-2">
              <PumpCurveCard frame={frame} history={history} />
              <SensorFingerprintCard frame={frame} />
            </div>

            <div className="grid grid-cols-1 gap-3 xl:grid-cols-12">
              <div className="xl:col-span-7">
                <TelemetryTrendChart history={history} frame={frame} height={235} />
              </div>
              <div className="xl:col-span-5">
                <EventFeedCard events={frame?.recent_events ?? []} />
              </div>
            </div>
          </div>
        )}

        {activeView === "modbus" && (
          <ModbusInspectorTab frame={frame} onControl={handleControl} />
        )}

        {activeView === "alarms" && (
          <AlarmAndCmmsTab
            incidents={incidents}
            workOrders={workOrders}
            onAckIncident={handleAckIncident}
            onUpdateWorkOrder={handleUpdateWorkOrder}
            onExportCsv={handleExportCsv}
          />
        )}

        {activeView === "benchmark" && (
          <BenchmarkTab
            metrics={metrics}
            running={benchmarkRunning}
            onRerun={handleRerunBenchmark}
          />
        )}
      </main>
    </div>
  );
}
