"""Automated Hold-Out Benchmark Suite: ML Predictive Maintenance vs Static SCADA Alarms."""

from __future__ import annotations

import json
import logging
import time
from pathlib import Path
from typing import Any

import numpy as np
from sklearn.metrics import (
    average_precision_score,
    confusion_matrix,
    f1_score,
    precision_recall_fscore_support,
    roc_auc_score,
)

from features import RollingFeatureExtractor
from train_pipeline import (
    ALL_FAULT_CLASSES,
    FAULT_BEARING_WEAR,
    FAULT_CAVITATION,
    FAULT_COOLING_FOULING,
    FAULT_NORMAL,
    FAULT_SENSOR_FAULT,
    FAULT_SHAFT_OVERLOAD,
    FAULT_VALVE_BLOCKAGE,
    PumpPhysicsSimulator,
    get_model_dir,
    score_and_classify,
)
from register_map import FAULT_MODES, STATE_RUNNING, STATE_STOPPED

logger = logging.getLogger("ml-engine.benchmark")

EWMA_ALPHA = 0.35
WARN_ENTER_HEALTH = 70.0
WARN_EXIT_HEALTH = 75.0


def _evaluate_normal_and_transient_far(bundle: dict[str, Any]) -> dict[str, Any]:
    """Run a 300s hold-out normal episode including load shifts & startup blanking."""
    sim = PumpPhysicsSimulator(seed=9001, state=STATE_STOPPED)
    # Warm standby loop temperature (hot standby pump)
    sim.temp = 58.0
    ext = RollingFeatureExtractor(window_size=10, slope_horizon=5)

    smooth_anomaly = 5.0
    warn_active = False
    false_warnings = 0
    total_eval_steps = 0
    running_ticks = 0
    latencies_ms: list[float] = []
    normal_scores: list[float] = []

    sim.command_start()
    for step in range(320):
        # Introduce realistic plant load setpoint shifts mid-episode
        if step == 110:
            sim.set_setpoints(rpm_setpoint=1470.0, valve_opening_pct=98.0)
        elif step == 210:
            sim.set_setpoints(rpm_setpoint=1495.0, valve_opening_pct=100.0)

        snap = sim.step(1.0)
        feat, _, _ = ext.push(snap["readings"])

        if snap["state"] != STATE_RUNNING:
            running_ticks = 0
            continue
        running_ticks += 1
        if running_ticks <= 8:  # Startup stabilization blanking gate
            continue

        t0 = time.perf_counter()
        res = score_and_classify(bundle, feat)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        smooth_anomaly = EWMA_ALPHA * res["raw_anomaly_score"] + (1.0 - EWMA_ALPHA) * smooth_anomaly
        health = 100.0 - smooth_anomaly
        normal_scores.append(smooth_anomaly)

        if not warn_active and health < WARN_ENTER_HEALTH:
            warn_active = True
        elif warn_active and health > WARN_EXIT_HEALTH:
            warn_active = False

        total_eval_steps += 1
        if warn_active:
            false_warnings += 1

    far_pct = (false_warnings / max(total_eval_steps, 1)) * 100.0
    return {
        "total_steps": total_eval_steps,
        "false_warning_steps": false_warnings,
        "false_alarm_rate_pct": round(far_pct, 2),
        "latencies_ms": latencies_ms,
        "normal_scores": normal_scores,
    }


def _replay_fault_scenario(
    bundle: dict[str, Any],
    fault_code: int,
    seed: int,
    duration_sec: int = 55,
) -> dict[str, Any]:
    """Replay a single hold-out fault episode and time AI vs Static SCADA alarms."""
    sim = PumpPhysicsSimulator(seed=seed)
    ext = RollingFeatureExtractor(window_size=10, slope_horizon=5)

    smooth_anomaly = 5.0
    warn_active = False

    # Warm-up 20s normal
    for _ in range(20):
        snap = sim.step(1.0)
        feat, _, _ = ext.push(snap["readings"])
        res = score_and_classify(bundle, feat)
        smooth_anomaly = EWMA_ALPHA * res["raw_anomaly_score"] + (1.0 - EWMA_ALPHA) * smooth_anomaly

    # Inject fault at t = 0
    sim.set_fault(fault_code, severity=1.0, ramp_speed="normal")

    t_ai_warn: int | None = None
    t_static_warn: int | None = None
    t_static_crit: int | None = None

    y_true: list[int] = []
    y_pred: list[int] = []
    anomaly_scores: list[float] = []
    latencies_ms: list[float] = []

    for t in range(1, duration_sec + 1):
        snap = sim.step(1.0)
        feat, _, _ = ext.push(snap["readings"])

        t0 = time.perf_counter()
        res_raw = score_and_classify(bundle, feat)
        smooth_anomaly = EWMA_ALPHA * res_raw["raw_anomaly_score"] + (1.0 - EWMA_ALPHA) * smooth_anomaly
        health = 100.0 - smooth_anomaly
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

        # Derive final classification from already-computed top probabilities + smoothed health
        ranked = res_raw["top_probabilities"]
        if health >= 78.0 and (ranked[0]["code"] == FAULT_NORMAL or ranked[0]["prob"] < 85.0):
            pred_final = FAULT_NORMAL
        else:
            non_norm = [item for item in ranked if item["code"] != FAULT_NORMAL]
            if non_norm and non_norm[0]["prob"] >= 55.0:
                pred_final = non_norm[0]["code"]
            else:
                pred_final = FAULT_NORMAL

        if not warn_active and health < WARN_ENTER_HEALTH:
            warn_active = True
        elif warn_active and health > WARN_EXIT_HEALTH:
            warn_active = False

        if warn_active and t_ai_warn is None:
            t_ai_warn = t
        if snap["static_alarms"]["any_warning"] and t_static_warn is None:
            t_static_warn = t
        if snap["static_alarms"]["any_critical"] and t_static_crit is None:
            t_static_crit = t

        # Collect classification & ROC-AUC evaluation points once fault has begun developing (t >= 5)
        if t >= 5:
            y_true.append(fault_code)
            y_pred.append(pred_final if pred_final in ALL_FAULT_CLASSES else FAULT_NORMAL)
            anomaly_scores.append(smooth_anomaly)

    lead_vs_warn = (
        (t_static_warn - t_ai_warn)
        if (t_static_warn is not None and t_ai_warn is not None)
        else None
    )
    lead_vs_crit = (
        (t_static_crit - t_ai_warn)
        if (t_static_crit is not None and t_ai_warn is not None)
        else None
    )

    meta = FAULT_MODES[fault_code]
    return {
        "fault_code": fault_code,
        "fault_key": meta["key"],
        "fault_label": meta["label"],
        "t_ai_warning_sec": t_ai_warn,
        "t_static_warning_sec": t_static_warn,
        "t_static_critical_sec": t_static_crit,
        "lead_time_vs_static_warning_sec": lead_vs_warn,
        "lead_time_vs_static_critical_sec": lead_vs_crit,
        "y_true": y_true,
        "y_pred": y_pred,
        "anomaly_scores": anomaly_scores,
        "latencies_ms": latencies_ms,
    }


def run_full_benchmark(bundle: dict[str, Any]) -> dict[str, Any]:
    """Run complete hold-out evaluation across Normal + all 6 fault scenarios."""
    normal_res = _evaluate_normal_and_transient_far(bundle)

    y_true_all: list[int] = [FAULT_NORMAL] * len(normal_res["normal_scores"])
    y_pred_all: list[int] = [
        FAULT_NORMAL if s < (100.0 - WARN_ENTER_HEALTH) else FAULT_BEARING_WEAR
        for s in normal_res["normal_scores"]
    ]
    bin_y_true: list[int] = [0] * len(normal_res["normal_scores"])
    bin_scores: list[float] = list(normal_res["normal_scores"])
    all_latencies: list[float] = list(normal_res["latencies_ms"])

    lead_time_rows: list[dict[str, Any]] = []
    fault_order = [
        FAULT_BEARING_WEAR,
        FAULT_CAVITATION,
        FAULT_COOLING_FOULING,
        FAULT_SHAFT_OVERLOAD,
        FAULT_VALVE_BLOCKAGE,
        FAULT_SENSOR_FAULT,
    ]

    for idx, fcode in enumerate(fault_order):
        # Average lead-time over 3 distinct hold-out seeds for statistical stability
        reps = [
            _replay_fault_scenario(bundle, fcode, seed=9100 + idx * 10 + r)
            for r in range(3)
        ]
        for rep in reps:
            y_true_all.extend(rep["y_true"])
            y_pred_all.extend(rep["y_pred"])
            bin_y_true.extend([1] * len(rep["anomaly_scores"]))
            bin_scores.extend(rep["anomaly_scores"])
            all_latencies.extend(rep["latencies_ms"])

        ai_ts = [r["t_ai_warning_sec"] for r in reps if r["t_ai_warning_sec"] is not None]
        sw_ts = [r["t_static_warning_sec"] for r in reps if r["t_static_warning_sec"] is not None]
        sc_ts = [r["t_static_critical_sec"] for r in reps if r["t_static_critical_sec"] is not None]
        lw = [
            r["lead_time_vs_static_warning_sec"]
            for r in reps
            if r["lead_time_vs_static_warning_sec"] is not None
        ]
        lc = [
            r["lead_time_vs_static_critical_sec"]
            for r in reps
            if r["lead_time_vs_static_critical_sec"] is not None
        ]

        lead_time_rows.append(
            {
                "fault_code": fcode,
                "fault_key": reps[0]["fault_key"],
                "fault_label": reps[0]["fault_label"],
                "t_ai_warning_sec": round(float(np.mean(ai_ts)), 1) if ai_ts else None,
                "t_static_warning_sec": round(float(np.mean(sw_ts)), 1) if sw_ts else None,
                "t_static_critical_sec": round(float(np.mean(sc_ts)), 1) if sc_ts else None,
                "lead_time_vs_static_warning_sec": round(float(np.mean(lw)), 1) if lw else None,
                "lead_time_vs_static_critical_sec": round(float(np.mean(lc)), 1) if lc else None,
            }
        )

    # Classification metrics
    macro_f1 = float(f1_score(y_true_all, y_pred_all, labels=ALL_FAULT_CLASSES, average="macro", zero_division=0))
    prec, rec, f1s, sup = precision_recall_fscore_support(
        y_true_all, y_pred_all, labels=ALL_FAULT_CLASSES, average=None, zero_division=0
    )
    cm = confusion_matrix(y_true_all, y_pred_all, labels=ALL_FAULT_CLASSES).tolist()

    per_class = []
    for i, c in enumerate(ALL_FAULT_CLASSES):
        per_class.append(
            {
                "code": c,
                "key": FAULT_MODES[c]["key"],
                "label": FAULT_MODES[c]["label"],
                "precision_pct": round(float(prec[i]) * 100.0, 1),
                "recall_pct": round(float(rec[i]) * 100.0, 1),
                "f1_pct": round(float(f1s[i]) * 100.0, 1),
                "support": int(sup[i]),
            }
        )

    # Binary Anomaly Detection metrics
    roc_auc = float(roc_auc_score(bin_y_true, bin_scores))
    pr_auc = float(average_precision_score(bin_y_true, bin_scores))

    lat_arr = np.asarray(all_latencies, dtype=np.float64)

    return {
        "evaluated_at": time.time(),
        "schema_version": "2.0",
        "feature_count": len(bundle["feature_names"]),
        "train_duration_sec": bundle.get("train_duration_sec", 0.0),
        "train_samples": bundle.get("train_samples", {}),
        "classification": {
            "macro_f1_pct": round(macro_f1 * 100.0, 2),
            "classes": [FAULT_MODES[c]["key"] for c in ALL_FAULT_CLASSES],
            "per_class": per_class,
            "confusion_matrix": cm,
        },
        "anomaly_detection": {
            "roc_auc": round(roc_auc, 4),
            "pr_auc": round(pr_auc, 4),
            "false_alarm_rate_pct": normal_res["false_alarm_rate_pct"],
            "normal_eval_steps": normal_res["total_steps"],
        },
        "latency_ms": {
            "avg": round(float(np.mean(lat_arr)), 2),
            "p50": round(float(np.percentile(lat_arr, 50)), 2),
            "p95": round(float(np.percentile(lat_arr, 95)), 2),
            "p99": round(float(np.percentile(lat_arr, 99)), 2),
        },
        "lead_time_comparison": lead_time_rows,
    }


def run_and_save_benchmark(
    bundle: dict[str, Any],
    model_dir: Path | None = None,
) -> dict[str, Any]:
    report = run_full_benchmark(bundle)
    target_dir = model_dir or get_model_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    metrics_path = target_dir / "metrics.json"
    with metrics_path.open("w", encoding="utf-8") as fh:
        json.dump(report, fh, indent=2)
    logger.info(
        "Benchmark saved to %s (Macro F1=%.2f%%, ROC-AUC=%.4f, FAR=%.2f%%, p95=%.2fms)",
        metrics_path,
        report["classification"]["macro_f1_pct"],
        report["anomaly_detection"]["roc_auc"],
        report["anomaly_detection"]["false_alarm_rate_pct"],
        report["latency_ms"]["p95"],
    )
    return report
