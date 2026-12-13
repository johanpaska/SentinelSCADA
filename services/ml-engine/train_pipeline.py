"""Automated ML Bootstrapping: Synthetic Physics Generator, Isolation Forest & Random Forest."""

from __future__ import annotations

import logging
import math
import os
import sys
import time
from pathlib import Path
from typing import Any

import joblib
import numpy as np
from sklearn.ensemble import IsolationForest, RandomForestClassifier
from sklearn.preprocessing import StandardScaler

from features import FEATURE_NAMES, RollingFeatureExtractor

logger = logging.getLogger("ml-engine.train")


def _ensure_plc_shared_on_path() -> None:
    here = Path(__file__).resolve().parent
    candidates = [
        here / "plc_shared",
        here.parent / "virtual-plc",
        Path("/app/plc_shared"),
    ]
    for p in candidates:
        if p.is_dir() and str(p) not in sys.path:
            sys.path.insert(0, str(p))
            return


_ensure_plc_shared_on_path()

from physics_sim import PumpPhysicsSimulator  # noqa: E402
from register_map import (  # noqa: E402
    FAULT_BEARING_WEAR,
    FAULT_CAVITATION,
    FAULT_COOLING_FOULING,
    FAULT_NORMAL,
    FAULT_SENSOR_FAULT,
    FAULT_SHAFT_OVERLOAD,
    FAULT_UNKNOWN_ANOMALY,
    FAULT_VALVE_BLOCKAGE,
)

ALL_FAULT_CLASSES = [
    FAULT_NORMAL,
    FAULT_BEARING_WEAR,
    FAULT_CAVITATION,
    FAULT_COOLING_FOULING,
    FAULT_SHAFT_OVERLOAD,
    FAULT_VALVE_BLOCKAGE,
    FAULT_SENSOR_FAULT,
]


def get_model_dir() -> Path:
    env_dir = os.getenv("MODEL_DIR")
    if env_dir:
        p = Path(env_dir)
    else:
        p = Path(__file__).resolve().parent.parent.parent / "models"
    p.mkdir(parents=True, exist_ok=True)
    return p


def _simulate_episode(
    seed: int,
    fault_mode: int,
    warmup_steps: int,
    active_steps: int,
    severity: float = 1.0,
    ramp_speed: str = "normal",
    rpm_setpoint: float = 1485.0,
    valve_pct: float = 100.0,
    skip_early_steps: int = 3,
) -> tuple[list[np.ndarray], list[np.ndarray], list[np.ndarray]]:
    """Run a physics episode and return collected (features_30, raw_6, slopes_6)."""
    sim = PumpPhysicsSimulator(seed=seed)
    sim.set_setpoints(rpm_setpoint=rpm_setpoint, valve_opening_pct=valve_pct)
    ext = RollingFeatureExtractor(window_size=10, slope_horizon=5)

    for _ in range(warmup_steps):
        snap = sim.step(1.0)
        ext.push(snap["readings"])

    if fault_mode != FAULT_NORMAL:
        sim.set_fault(fault_mode, severity=severity, ramp_speed=ramp_speed)

    feats: list[np.ndarray] = []
    raws: list[np.ndarray] = []
    slopes: list[np.ndarray] = []

    for step_idx in range(active_steps):
        snap = sim.step(1.0)
        f, r, s = ext.push(snap["readings"])
        if fault_mode == FAULT_NORMAL or step_idx >= skip_early_steps:
            feats.append(f)
            raws.append(r)
            slopes.append(s)

    return feats, raws, slopes


def calibrate_anomaly_score(
    decision_value: float,
    calibration: dict[str, float],
) -> float:
    """Map IsolationForest decision_function value into smooth calibrated 0..100 anomaly score."""
    p01 = calibration["norm_p01"]
    p50 = calibration["norm_p50"]
    scale = max(calibration["scale"], 0.020)

    # Midpoint below normal p01 so 99.5%+ normal multi-load readings stay below 22 (Health >= 78)
    midpoint = p01 - 0.55 * (p50 - p01) - 0.045
    z = (midpoint - decision_value) / scale
    z = float(np.clip(z, -12.0, 12.0))
    prob = 1.0 / (1.0 + math.exp(-z))
    return float(np.clip(prob * 100.0, 0.0, 100.0))


def score_and_classify(
    bundle: dict[str, Any],
    feat_30: np.ndarray,
    health_score_smoothed: float | None = None,
    unknown_proba_threshold: float = 0.55,
) -> dict[str, Any]:
    """Run hybrid calibrated IsolationForest + RandomForest with Unknown-Anomaly fallback."""
    x = feat_30.reshape(1, -1)
    x_scaled = bundle["scaler"].transform(x)

    decision_val = float(bundle["iso_forest"].decision_function(x_scaled)[0])
    iso_anomaly = calibrate_anomaly_score(decision_val, bundle["calibration"])

    proba = bundle["rf_classifier"].predict_proba(x)[0]
    classes = [int(c) for c in bundle["rf_classifier"].classes_]

    prob_map = {int(c): float(p) for c, p in zip(classes, proba)}
    p_normal = prob_map.get(FAULT_NORMAL, 0.0)
    rf_fault_score = (1.0 - p_normal) * 100.0

    # Hybrid anomaly score:
    # - Unsupervised IsoForest catches novel/unknown anomalies
    # - Supervised RF posterior catches subtle known faults (e.g., Frozen RTD Sensor, early drift)
    #   while keeping false alarms near 0% on normal multi-load variations
    raw_anomaly = float(np.clip(max(iso_anomaly, 0.92 * rf_fault_score), 0.0, 100.0))

    eff_health = (
        health_score_smoothed
        if health_score_smoothed is not None
        else (100.0 - raw_anomaly)
    )

    ranked = sorted(
        zip(classes, [float(p) for p in proba]),
        key=lambda kv: kv[1],
        reverse=True,
    )
    top_class, top_prob = ranked[0]

    if eff_health >= 78.0 and (top_class == FAULT_NORMAL or top_prob < 0.85):
        pred_class = FAULT_NORMAL
        pred_conf = int(round(max(top_prob if top_class == FAULT_NORMAL else (eff_health / 100.0), 0.78) * 100))
    else:
        non_normal = [(c, p) for c, p in ranked if c != FAULT_NORMAL]
        best_fault, best_fault_p = non_normal[0]
        if best_fault_p < unknown_proba_threshold:
            pred_class = FAULT_UNKNOWN_ANOMALY
            pred_conf = int(round((1.0 - best_fault_p) * 100))
        else:
            pred_class = best_fault
            pred_conf = int(round(best_fault_p * 100))

    top3 = [
        {"code": int(c), "prob": round(float(p) * 100.0, 1)}
        for c, p in ranked[:3]
    ]

    return {
        "decision_value": decision_val,
        "iso_anomaly_score": iso_anomaly,
        "raw_anomaly_score": raw_anomaly,
        "fault_pred": int(pred_class),
        "confidence": int(np.clip(pred_conf, 0, 100)),
        "top_probabilities": top3,
    }


def train_and_save_bundle(model_dir: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Generate synthetic physics dataset, fit models, evaluate benchmark, and persist."""
    t0 = time.perf_counter()
    target_dir = model_dir or get_model_dir()
    target_dir.mkdir(parents=True, exist_ok=True)

    logger.info("Starting automated ML training pipeline (30 physics-informed features)...")

    # 1. Generate Normal Training Data across operating regimes
    normal_feats: list[np.ndarray] = []
    normal_raws: list[np.ndarray] = []
    normal_slopes: list[np.ndarray] = []

    normal_regimes = [
        (1485.0, 100.0, 101, 450),
        (1485.0, 100.0, 102, 450),
        (1485.0, 100.0, 103, 450),
        (1485.0, 100.0, 104, 450),
        (1460.0, 100.0, 105, 350),
        (1505.0, 100.0, 106, 350),
        (1485.0, 95.0, 107, 350),
        (1475.0, 98.0, 108, 350),
        (1495.0, 100.0, 109, 400),
    ]
    for rpm_sp, vlv, seed, steps in normal_regimes:
        f_ep, r_ep, s_ep = _simulate_episode(
            seed=seed,
            fault_mode=FAULT_NORMAL,
            warmup_steps=20,
            active_steps=steps,
            rpm_setpoint=rpm_sp,
            valve_pct=vlv,
        )
        normal_feats.extend(f_ep)
        normal_raws.extend(r_ep)
        normal_slopes.extend(s_ep)

    # Add normal load-shift transition episodes (setpoint changes during normal operation)
    for seed_ls in (201, 202, 203):
        sim_ls = PumpPhysicsSimulator(seed=seed_ls)
        ext_ls = RollingFeatureExtractor(window_size=10, slope_horizon=5)
        for st in range(260):
            if st == 60:
                sim_ls.set_setpoints(rpm_setpoint=1465.0, valve_opening_pct=96.0)
            elif st == 140:
                sim_ls.set_setpoints(rpm_setpoint=1500.0, valve_opening_pct=100.0)
            elif st == 200:
                sim_ls.set_setpoints(rpm_setpoint=1480.0, valve_opening_pct=98.0)
            snap_ls = sim_ls.step(1.0)
            f_ls, r_ls, s_ls = ext_ls.push(snap_ls["readings"])
            if st >= 15:
                normal_feats.append(f_ls)
                normal_raws.append(r_ls)
                normal_slopes.append(s_ls)

    # Add normal post-startup warm-up episodes (so warming from 54-59 C to 61 C is learned as NORMAL)
    from register_map import STATE_RUNNING, STATE_STOPPED
    for seed_wu, init_t in ((211, 55.0), (212, 57.5), (213, 59.0)):
        sim_wu = PumpPhysicsSimulator(seed=seed_wu, state=STATE_STOPPED)
        sim_wu.temp = init_t
        ext_wu = RollingFeatureExtractor(window_size=10, slope_horizon=5)
        sim_wu.command_start()
        rt_wu = 0
        for _ in range(90):
            snap_wu = sim_wu.step(1.0)
            f_wu, r_wu, s_wu = ext_wu.push(snap_wu["readings"])
            if snap_wu["state"] == STATE_RUNNING:
                rt_wu += 1
                if rt_wu >= 6:
                    normal_feats.append(f_wu)
                    normal_raws.append(r_wu)
                    normal_slopes.append(s_wu)

    X_normal = np.asarray(normal_feats, dtype=np.float64)
    raws_normal = np.asarray(normal_raws, dtype=np.float64)
    slopes_normal = np.asarray(normal_slopes, dtype=np.float64)

    # Fit StandardScaler + IsolationForest on Normal data
    scaler = StandardScaler()
    X_normal_scaled = scaler.fit_transform(X_normal)

    iso_forest = IsolationForest(
        n_estimators=140,
        max_samples=512,
        contamination=0.008,
        random_state=42,
        n_jobs=-1,
    )
    iso_forest.fit(X_normal_scaled)
    # Switch to single-threaded inference to eliminate joblib threadpool overhead on 1-row calls
    iso_forest.n_jobs = 1

    # Compute calibration stats on hold-out multi-load normal validation episode
    val_sim = PumpPhysicsSimulator(seed=500)
    val_ext = RollingFeatureExtractor(window_size=10, slope_horizon=5)
    val_norm_f = []
    for st in range(420):
        if st == 120:
            val_sim.set_setpoints(rpm_setpoint=1468.0, valve_opening_pct=97.0)
        elif st == 240:
            val_sim.set_setpoints(rpm_setpoint=1500.0, valve_opening_pct=100.0)
        snap_v = val_sim.step(1.0)
        fv, _, _ = val_ext.push(snap_v["readings"])
        if st >= 20:
            val_norm_f.append(fv)
    val_dec = iso_forest.decision_function(scaler.transform(np.asarray(val_norm_f)))
    norm_p01 = float(np.percentile(val_dec, 0.5))
    norm_p05 = float(np.percentile(val_dec, 5))
    norm_p50 = float(np.percentile(val_dec, 50))
    cal_scale = max((norm_p50 - norm_p01) * 0.35, 0.020)

    calibration = {
        "norm_p01": norm_p01,
        "norm_p05": norm_p05,
        "norm_p50": norm_p50,
        "scale": cal_scale,
    }

    # Baseline sensor stats for XAI attribution
    baseline = {
        "mean_raw": raws_normal.mean(axis=0).tolist(),
        "std_raw": np.maximum(raws_normal.std(axis=0), [4.0, 1.2, 0.14, 0.08, 2.0, 0.35]).tolist(),
        "std_slope": np.maximum(slopes_normal.std(axis=0), [1.5, 0.12, 0.04, 0.03, 0.6, 0.08]).tolist(),
    }

    # 2. Generate Balanced Labeled Dataset for RandomForest (Normal + 6 Faults)
    X_clf_list: list[np.ndarray] = []
    y_clf_list: list[int] = []

    # Add 1,400 normal samples
    rng = np.random.default_rng(42)
    norm_idx = rng.choice(len(X_normal), size=min(1400, len(X_normal)), replace=False)
    for idx in norm_idx:
        X_clf_list.append(X_normal[idx])
        y_clf_list.append(FAULT_NORMAL)

    # Add ~900 samples per fault across severities & ramp speeds (early, mid, severe)
    fault_configs = [
        (0.65, "slow"),
        (0.80, "normal"),
        (0.95, "normal"),
        (1.00, "normal"),
        (1.10, "fast"),
        (0.90, "fast"),
        (0.75, "slow"),
        (1.00, "slow"),
    ]
    seed_counter = 1000
    for fault_code in ALL_FAULT_CLASSES:
        if fault_code == FAULT_NORMAL:
            continue
        for sev, ramp in fault_configs:
            for rep in range(3):
                seed_counter += 1
                ep_len = 46 if fault_code in (FAULT_BEARING_WEAR, FAULT_COOLING_FOULING) else 32
                skip = 3 if fault_code in (FAULT_BEARING_WEAR, FAULT_COOLING_FOULING, FAULT_VALVE_BLOCKAGE) else 2
                f_ep, _, _ = _simulate_episode(
                    seed=seed_counter,
                    fault_mode=fault_code,
                    warmup_steps=18,
                    active_steps=ep_len,
                    severity=sev,
                    ramp_speed=ramp,
                    skip_early_steps=skip,
                )
                X_clf_list.extend(f_ep)
                y_clf_list.extend([fault_code] * len(f_ep))

    X_clf = np.asarray(X_clf_list, dtype=np.float64)
    y_clf = np.asarray(y_clf_list, dtype=np.int64)

    rf_clf = RandomForestClassifier(
        n_estimators=140,
        max_depth=16,
        min_samples_leaf=2,
        class_weight="balanced",
        random_state=42,
        n_jobs=-1,
    )
    rf_clf.fit(X_clf, y_clf)
    # Switch to single-threaded inference for ultra-low (<10ms) real-time 1 Hz CPU latency
    rf_clf.n_jobs = 1

    train_duration = round(time.perf_counter() - t0, 2)
    bundle: dict[str, Any] = {
        "schema_version": "2.0",
        "trained_at": time.time(),
        "train_duration_sec": train_duration,
        "feature_names": FEATURE_NAMES,
        "scaler": scaler,
        "iso_forest": iso_forest,
        "rf_classifier": rf_clf,
        "calibration": calibration,
        "baseline": baseline,
        "train_samples": {
            "normal_iso_forest": int(len(X_normal)),
            "labeled_rf_classifier": int(len(X_clf)),
        },
    }

    bundle_path = target_dir / "bundle.joblib"
    joblib.dump(bundle, bundle_path, compress=3)
    logger.info(
        "Saved ML bundle to %s in %.2fs (IsoForest=%d, RF=%d samples)",
        bundle_path,
        train_duration,
        len(X_normal),
        len(X_clf),
    )

    from benchmark_eval import run_and_save_benchmark

    metrics = run_and_save_benchmark(bundle, model_dir=target_dir)
    return bundle, metrics


def load_or_train_bundle(model_dir: Path | None = None) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load existing bundle + metrics, or bootstrap automatically if missing."""
    import json

    target_dir = model_dir or get_model_dir()
    bundle_path = target_dir / "bundle.joblib"
    metrics_path = target_dir / "metrics.json"

    if bundle_path.is_file():
        bundle = joblib.load(bundle_path)
        if metrics_path.is_file():
            with metrics_path.open("r", encoding="utf-8") as fh:
                metrics = json.load(fh)
            return bundle, metrics
        from benchmark_eval import run_and_save_benchmark

        metrics = run_and_save_benchmark(bundle, model_dir=target_dir)
        return bundle, metrics

    return train_and_save_bundle(model_dir=target_dir)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    _, report = train_and_save_bundle()
    print(
        f"Done! Macro F1={report['classification']['macro_f1_pct']}%, "
        f"ROC-AUC={report['anomaly_detection']['roc_auc']}, "
        f"FAR={report['anomaly_detection']['false_alarm_rate_pct']}%, "
        f"p95={report['latency_ms']['p95']}ms"
    )
