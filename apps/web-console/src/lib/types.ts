export interface SensorReadings {
  rpm: number;
  temp: number;
  vib: number;
  press: number;
  flow: number;
  curr: number;
}

export interface SensorAttributionItem {
  id: number;
  key: keyof SensorReadings;
  tag: string;
  label: string;
  unit: string;
  value: number;
  pct: number;
  z_mag: number;
  z_slope: number;
}

export interface FaultPlaybook {
  key: string;
  label: string;
  priority: string;
  root_cause: string;
  risk: string;
  actions: string[];
  spare_parts: string[];
  suppress_auto_trip: boolean;
}

export interface ModbusRegisterRow {
  address: number;
  modbus_addr: number;
  name: string;
  raw: number;
  scale: number;
  eng_value: number | string;
  unit: string;
  direction: string;
}

export interface ModbusCoilRow {
  address: number;
  modbus_addr: string;
  name: string;
  value: boolean;
  direction: string;
}

export type GuidedScenario = "bearing_wear" | "sensor_fault" | "valve_blockage";

export interface GuidedDemoStatus {
  active: boolean;
  scenario?: GuidedScenario;
  step_index: number;
  step_title: string;
  step_narrative: string;
  started_at: number | null;
  elapsed_sec: number;
  total_sec: number;
}

export interface PhysicsDerived {
  hydraulic_power_kw: number;
  electrical_power_kw: number;
  efficiency_pct: number;
  iso_10816_zone: "A" | "B" | "C" | "D";
  trips_prevented: number;
  est_downtime_saved_usd: number;
}

export interface AuditEvent {
  id: string;
  ts: number;
  source: "PLC" | "ML" | "SCADA" | "MODBUS" | "CMMS" | string;
  level: "info" | "ok" | "warn" | "crit" | string;
  message: string;
}

export interface TelemetryFrame {
  ts: number;
  connection: {
    status: string;
    plc_host: string;
    plc_heartbeat: number;
    ml_heartbeat: number;
    inference_ms: number;
  };
  plc: {
    state: number;
    state_label: string;
    fault_mode_actual: number;
    fault_actual_label: string;
    rpm_setpoint: number;
    valve_opening_pct: number;
    pump_run_cmd: boolean;
    auto_protect_en: boolean;
    e_stop: boolean;
    static_alarm_any: boolean;
  };
  readings: SensorReadings;
  physics_derived?: PhysicsDerived;
  ai: {
    health_score: number;
    anomaly_score: number;
    fault_pred: number;
    fault_pred_key: string;
    fault_pred_label: string;
    confidence: number;
    top_sensor_id: number;
    rul_seconds: number | null;
    warning_alarm: boolean;
    critical_alarm: boolean;
    auto_tripped: boolean;
    critical_streak_sec: number;
    trip_suppressed_sensor_fault: boolean;
    top_probabilities: { code: number; prob: number }[];
    attribution: SensorAttributionItem[];
    playbook: FaultPlaybook;
  };
  lead_time: {
    active_fault_mode: number;
    ai_detected_sec: number | null;
    static_detected_sec: number | null;
    lead_time_sec: number | null;
    static_alarm_triggered: boolean;
  };
  active_incident_id: number | null;
  new_work_order: WorkOrderRecord | null;
  recent_events?: AuditEvent[];
  modbus: {
    registers: ModbusRegisterRow[];
    coils: ModbusCoilRow[];
  };
  guided_demo?: GuidedDemoStatus;
}

export interface IncidentRecord {
  id: number;
  started_at: number;
  acknowledged_at: number | null;
  cleared_at: number | null;
  status: "ACTIVE_UNACK" | "ACTIVE_ACK" | "RTN_UNACK" | "CLEARED";
  severity: "WARNING" | "CRITICAL" | "TRIP";
  fault_pred: number;
  fault_label: string;
  confidence: number;
  min_health_score: number;
  top_sensors: SensorAttributionItem[];
  lead_time_vs_static_sec: number | null;
  auto_tripped: boolean;
}

export interface WorkOrderRecord {
  id: number;
  ticket_code: string;
  incident_id: number | null;
  created_at: number;
  status: "OPEN" | "IN_PROGRESS" | "RESOLVED";
  priority: string;
  equipment_tag: string;
  predicted_root_cause: string;
  sensor_evidence: SensorAttributionItem[];
  recommended_actions: string[];
  spare_parts: string[];
  notes: string;
}

export interface BenchmarkMetrics {
  evaluated_at: number;
  schema_version: string;
  feature_count: number;
  train_duration_sec: number;
  train_samples: {
    normal_iso_forest: number;
    labeled_rf_classifier: number;
  };
  classification: {
    macro_f1_pct: number;
    classes: string[];
    per_class: {
      code: number;
      key: string;
      label: string;
      precision_pct: number;
      recall_pct: number;
      f1_pct: number;
      support: number;
    }[];
    confusion_matrix: number[][];
  };
  anomaly_detection: {
    roc_auc: number;
    pr_auc: number;
    false_alarm_rate_pct: number;
    normal_eval_steps: number;
  };
  latency_ms: {
    avg: number;
    p50: number;
    p95: number;
    p99: number;
  };
  lead_time_comparison: {
    fault_code: number;
    fault_key: string;
    fault_label: string;
    t_ai_warning_sec: number | null;
    t_static_warning_sec: number | null;
    t_static_critical_sec: number | null;
    lead_time_vs_static_warning_sec: number | null;
    lead_time_vs_static_critical_sec: number | null;
  }[];
}

export interface ChartPoint {
  time: string;
  ts: number;
  rpm: number;
  temp: number;
  vib: number;
  press: number;
  flow: number;
  curr: number;
  health: number;
  aiWarn: boolean;
  staticWarn: boolean;
}

export const FAULT_CATALOG = [
  { code: 0, key: "NORMAL", label: "Normal Operation", short: "Normal", category: "Healthy" },
  { code: 1, key: "BEARING_WEAR", label: "Bearing Wear (Gradual Drift)", short: "Bearing Wear", category: "Mechanical" },
  { code: 2, key: "CAVITATION", label: "Pump Cavitation", short: "Cavitation", category: "Hydraulic" },
  { code: 3, key: "COOLING_FOULING", label: "Cooling Fouling (Overheat)", short: "Cooling Fouling", category: "Thermal" },
  { code: 4, key: "SHAFT_OVERLOAD", label: "Shaft Overload (Jam)", short: "Shaft Overload", category: "Mechanical" },
  { code: 5, key: "VALVE_BLOCKAGE", label: "Valve Blockage (Dead-Head)", short: "Valve Blockage", category: "Hydraulic" },
  { code: 6, key: "SENSOR_FAULT", label: "RTD Sensor Fault (Frozen)", short: "RTD Sensor Fault", category: "Instrument" },
] as const;

export const FAULT_LABEL_MAP: Record<number, string> = {
  0: "Normal Operation",
  1: "Bearing Wear (Gradual Drift)",
  2: "Pump Cavitation",
  3: "Cooling Fouling (Overheat)",
  4: "Shaft Overload (Jam)",
  5: "Valve Blockage (Dead-Head)",
  6: "RTD Sensor Fault (Frozen)",
  99: "Unknown / Novel Anomaly",
};
