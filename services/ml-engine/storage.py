"""SQLite WAL Persistence Layer: Telemetry Ring Buffer, ISA-18.2 Incidents & CMMS Work Orders."""

from __future__ import annotations

import csv
import io
import json
import os
import sqlite3
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def get_db_path() -> Path:
    env_dir = os.getenv("DATA_DIR")
    if env_dir:
        base = Path(env_dir)
    else:
        base = Path(__file__).resolve().parent.parent.parent / "data"
    base.mkdir(parents=True, exist_ok=True)
    return base / "sentinel.db"


class SentinelStorage:
    """Thread-safe SQLite WAL store for telemetry, ISA-18.2 alarms, CMMS tickets & benchmarks."""

    MAX_TELEMETRY_ROWS = 86400  # 24h at 1 Hz

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = db_path or get_db_path()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()
        self._insert_counter = 0
        self._conn = sqlite3.connect(str(self.db_path), check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            cur = self._conn.cursor()
            cur.execute("PRAGMA journal_mode=WAL;")
            cur.execute("PRAGMA synchronous=NORMAL;")
            cur.execute("PRAGMA foreign_keys=ON;")

            cur.executescript(
                """
                CREATE TABLE IF NOT EXISTS telemetry_samples (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ts REAL NOT NULL,
                    plc_state INTEGER NOT NULL,
                    fault_mode_actual INTEGER NOT NULL,
                    rpm REAL NOT NULL,
                    temp REAL NOT NULL,
                    vib REAL NOT NULL,
                    press REAL NOT NULL,
                    flow REAL NOT NULL,
                    curr REAL NOT NULL,
                    health_score INTEGER NOT NULL,
                    anomaly_score INTEGER NOT NULL,
                    fault_pred INTEGER NOT NULL,
                    confidence INTEGER NOT NULL,
                    rul_sec INTEGER,
                    top_sensor INTEGER NOT NULL,
                    ai_warning INTEGER NOT NULL,
                    ai_critical INTEGER NOT NULL,
                    auto_tripped INTEGER NOT NULL,
                    static_alarm_any INTEGER NOT NULL,
                    inference_ms REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS idx_telemetry_ts ON telemetry_samples(ts);

                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    started_at REAL NOT NULL,
                    acknowledged_at REAL,
                    cleared_at REAL,
                    status TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    fault_pred INTEGER NOT NULL,
                    fault_label TEXT NOT NULL,
                    confidence INTEGER NOT NULL,
                    min_health_score INTEGER NOT NULL,
                    top_sensors_json TEXT NOT NULL,
                    lead_time_vs_static_sec REAL,
                    auto_tripped INTEGER NOT NULL DEFAULT 0
                );

                CREATE TABLE IF NOT EXISTS work_orders (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    ticket_code TEXT NOT NULL UNIQUE,
                    incident_id INTEGER,
                    created_at REAL NOT NULL,
                    status TEXT NOT NULL DEFAULT 'OPEN',
                    priority TEXT NOT NULL,
                    equipment_tag TEXT NOT NULL,
                    predicted_root_cause TEXT NOT NULL,
                    sensor_evidence_json TEXT NOT NULL,
                    recommended_actions_json TEXT NOT NULL,
                    spare_parts_json TEXT NOT NULL,
                    notes TEXT NOT NULL,
                    FOREIGN KEY (incident_id) REFERENCES incidents(id) ON DELETE SET NULL
                );

                CREATE TABLE IF NOT EXISTS benchmark_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_at REAL NOT NULL,
                    macro_f1 REAL NOT NULL,
                    roc_auc REAL NOT NULL,
                    false_alarm_rate REAL NOT NULL,
                    avg_inference_ms REAL NOT NULL,
                    p95_inference_ms REAL NOT NULL,
                    results_json TEXT NOT NULL
                );
                """
            )
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    def insert_telemetry(self, row: dict[str, Any]) -> None:
        with self._lock:
            self._conn.execute(
                """
                INSERT INTO telemetry_samples (
                    ts, plc_state, fault_mode_actual,
                    rpm, temp, vib, press, flow, curr,
                    health_score, anomaly_score, fault_pred, confidence,
                    rul_sec, top_sensor, ai_warning, ai_critical,
                    auto_tripped, static_alarm_any, inference_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    row["ts"],
                    row["plc_state"],
                    row["fault_mode_actual"],
                    row["rpm"],
                    row["temp"],
                    row["vib"],
                    row["press"],
                    row["flow"],
                    row["curr"],
                    row["health_score"],
                    row["anomaly_score"],
                    row["fault_pred"],
                    row["confidence"],
                    row.get("rul_sec"),
                    row["top_sensor"],
                    int(bool(row["ai_warning"])),
                    int(bool(row["ai_critical"])),
                    int(bool(row["auto_tripped"])),
                    int(bool(row["static_alarm_any"])),
                    row["inference_ms"],
                ),
            )
            self._insert_counter += 1
            if self._insert_counter % 300 == 0:
                self._conn.execute(
                    """
                    DELETE FROM telemetry_samples
                    WHERE id <= (
                        SELECT id FROM telemetry_samples
                        ORDER BY id DESC LIMIT 1 OFFSET ?
                    )
                    """,
                    (self.MAX_TELEMETRY_ROWS,),
                )
            self._conn.commit()

    def get_recent_telemetry(self, minutes: int = 15, limit: int = 900) -> list[dict[str, Any]]:
        since = time.time() - (minutes * 60)
        with self._lock:
            rows = self._conn.execute(
                """
                SELECT * FROM telemetry_samples
                WHERE ts >= ?
                ORDER BY ts DESC
                LIMIT ?
                """,
                (since, limit),
            ).fetchall()
        return [dict(r) for r in reversed(rows)]

    def create_incident(
        self,
        severity: str,
        fault_pred: int,
        fault_label: str,
        confidence: int,
        health_score: int,
        top_sensors: list[dict[str, Any]],
        lead_time_sec: float | None = None,
        auto_tripped: bool = False,
    ) -> int:
        now = time.time()
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO incidents (
                    started_at, status, severity, fault_pred, fault_label,
                    confidence, min_health_score, top_sensors_json,
                    lead_time_vs_static_sec, auto_tripped
                ) VALUES (?, 'ACTIVE_UNACK', ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    now,
                    severity,
                    fault_pred,
                    fault_label,
                    confidence,
                    health_score,
                    json.dumps(top_sensors),
                    lead_time_sec,
                    int(auto_tripped),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def update_incident(
        self,
        incident_id: int,
        *,
        severity: str | None = None,
        fault_pred: int | None = None,
        fault_label: str | None = None,
        confidence: int | None = None,
        health_score: int | None = None,
        top_sensors: list[dict[str, Any]] | None = None,
        lead_time_sec: float | None = None,
        auto_tripped: bool | None = None,
    ) -> None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if not row:
                return
            sev_rank = {"WARNING": 1, "CRITICAL": 2, "TRIP": 3}
            new_sev = row["severity"]
            if severity and sev_rank.get(severity, 0) > sev_rank.get(new_sev, 0):
                new_sev = severity
            new_min_h = (
                min(int(row["min_health_score"]), int(health_score))
                if health_score is not None
                else int(row["min_health_score"])
            )
            new_lead = (
                lead_time_sec
                if lead_time_sec is not None
                else row["lead_time_vs_static_sec"]
            )
            new_trip = int(bool(row["auto_tripped"]) or bool(auto_tripped))

            self._conn.execute(
                """
                UPDATE incidents
                SET severity = ?,
                    fault_pred = COALESCE(?, fault_pred),
                    fault_label = COALESCE(?, fault_label),
                    confidence = COALESCE(?, confidence),
                    min_health_score = ?,
                    top_sensors_json = COALESCE(?, top_sensors_json),
                    lead_time_vs_static_sec = ?,
                    auto_tripped = ?
                WHERE id = ?
                """,
                (
                    new_sev,
                    fault_pred,
                    fault_label,
                    confidence,
                    new_min_h,
                    json.dumps(top_sensors) if top_sensors is not None else None,
                    new_lead,
                    new_trip,
                    incident_id,
                ),
            )
            self._conn.commit()

    def clear_incident(self, incident_id: int) -> None:
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT status, acknowledged_at FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            if not row:
                return
            next_status = "CLEARED" if row["acknowledged_at"] is not None else "RTN_UNACK"
            self._conn.execute(
                "UPDATE incidents SET status = ?, cleared_at = ? WHERE id = ?",
                (next_status, now, incident_id),
            )
            self._conn.commit()

    def acknowledge_incident(self, incident_id: int) -> dict[str, Any] | None:
        now = time.time()
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
            if not row:
                return None
            next_status = "CLEARED" if row["cleared_at"] is not None else "ACTIVE_ACK"
            self._conn.execute(
                "UPDATE incidents SET status = ?, acknowledged_at = ? WHERE id = ?",
                (next_status, now, incident_id),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM incidents WHERE id = ?", (incident_id,)
            ).fetchone()
        return self._format_incident(dict(updated))

    def list_incidents(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM incidents ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._format_incident(dict(r)) for r in rows]

    @staticmethod
    def _format_incident(row: dict[str, Any]) -> dict[str, Any]:
        row["top_sensors"] = json.loads(row.pop("top_sensors_json", "[]"))
        row["auto_tripped"] = bool(row["auto_tripped"])
        return row

    def create_work_order(self, payload: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        year = datetime.fromtimestamp(now, tz=timezone.utc).year
        with self._lock:
            count = self._conn.execute("SELECT COUNT(*) FROM work_orders").fetchone()[0] + 1
            ticket_code = f"WO-{year}-{count:04d}"
            cur = self._conn.execute(
                """
                INSERT INTO work_orders (
                    ticket_code, incident_id, created_at, status, priority,
                    equipment_tag, predicted_root_cause, sensor_evidence_json,
                    recommended_actions_json, spare_parts_json, notes
                ) VALUES (?, ?, ?, 'OPEN', ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    ticket_code,
                    payload.get("incident_id"),
                    now,
                    payload["priority"],
                    payload["equipment_tag"],
                    payload["predicted_root_cause"],
                    json.dumps(payload.get("sensor_evidence", [])),
                    json.dumps(payload.get("recommended_actions", [])),
                    json.dumps(payload.get("spare_parts", [])),
                    payload.get("notes", ""),
                ),
            )
            self._conn.commit()
            row = self._conn.execute(
                "SELECT * FROM work_orders WHERE id = ?", (cur.lastrowid,)
            ).fetchone()
        return self._format_work_order(dict(row))

    def list_work_orders(self, limit: int = 50) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                "SELECT * FROM work_orders ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [self._format_work_order(dict(r)) for r in rows]

    def update_work_order(
        self, wo_id: int, status: str | None = None, notes: str | None = None
    ) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM work_orders WHERE id = ?", (wo_id,)
            ).fetchone()
            if not row:
                return None
            self._conn.execute(
                """
                UPDATE work_orders
                SET status = COALESCE(?, status),
                    notes = COALESCE(?, notes)
                WHERE id = ?
                """,
                (status, notes, wo_id),
            )
            self._conn.commit()
            updated = self._conn.execute(
                "SELECT * FROM work_orders WHERE id = ?", (wo_id,)
            ).fetchone()
        return self._format_work_order(dict(updated))

    @staticmethod
    def _format_work_order(row: dict[str, Any]) -> dict[str, Any]:
        row["sensor_evidence"] = json.loads(row.pop("sensor_evidence_json", "[]"))
        row["recommended_actions"] = json.loads(row.pop("recommended_actions_json", "[]"))
        row["spare_parts"] = json.loads(row.pop("spare_parts_json", "[]"))
        return row

    def save_benchmark_run(self, report: dict[str, Any]) -> int:
        with self._lock:
            cur = self._conn.execute(
                """
                INSERT INTO benchmark_runs (
                    run_at, macro_f1, roc_auc, false_alarm_rate,
                    avg_inference_ms, p95_inference_ms, results_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    report["evaluated_at"],
                    report["classification"]["macro_f1_pct"],
                    report["anomaly_detection"]["roc_auc"],
                    report["anomaly_detection"]["false_alarm_rate_pct"],
                    report["latency_ms"]["avg"],
                    report["latency_ms"]["p95"],
                    json.dumps(report),
                ),
            )
            self._conn.commit()
            return int(cur.lastrowid)

    def export_telemetry_csv(self, minutes: int = 60) -> str:
        rows = self.get_recent_telemetry(minutes=minutes, limit=10000)
        buf = io.StringIO()
        fieldnames = [
            "ts_iso",
            "plc_state",
            "fault_mode_actual",
            "rpm",
            "temp",
            "vib",
            "press",
            "flow",
            "curr",
            "health_score",
            "anomaly_score",
            "fault_pred",
            "confidence",
            "rul_sec",
            "top_sensor",
            "ai_warning",
            "ai_critical",
            "auto_tripped",
            "static_alarm_any",
            "inference_ms",
        ]
        writer = csv.DictWriter(buf, fieldnames=fieldnames)
        writer.writeheader()
        for r in rows:
            ts_iso = datetime.fromtimestamp(r["ts"], tz=timezone.utc).isoformat()
            out = {k: r.get(k) for k in fieldnames if k != "ts_iso"}
            out["ts_iso"] = ts_iso
            writer.writerow(out)
        return buf.getvalue()
