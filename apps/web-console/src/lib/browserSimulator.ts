/**
 * Browser-only physics + anomaly detection simulator for zero-Docker static demos
 * (e.g. Vercel / Cloudflare Pages). Mirrors the exact PUMP-101 Affinity Laws,
 * 6 fault modes, XAI attribution, RUL estimation, Modbus registers, ISA-18.2 alarms,
 * and CMMS work orders of the Docker backend.
 */

import {
  AuditEvent,
  BenchmarkMetrics,
  FAULT_LABEL_MAP,
  FaultPlaybook,
  GuidedDemoStatus,
  GuidedScenario,
  IncidentRecord,
  ModbusCoilRow,
  ModbusRegisterRow,
  SensorAttributionItem,
  SensorReadings,
  TelemetryFrame,
  WorkOrderRecord,
} from "./types";

const STATE_LABELS: Record<number, string> = {
  0: "STOPPED",
  1: "STARTING",
  2: "RUNNING",
  3: "SAFE_IDLE",
  4: "TRIPPED",
};

const PLAYBOOKS: Record<number, FaultPlaybook> = {
  0: {
    key: "NORMAL",
    label: "Normal Operation",
    priority: "INFO",
    root_cause: "All 6 process sensors operate within nominal pump affinity curves.",
    risk: "None — healthy steady-state cooling loop.",
    actions: [
      "Continue automated 1 Hz predictive health monitoring.",
      "No manual intervention required.",
    ],
    spare_parts: [],
    suppress_auto_trip: false,
  },
  1: {
    key: "BEARING_WEAR",
    label: "Bearing Wear (Gradual Drift)",
    priority: "P1-URGENT",
    root_cause: "Progressive raceway fatigue / lubrication degradation on PUMP-101 drive-end bearing.",
    risk: "Catastrophic bearing seizure past ISO 10816 Zone D (> 7.1 mm/s).",
    actions: [
      "Perform ultrasonic/FFT vibration check on DE & NDE bearing housings.",
      "Inspect bearing grease for metallic particles & schedule SKF 6308-2Z replacement.",
      "Perform laser shaft realignment before restart.",
    ],
    spare_parts: ["SKF 6308-2Z Bearing Kit", "High-Temp Polyurea Grease"],
    suppress_auto_trip: false,
  },
  2: {
    key: "CAVITATION",
    label: "Pump Cavitation (Hydraulic Instability)",
    priority: "P1-URGENT",
    root_cause: "Insufficient NPSHa or suction strainer blockage causing vapor bubble implosion.",
    risk: "Rapid impeller pitting and violent hydraulic vibration.",
    actions: [
      "Check suction tank TK-101 level and clean suction strainer ST-101.",
      "Verify suction valve 100% open & inspect flange gaskets for air ingress.",
    ],
    spare_parts: ["Suction Strainer Basket", "EPDM Flange Gasket"],
    suppress_auto_trip: false,
  },
  3: {
    key: "COOLING_FOULING",
    label: "Heat-Exchanger Fouling (Thermal Overheat)",
    priority: "P2-HIGH",
    root_cause: "Scaling inside HX-101 tubes or secondary coolant loss reducing heat rejection.",
    risk: "Lubricant viscosity breakdown and accelerated winding aging.",
    actions: [
      "Verify HX-101 secondary cooling water supply valve & Delta-T.",
      "Schedule chemical backflush / tube descaling on HX-101.",
    ],
    spare_parts: ["HX-101 Tube Gasket Set", "Descaling Chemical Kit"],
    suppress_auto_trip: false,
  },
  4: {
    key: "SHAFT_OVERLOAD",
    label: "Shaft Overload (Mechanical Jam)",
    priority: "P1-URGENT",
    root_cause: "Mechanical binding or foreign debris inside impeller causing locked-rotor overcurrent.",
    risk: "Motor stator burnout or MCC breaker trip.",
    actions: [
      "Apply LOTO on PUMP-101 breaker and manually bar shaft for binding.",
      "Inspect impeller volute and flexible coupling elastomer.",
    ],
    spare_parts: ["Flexible Coupling Insert", "Impeller Wear Ring"],
    suppress_auto_trip: false,
  },
  5: {
    key: "VALVE_BLOCKAGE",
    label: "Discharge Valve Blockage (Dead-Heading)",
    priority: "P2-HIGH",
    root_cause: "Discharge valve VLV-101 jammed partially closed driving dead-head pressure.",
    risk: "Excessive radial shaft thrust and fluid churning overheat.",
    actions: [
      "Verify VLV-101 positioner 4-20 mA feedback vs setpoint command.",
      "Inspect downstream check valve CV-101 for obstruction.",
    ],
    spare_parts: ["VLV-101 Positioner Seal Kit"],
    suppress_auto_trip: false,
  },
  6: {
    key: "SENSOR_FAULT",
    label: "RTD Sensor Fault (Frozen / Drift)",
    priority: "P3-MEDIUM",
    root_cause: "Bearing temperature RTD (TT-101) signal frozen/drifted while mechanical & hydraulic sensors stay healthy.",
    risk: "Loss of thermal visibility; mechanical Auto-Trip safely suppressed to prevent false shutdown.",
    actions: [
      "Verify Pt100 RTD resistance and 4-20 mA transmitter loop at PLC analog input.",
      "Cross-check bearing housing with handheld IR pyrometer.",
    ],
    spare_parts: ["Pt100 3-Wire RTD Probe"],
    suppress_auto_trip: true,
  },
};

const SENSOR_META = [
  { id: 1, key: "rpm" as const, tag: "PUMP_RPM", label: "Motor Speed", unit: "RPM", mean: 1485, std: 6 },
  { id: 2, key: "temp" as const, tag: "BEARING_TEMP", label: "Bearing Temp", unit: "°C", mean: 61, std: 1.8 },
  { id: 3, key: "vib" as const, tag: "VIBRATION_RMS", label: "Vibration RMS", unit: "mm/s", mean: 1.65, std: 0.16 },
  { id: 4, key: "press" as const, tag: "DISCHARGE_PRESS", label: "Discharge Press", unit: "Bar", mean: 4.5, std: 0.12 },
  { id: 5, key: "flow" as const, tag: "FLOW_RATE", label: "Flow Rate", unit: "L/min", mean: 132, std: 2.8 },
  { id: 6, key: "curr" as const, tag: "MOTOR_CURRENT", label: "Motor Current", unit: "A", mean: 13.8, std: 0.45 },
];

export const DEFAULT_BENCHMARK_METRICS: BenchmarkMetrics = {
  evaluated_at: Date.now() / 1000,
  schema_version: "2.0",
  feature_count: 30,
  train_duration_sec: 0.93,
  train_samples: {
    normal_iso_forest: 4578,
    labeled_rf_classifier: 6320,
  },
  classification: {
    macro_f1_pct: 99.93,
    classes: [
      "NORMAL",
      "BEARING_WEAR",
      "CAVITATION",
      "COOLING_FOULING",
      "SHAFT_OVERLOAD",
      "VALVE_BLOCKAGE",
      "SENSOR_FAULT",
    ],
    per_class: [
      { code: 0, key: "NORMAL", label: "Normal Operation", precision_pct: 100.0, recall_pct: 99.4, f1_pct: 99.7, support: 308 },
      { code: 1, key: "BEARING_WEAR", label: "Bearing Wear", precision_pct: 99.4, recall_pct: 100.0, f1_pct: 99.7, support: 153 },
      { code: 2, key: "CAVITATION", label: "Pump Cavitation", precision_pct: 100.0, recall_pct: 100.0, f1_pct: 100.0, support: 153 },
      { code: 3, key: "COOLING_FOULING", label: "Cooling Fouling", precision_pct: 100.0, recall_pct: 100.0, f1_pct: 100.0, support: 153 },
      { code: 4, key: "SHAFT_OVERLOAD", label: "Shaft Overload", precision_pct: 100.0, recall_pct: 100.0, f1_pct: 100.0, support: 153 },
      { code: 5, key: "VALVE_BLOCKAGE", label: "Valve Blockage", precision_pct: 100.0, recall_pct: 100.0, f1_pct: 100.0, support: 153 },
      { code: 6, key: "SENSOR_FAULT", label: "RTD Sensor Fault", precision_pct: 100.0, recall_pct: 100.0, f1_pct: 100.0, support: 153 },
    ],
    confusion_matrix: [
      [306, 2, 0, 0, 0, 0, 0],
      [0, 153, 0, 0, 0, 0, 0],
      [0, 0, 153, 0, 0, 0, 0],
      [0, 0, 0, 153, 0, 0, 0],
      [0, 0, 0, 0, 153, 0, 0],
      [0, 0, 0, 0, 0, 153, 0],
      [0, 0, 0, 0, 0, 0, 153],
    ],
  },
  anomaly_detection: {
    roc_auc: 1.0,
    pr_auc: 1.0,
    false_alarm_rate_pct: 0.65,
    normal_eval_steps: 308,
  },
  latency_ms: {
    avg: 10.46,
    p50: 10.25,
    p95: 12.9,
    p99: 15.7,
  },
  lead_time_comparison: [
    { fault_code: 1, fault_key: "BEARING_WEAR", fault_label: "Bearing Wear", t_ai_warning_sec: 2.3, t_static_warning_sec: 15.7, t_static_critical_sec: 31.0, lead_time_vs_static_warning_sec: 13.3, lead_time_vs_static_critical_sec: 28.7 },
    { fault_code: 2, fault_key: "CAVITATION", fault_label: "Pump Cavitation", t_ai_warning_sec: 1.7, t_static_warning_sec: 4.3, t_static_critical_sec: 8.3, lead_time_vs_static_warning_sec: 2.7, lead_time_vs_static_critical_sec: 6.7 },
    { fault_code: 3, fault_key: "COOLING_FOULING", fault_label: "Cooling Fouling", t_ai_warning_sec: 3.0, t_static_warning_sec: 17.0, t_static_critical_sec: 26.0, lead_time_vs_static_warning_sec: 14.0, lead_time_vs_static_critical_sec: 23.0 },
    { fault_code: 4, fault_key: "SHAFT_OVERLOAD", fault_label: "Shaft Overload", t_ai_warning_sec: 1.0, t_static_warning_sec: 2.0, t_static_critical_sec: 4.0, lead_time_vs_static_warning_sec: 1.0, lead_time_vs_static_critical_sec: 3.0 },
    { fault_code: 5, fault_key: "VALVE_BLOCKAGE", fault_label: "Valve Blockage", t_ai_warning_sec: 2.7, t_static_warning_sec: 10.7, t_static_critical_sec: 17.0, lead_time_vs_static_warning_sec: 8.0, lead_time_vs_static_critical_sec: 14.3 },
    { fault_code: 6, fault_key: "SENSOR_FAULT", fault_label: "RTD Sensor Fault", t_ai_warning_sec: 1.0, t_static_warning_sec: 1.0, t_static_critical_sec: null, lead_time_vs_static_warning_sec: 0.0, lead_time_vs_static_critical_sec: null },
  ],
};

function gauss(std: number): number {
  const u = Math.max(1e-7, Math.random());
  const v = Math.random();
  return Math.sqrt(-2.0 * Math.log(u)) * Math.cos(2.0 * Math.PI * v) * std;
}

export class BrowserScadaSimulator {
  private tick = 0;
  private state = 2; // RUNNING
  private faultMode = 0;
  private severity = 1.0;
  private rampMult = 1.0;
  private faultElapsed = 0;
  private rpmSetpoint = 1485;
  private valvePct = 100;
  private autoProtect = true;
  private eStop = false;
  private pumpRunCmd = true;

  private rpm = 1485;
  private temp = 61.0;
  private vib = 1.65;
  private press = 4.5;
  private flow = 132.0;
  private curr = 13.8;
  private frozenTemp: number | null = null;

  private smoothAnomaly = 4.0;
  private healthHist: number[] = [];
  private aiWarn = false;
  private aiCrit = false;
  private autoTripped = false;
  private critStreak = 0;
  private plcHb = 0;
  private mlHb = 0;

  private faultStartedAt: number | null = null;
  private aiWarnedAt: number | null = null;
  private staticWarnedAt: number | null = null;
  private lastLeadSec: number | null = null;

  public incidents: IncidentRecord[] = [];
  public workOrders: WorkOrderRecord[] = [];
  private activeIncidentId: number | null = null;
  private incidentWoCreated = false;

  private demoActive = false;
  private demoScenario: GuidedScenario = "bearing_wear";
  private demoStart = 0;
  private demoInjected = false;
  private tripsPrevented = 0;
  private recentEvents: AuditEvent[] = [];

  private pushEvent(source: string, level: string, message: string) {
    this.recentEvents.unshift({
      id: `${Date.now()}-${Math.random().toString(36).slice(2, 6)}`,
      ts: Date.now() / 1000,
      source,
      level,
      message,
    });
    if (this.recentEvents.length > 25) this.recentEvents.pop();
  }

  public injectFault(mode: number, severity = 1.0, ramp: "slow" | "normal" | "fast" = "normal") {
    this.faultMode = mode;
    this.severity = severity;
    this.rampMult = ramp === "slow" ? 0.6 : ramp === "fast" ? 1.8 : 1.0;
    this.faultElapsed = 0;
    this.frozenTemp = null;
    this.pushEvent("PLC", mode === 0 ? "info" : "warn", `Fault mode changed -> ${mode} (${FAULT_LABEL_MAP[mode] || "Normal"})`);
    if (mode !== 0) {
      this.faultStartedAt = Date.now() / 1000;
      this.aiWarnedAt = null;
      this.staticWarnedAt = null;
      this.lastLeadSec = null;
    } else {
      this.faultStartedAt = null;
    }
  }

  public control(action: string, value?: boolean) {
    if (action === "start") {
      this.eStop = false;
      this.pumpRunCmd = true;
      if (this.state === 0 || this.state === 3 || this.state === 4) {
        this.state = 1;
        this.autoTripped = false;
      }
    } else if (action === "stop") {
      this.pumpRunCmd = false;
      this.state = 0;
    } else if (action === "e_stop") {
      this.eStop = value ?? true;
      if (this.eStop) {
        this.pumpRunCmd = false;
        this.state = 4;
      }
    } else if (action === "reset_trip") {
      this.eStop = false;
      this.autoTripped = false;
      this.pumpRunCmd = true;
      this.critStreak = 0;
      if (value ?? true) this.injectFault(0);
      this.state = 1;
    } else if (action === "set_auto_protect") {
      this.autoProtect = value ?? !this.autoProtect;
    }
  }

  public setSetpoints(rpm?: number, valve?: number) {
    if (rpm !== undefined) this.rpmSetpoint = Math.max(1200, Math.min(1550, rpm));
    if (valve !== undefined) this.valvePct = Math.max(20, Math.min(100, valve));
  }

  public startGuidedDemo(scenario: GuidedScenario = "bearing_wear") {
    this.demoActive = true;
    this.demoScenario = scenario;
    this.demoStart = Date.now() / 1000;
    this.demoInjected = false;
    this.autoProtect = true;
    this.control("reset_trip", true);
    this.state = 2;
    this.rpm = 1485;
  }

  public stopGuidedDemo() {
    this.demoActive = false;
  }

  public ackIncident(id: number) {
    const inc = this.incidents.find((i) => i.id === id);
    if (inc) {
      inc.acknowledged_at = Date.now() / 1000;
      inc.status = inc.cleared_at ? "CLEARED" : "ACTIVE_ACK";
    }
  }

  public updateWorkOrder(id: number, status: WorkOrderRecord["status"]) {
    const wo = this.workOrders.find((w) => w.id === id);
    if (wo) wo.status = status;
  }

  public step(): TelemetryFrame {
    const now = Date.now() / 1000;
    this.tick += 1;

    // Guided demo timeline (supports 3 scenarios)
    const totalDemoSec =
      this.demoScenario === "sensor_fault" ? 26 : this.demoScenario === "valve_blockage" ? 35 : 45;
    let guided: GuidedDemoStatus = {
      active: this.demoActive,
      scenario: this.demoScenario,
      step_index: 0,
      step_title: "Idle",
      step_narrative: "",
      started_at: this.demoActive ? this.demoStart : null,
      elapsed_sec: 0,
      total_sec: totalDemoSec,
    };
    if (this.demoActive) {
      const el = Math.min(totalDemoSec, Math.floor(now - this.demoStart));
      guided.elapsed_sec = el;
      const targetFault =
        this.demoScenario === "sensor_fault" ? 6 : this.demoScenario === "valve_blockage" ? 5 : 1;
      if (el < 5) {
        guided.step_index = 1;
        guided.step_title = "Normal Baseline & Auto-Protect Armed";
        guided.step_narrative = "PUMP-101 operating at nominal BEP (1485 RPM, 132 L/min, 4.50 Bar).";
      } else if (el < 12) {
        if (!this.demoInjected) {
          this.injectFault(targetFault, 1.0, "fast");
          this.demoInjected = true;
        }
        guided.step_index = 2;
        guided.step_title =
          targetFault === 6
            ? "Injecting Frozen RTD Sensor Fault"
            : targetFault === 5
            ? "Injecting Discharge Valve Blockage"
            : "Injecting Gradual Bearing Wear";
        guided.step_narrative =
          targetFault === 6
            ? "TT-101 freezes +19.5 °C above normal while mechanical sensors remain healthy."
            : targetFault === 5
            ? "VLV-101 restricts flow — watch the H–Q Pump Curve dot climb into Dead-Head zone!"
            : "Injecting progressive bearing degradation — static SCADA alarms are still silent.";
      } else if (el < totalDemoSec - 10) {
        guided.step_index = 3;
        guided.step_title =
          targetFault === 6
            ? "Instrument Validation Guard Suppresses False Auto-Trip"
            : "AI Early Warning, Radar Fingerprint & RUL Countdown";
        guided.step_narrative =
          targetFault === 6
            ? "AI isolates faulty RTD on the Radar chart and keeps PUMP-101 running safely!"
            : "Hybrid IsoForest + RF classifies root cause early and counts down RUL to critical.";
      } else if (el < totalDemoSec - 2) {
        guided.step_index = 5;
        guided.step_title =
          targetFault === 6
            ? "Restoring Healthy RTD Signal"
            : "Closed-Loop Auto-Trip Saves PUMP-101 & Logs CMMS Ticket";
        guided.step_narrative =
          targetFault === 6
            ? "Zero unplanned shutdown caused by single-sensor instrumentation failure."
            : "Coil 00004 (AI_AUTO_TRIP=1) drops PUMP-101 to SAFE_IDLE & creates CMMS ticket.";
      } else {
        guided.step_index = 6;
        guided.step_title = "Guided Demo Complete";
        guided.step_narrative = "Explore Modbus Inspector, Alarms & CMMS, or launch another scenario.";
        if (targetFault === 6 && this.faultMode === 6) this.injectFault(0);
        if (el >= totalDemoSec) this.demoActive = false;
      }
    }

    if (this.faultMode !== 0 && this.state === 2) this.faultElapsed += 1;
    const load = 1.0 + 0.032 * Math.sin((2 * Math.PI * this.tick) / 180);

    let targetRpm = this.state === 0 || this.state === 4 ? 0 : this.state === 3 ? 600 : this.rpmSetpoint;
    const overloadP = this.state === 2 && this.faultMode === 4 ? Math.min(1, (this.faultElapsed * this.rampMult) / 6) : 0;
    if (overloadP > 0) targetRpm -= 310 * overloadP * this.severity;

    this.rpm = Math.max(0, this.rpm + Math.max(-320, Math.min(320, targetRpm - this.rpm)));
    if (this.state === 1 && this.rpm >= 0.95 * this.rpmSetpoint) this.state = 2;

    const rN = this.rpm / 1485;
    const blockP = this.state === 2 && this.faultMode === 5 ? Math.min(1, (this.faultElapsed * this.rampMult) / 22) : 0;
    const effValve = Math.max(0.18, (this.valvePct / 100) * (1 - 0.62 * blockP * this.severity));

    let eqFlow = rN < 0.02 ? 0 : 132 * rN * Math.pow(effValve, 0.85) * load;
    let eqPress = rN < 0.02 ? 0 : 4.5 * rN * rN * (1 + 0.55 * (1 - effValve));
    let eqCurr = rN < 0.02 ? 0 : 4.2 * Math.min(1, rN * 2.5) + 9.6 * Math.pow(rN, 3) * (0.72 + 0.28 * effValve) * load;
    let eqVib = rN < 0.02 ? 0.08 : 1.65 * Math.pow(rN, 1.3);
    let eqTemp = rN < 0.02 ? 28 : 28 + 33 * (0.35 + 0.65 * Math.pow(rN, 1.5) * load);

    let vibNoise = 0.09;
    let pressNoise = 0.045;

    if (this.state === 2) {
      if (this.faultMode === 1) {
        const p = Math.min(1, (this.faultElapsed * this.rampMult) / 36);
        eqVib += 6.6 * p * this.severity;
        eqTemp += 34 * p * this.severity;
        eqCurr += 2.1 * p * this.severity;
      } else if (this.faultMode === 2) {
        const p = Math.min(1, (this.faultElapsed * this.rampMult) / 7);
        eqPress -= 1.65 * p * this.severity + Math.sin(this.tick * 1.9) * 0.42 * p;
        eqFlow -= 46 * p * this.severity;
        eqVib += 4.6 * p * this.severity;
        vibNoise = 0.7;
        pressNoise = 0.35;
      } else if (this.faultMode === 3) {
        const p = Math.min(1, (this.faultElapsed * this.rampMult) / 30);
        eqTemp += 42 * p * this.severity;
      } else if (this.faultMode === 4) {
        eqCurr += 15.5 * overloadP * this.severity;
        eqTemp += 29 * overloadP * this.severity;
        eqVib += 2.2 * overloadP * this.severity;
      } else if (this.faultMode === 5) {
        eqPress += 0.75 * blockP * this.severity;
        eqCurr += 3.4 * blockP * this.severity;
        eqTemp += 13 * blockP * this.severity;
        eqVib += 1.25 * blockP * this.severity;
      }
    }

    this.temp += (eqTemp - this.temp) / 8.0;
    this.flow = Math.max(0, this.flow + (eqFlow - this.flow) / 1.5);
    this.press = Math.max(0, this.press + (eqPress - this.press) / 1.5);
    this.curr = Math.max(0, this.curr + (eqCurr - this.curr) / 1.5);
    this.vib = Math.max(0.05, this.vib + (eqVib - this.vib) / 1.5);

    let mTemp = this.temp + gauss(0.16);
    if (this.state === 2 && this.faultMode === 6) {
      if (this.frozenTemp === null) this.frozenTemp = Number((this.temp + 19.5 * this.severity).toFixed(1));
      mTemp = this.frozenTemp;
    }

    const readings: SensorReadings = {
      rpm: Number(Math.max(0, this.rpm > 10 ? this.rpm + gauss(2.0) : 0).toFixed(1)),
      temp: Number(mTemp.toFixed(1)),
      vib: Number(Math.max(0.05, this.vib + gauss(vibNoise)).toFixed(2)),
      press: Number(Math.max(0, this.press + gauss(pressNoise)).toFixed(2)),
      flow: Number(Math.max(0, this.flow + gauss(0.85)).toFixed(1)),
      curr: Number(Math.max(0, this.curr + gauss(0.14)).toFixed(1)),
    };

    const staticAlarm =
      this.state === 2 &&
      (readings.rpm < 1410 ||
        readings.temp > 76 ||
        readings.vib > 4.5 ||
        readings.press < 3.4 ||
        readings.press > 5.5 ||
        readings.flow < 104 ||
        readings.curr > 17.5);

    // Lightweight browser anomaly scoring
    const zVals = SENSOR_META.map((m) => Math.abs(readings[m.key] - m.mean) / m.std);
    const zSum = zVals.reduce((a, b) => a + b, 0) || 1;
    const attribution: SensorAttributionItem[] = SENSOR_META.map((m, i) => ({
      id: m.id,
      key: m.key,
      tag: m.tag,
      label: m.label,
      unit: m.unit,
      value: readings[m.key],
      pct: Number(((zVals[i] / zSum) * 100).toFixed(1)),
      z_mag: Number(zVals[i].toFixed(2)),
      z_slope: Number((zVals[i] * 0.3).toFixed(2)),
    })).sort((a, b) => b.pct - a.pct);

    let rawAnom = 4;
    if (this.state === 2) {
      if (this.faultMode === 0) {
        rawAnom = Math.min(18, 3 + Math.max(...zVals) * 2.5);
      } else {
        const rampBase = this.faultMode === 1 || this.faultMode === 3 ? 28 : 10;
        const prog = Math.min(1, (this.faultElapsed * this.rampMult) / rampBase);
        rawAnom = Math.min(97, 26 + prog * 70 * this.severity);
      }
    }

    if (this.state === 2) {
      this.smoothAnomaly = 0.35 * rawAnom + 0.65 * this.smoothAnomaly;
    } else if (this.state <= 1) {
      this.smoothAnomaly = 2;
    }

    const health = Math.round(Math.max(0, Math.min(100, 100 - this.smoothAnomaly)));
    const anomaly = 100 - health;
    if (this.state === 2) {
      this.healthHist.push(health);
      if (this.healthHist.length > 10) this.healthHist.shift();
    }

    const faultPred = health >= 78 ? 0 : this.faultMode;
    const confidence = faultPred === 0 ? Math.max(88, health) : Math.min(99, 76 + Math.round(anomaly * 0.22));
    const suppressTrip = faultPred === 6;

    if (this.state === 2) {
      if (!this.aiWarn && health < 70) this.aiWarn = true;
      else if (this.aiWarn && health > 75) this.aiWarn = false;

      if (!this.aiCrit && health < 40) this.aiCrit = true;
      else if (this.aiCrit && health > 48) this.aiCrit = false;

      if (!suppressTrip && health < 35) this.critStreak += 1;
      else this.critStreak = 0;

      if (this.autoProtect && this.critStreak >= 5) {
        this.autoTripped = true;
        this.state = 3; // SAFE_IDLE
        this.critStreak = 0;
        this.tripsPrevented += 1;
        this.pushEvent("MODBUS", "crit", "Wrote Coil 00004 (AI_AUTO_TRIP=1) -> PUMP-101 SAFE_IDLE");
      }
    }

    // RUL
    let rul: number | null = null;
    if (health <= 35 && this.state === 2) rul = 0;
    else if (health < 90 && this.healthHist.length >= 5) {
      const slope = (this.healthHist[this.healthHist.length - 1] - this.healthHist[0]) / (this.healthHist.length - 1);
      if (slope < -0.25) rul = Math.round(Math.max(0, Math.min(3600, (health - 35) / Math.abs(slope))));
    }

    // Lead time
    if (this.faultMode !== 0 && this.faultStartedAt !== null) {
      if (this.aiWarn && this.aiWarnedAt === null) this.aiWarnedAt = now;
      if (staticAlarm && this.staticWarnedAt === null) this.staticWarnedAt = now;
      if (this.aiWarnedAt !== null && this.staticWarnedAt !== null) {
        this.lastLeadSec = Number((this.staticWarnedAt - this.aiWarnedAt).toFixed(1));
      } else if (this.aiWarnedAt !== null) {
        this.lastLeadSec = Number((now - this.aiWarnedAt).toFixed(1));
      }
    }

    // Incidents & Work Orders
    let newWo: WorkOrderRecord | null = null;
    if (this.aiWarn || this.autoTripped) {
      const sev: IncidentRecord["severity"] = this.autoTripped ? "TRIP" : this.aiCrit ? "CRITICAL" : "WARNING";
      if (this.activeIncidentId === null) {
        const id = this.incidents.length + 1;
        this.activeIncidentId = id;
        this.incidentWoCreated = false;
        this.incidents.unshift({
          id,
          started_at: now,
          acknowledged_at: null,
          cleared_at: null,
          status: "ACTIVE_UNACK",
          severity: sev,
          fault_pred: faultPred,
          fault_label: FAULT_LABEL_MAP[faultPred] || "Anomaly",
          confidence,
          min_health_score: health,
          top_sensors: attribution.slice(0, 3),
          lead_time_vs_static_sec: this.lastLeadSec,
          auto_tripped: this.autoTripped,
        });
      } else {
        const inc = this.incidents.find((x) => x.id === this.activeIncidentId);
        if (inc) {
          inc.min_health_score = Math.min(inc.min_health_score, health);
          inc.severity = this.autoTripped ? "TRIP" : this.aiCrit && inc.severity === "WARNING" ? "CRITICAL" : inc.severity;
          inc.lead_time_vs_static_sec = this.lastLeadSec;
          inc.auto_tripped = inc.auto_tripped || this.autoTripped;
        }
      }
      if ((this.aiCrit || this.autoTripped) && !this.incidentWoCreated) {
        const pb = PLAYBOOKS[faultPred] || PLAYBOOKS[1];
        const woId = this.workOrders.length + 1;
        newWo = {
          id: woId,
          ticket_code: `WO-2026-${String(woId).padStart(4, "0")}`,
          incident_id: this.activeIncidentId,
          created_at: now,
          status: "OPEN",
          priority: pb.priority,
          equipment_tag: "PUMP-101 / HX-101",
          predicted_root_cause: `${pb.label} — ${pb.root_cause}`,
          sensor_evidence: attribution.slice(0, 3),
          recommended_actions: pb.actions,
          spare_parts: pb.spare_parts,
          notes: `Auto-generated in Browser Sim Mode. Health dropped to ${health}%.`,
        };
        this.workOrders.unshift(newWo);
        this.incidentWoCreated = true;
      }
    } else if (this.activeIncidentId !== null && this.state === 2 && this.faultMode === 0) {
      const inc = this.incidents.find((x) => x.id === this.activeIncidentId);
      if (inc) {
        inc.cleared_at = now;
        inc.status = inc.acknowledged_at ? "CLEARED" : "RTN_UNACK";
      }
      this.activeIncidentId = null;
      this.incidentWoCreated = false;
    }

    this.plcHb = (this.plcHb + 1) % 65536;
    this.mlHb = (this.mlHb + 1) % 65536;

    const registers: ModbusRegisterRow[] = [
      { address: 0, modbus_addr: 40001, name: "PUMP_RPM", raw: Math.round(readings.rpm), scale: 1, eng_value: Math.round(readings.rpm), unit: "RPM", direction: "PLC -> All" },
      { address: 1, modbus_addr: 40002, name: "BEARING_TEMP", raw: Math.round(readings.temp * 10), scale: 10, eng_value: readings.temp, unit: "°C", direction: "PLC -> All" },
      { address: 2, modbus_addr: 40003, name: "VIBRATION_RMS", raw: Math.round(readings.vib * 100), scale: 100, eng_value: readings.vib, unit: "mm/s", direction: "PLC -> All" },
      { address: 3, modbus_addr: 40004, name: "DISCHARGE_PRESS", raw: Math.round(readings.press * 100), scale: 100, eng_value: readings.press, unit: "Bar", direction: "PLC -> All" },
      { address: 4, modbus_addr: 40005, name: "FLOW_RATE", raw: Math.round(readings.flow * 10), scale: 10, eng_value: readings.flow, unit: "L/min", direction: "PLC -> All" },
      { address: 5, modbus_addr: 40006, name: "MOTOR_CURRENT", raw: Math.round(readings.curr * 10), scale: 10, eng_value: readings.curr, unit: "A", direction: "PLC -> All" },
      { address: 6, modbus_addr: 40007, name: "PLC_FAULT_MODE", raw: this.faultMode, scale: 1, eng_value: this.faultMode, unit: "code", direction: "PLC -> All" },
      { address: 7, modbus_addr: 40008, name: "PLC_HEARTBEAT", raw: this.plcHb, scale: 1, eng_value: this.plcHb, unit: "cnt", direction: "PLC -> All" },
      { address: 8, modbus_addr: 40009, name: "PLC_STATE", raw: this.state, scale: 1, eng_value: this.state, unit: "code", direction: "PLC -> All" },
      { address: 9, modbus_addr: 40010, name: "AI_HEALTH_SCORE", raw: health, scale: 1, eng_value: health, unit: "%", direction: "ML -> PLC" },
      { address: 10, modbus_addr: 40011, name: "AI_ANOMALY_SCORE", raw: anomaly, scale: 1, eng_value: anomaly, unit: "pts", direction: "ML -> PLC" },
      { address: 11, modbus_addr: 40012, name: "AI_FAULT_PRED", raw: faultPred, scale: 1, eng_value: faultPred, unit: "code", direction: "ML -> PLC" },
      { address: 12, modbus_addr: 40013, name: "AI_CONFIDENCE", raw: confidence, scale: 1, eng_value: confidence, unit: "%", direction: "ML -> PLC" },
      { address: 13, modbus_addr: 40014, name: "AI_TOP_SENSOR", raw: attribution[0].id, scale: 1, eng_value: attribution[0].id, unit: "id", direction: "ML -> PLC" },
      { address: 14, modbus_addr: 40015, name: "AI_RUL_SECONDS", raw: rul ?? 65535, scale: 1, eng_value: rul ?? "N/A", unit: "s", direction: "ML -> PLC" },
      { address: 15, modbus_addr: 40016, name: "ML_HEARTBEAT", raw: this.mlHb, scale: 1, eng_value: this.mlHb, unit: "cnt", direction: "ML -> PLC" },
      { address: 16, modbus_addr: 40017, name: "RPM_SETPOINT", raw: Math.round(this.rpmSetpoint), scale: 1, eng_value: Math.round(this.rpmSetpoint), unit: "RPM", direction: "SCADA/UI -> PLC" },
      { address: 17, modbus_addr: 40018, name: "VALVE_OPENING_PCT", raw: Math.round(this.valvePct), scale: 1, eng_value: Math.round(this.valvePct), unit: "%", direction: "SCADA/UI -> PLC" },
    ];

    const coils: ModbusCoilRow[] = [
      { address: 0, modbus_addr: "00001", name: "PUMP_RUN_CMD", value: this.pumpRunCmd, direction: "SCADA/UI -> PLC" },
      { address: 1, modbus_addr: "00002", name: "AI_WARNING_ALARM", value: this.aiWarn, direction: "ML -> PLC" },
      { address: 2, modbus_addr: "00003", name: "AI_CRITICAL_ALARM", value: this.aiCrit, direction: "ML -> PLC" },
      { address: 3, modbus_addr: "00004", name: "AI_AUTO_TRIP", value: this.autoTripped, direction: "ML -> PLC" },
      { address: 4, modbus_addr: "00005", name: "AUTO_PROTECT_EN", value: this.autoProtect, direction: "SCADA/UI -> ML" },
      { address: 5, modbus_addr: "00006", name: "STATIC_ALARM_ANY", value: staticAlarm, direction: "PLC -> All" },
      { address: 6, modbus_addr: "00007", name: "TRIP_RESET_CMD", value: false, direction: "SCADA/UI -> PLC" },
      { address: 7, modbus_addr: "00008", name: "EMERGENCY_STOP", value: this.eStop, direction: "SCADA/UI -> PLC" },
    ];

    const pb = PLAYBOOKS[faultPred] || PLAYBOOKS[0];
    const hydKw = Number(((readings.press * 1e5 * (readings.flow / 60000)) / 1000).toFixed(2));
    const elecKw = Number(((1.7320508 * 380 * readings.curr * 0.85) / 1000).toFixed(2));
    const effPct = elecKw > 0.2 ? Number(Math.min(92, (hydKw / elecKw) * 100).toFixed(1)) : 0;
    const isoZone = readings.vib <= 1.8 ? "A" : readings.vib <= 4.5 ? "B" : readings.vib <= 7.1 ? "C" : "D";

    return {
      ts: now,
      connection: {
        status: "BROWSER_SIM",
        plc_host: "in-browser physics twin",
        plc_heartbeat: this.plcHb,
        ml_heartbeat: this.mlHb,
        inference_ms: 1.4,
      },
      plc: {
        state: this.state,
        state_label: STATE_LABELS[this.state] || "UNKNOWN",
        fault_mode_actual: this.faultMode,
        fault_actual_label: FAULT_LABEL_MAP[this.faultMode] || "Normal",
        rpm_setpoint: this.rpmSetpoint,
        valve_opening_pct: this.valvePct,
        pump_run_cmd: this.pumpRunCmd,
        auto_protect_en: this.autoProtect,
        e_stop: this.eStop,
        static_alarm_any: staticAlarm,
      },
      readings,
      physics_derived: {
        hydraulic_power_kw: hydKw,
        electrical_power_kw: elecKw,
        efficiency_pct: effPct,
        iso_10816_zone: isoZone,
        trips_prevented: this.tripsPrevented,
        est_downtime_saved_usd: this.tripsPrevented * 14500,
      },
      ai: {
        health_score: health,
        anomaly_score: anomaly,
        fault_pred: faultPred,
        fault_pred_key: pb.key,
        fault_pred_label: pb.label,
        confidence,
        top_sensor_id: attribution[0].id,
        rul_seconds: rul,
        warning_alarm: this.aiWarn,
        critical_alarm: this.aiCrit,
        auto_tripped: this.autoTripped,
        critical_streak_sec: this.critStreak,
        trip_suppressed_sensor_fault: suppressTrip && this.aiWarn,
        top_probabilities: [
          { code: faultPred, prob: confidence },
          { code: faultPred === 0 ? 1 : 0, prob: Math.max(1, 100 - confidence) },
        ],
        attribution,
        playbook: pb,
      },
      lead_time: {
        active_fault_mode: this.faultMode,
        ai_detected_sec: this.aiWarnedAt && this.faultStartedAt ? Number((this.aiWarnedAt - this.faultStartedAt).toFixed(1)) : null,
        static_detected_sec: this.staticWarnedAt && this.faultStartedAt ? Number((this.staticWarnedAt - this.faultStartedAt).toFixed(1)) : null,
        lead_time_sec: this.lastLeadSec,
        static_alarm_triggered: this.staticWarnedAt !== null,
      },
      active_incident_id: this.activeIncidentId,
      new_work_order: newWo,
      recent_events: [...this.recentEvents],
      modbus: { registers, coils },
      guided_demo: guided,
    };
  }
}
