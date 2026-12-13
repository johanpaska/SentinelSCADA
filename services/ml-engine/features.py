"""30-Feature Physics-Informed Sliding-Window Feature Engineering Pipeline."""

from __future__ import annotations

from collections import deque
from typing import Iterable

import numpy as np

SENSOR_KEYS = ("rpm", "temp", "vib", "press", "flow", "curr")

FEATURE_NAMES: list[str] = (
    [f"raw_{k}" for k in SENSOR_KEYS]
    + [f"mean_{k}" for k in SENSOR_KEYS]
    + [f"std_{k}" for k in SENSOR_KEYS]
    + [f"slope_{k}" for k in SENSOR_KEYS]
    + [
        "hydraulic_power_kw",
        "electrical_power_kw",
        "efficiency_proxy",
        "flow_per_rpm",
        "head_per_rpm2",
        "thermal_vib_index",
    ]
)


def compute_physics_residuals(raw: np.ndarray) -> np.ndarray:
    """Compute 6 domain-specific pump & heat-exchanger residual features."""
    rpm, temp, vib, press, flow, curr = raw
    hydraulic_kw = (press * 1e5 * (flow / 60000.0)) / 1000.0
    electrical_kw = (1.7320508 * 380.0 * curr * 0.85) / 1000.0
    efficiency_proxy = hydraulic_kw / (electrical_kw + 0.01)
    flow_per_rpm = flow / (rpm + 1.0)
    rpm_norm_sq = (rpm / 1500.0) ** 2
    head_per_rpm2 = press / (rpm_norm_sq + 0.01)
    thermal_vib_index = (temp / 60.0) * (vib / 1.8)
    return np.array(
        [
            hydraulic_kw,
            electrical_kw,
            efficiency_proxy,
            flow_per_rpm,
            head_per_rpm2,
            thermal_vib_index,
        ],
        dtype=np.float64,
    )


class RollingFeatureExtractor:
    """Maintains a 10-second sliding window and emits a 30-element feature vector."""

    def __init__(self, window_size: int = 10, slope_horizon: int = 5) -> None:
        self.window_size = window_size
        self.slope_horizon = slope_horizon
        self._buf: deque[np.ndarray] = deque(maxlen=window_size)

    def reset(self) -> None:
        self._buf.clear()

    def push(self, readings: dict[str, float]) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
        """Push one 6-sensor reading and return (features_30, raw_6, slopes_6)."""
        raw = np.array([float(readings[k]) for k in SENSOR_KEYS], dtype=np.float64)
        self._buf.append(raw)
        arr = np.asarray(self._buf, dtype=np.float64)

        means = arr.mean(axis=0)
        stds = arr.std(axis=0)

        n = len(arr)
        if n >= 2:
            span = min(self.slope_horizon, n - 1)
            slopes = (arr[-1] - arr[-1 - span]) / float(span)
        else:
            slopes = np.zeros(6, dtype=np.float64)

        physics = compute_physics_residuals(raw)
        feat = np.concatenate([raw, means, stds, slopes, physics])
        return feat, raw, slopes


def extract_sequence_features(
    sequence: Iterable[dict[str, float]],
    window_size: int = 10,
    slope_horizon: int = 5,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Run RollingFeatureExtractor across an ordered episode of readings."""
    ext = RollingFeatureExtractor(window_size=window_size, slope_horizon=slope_horizon)
    feats = []
    raws = []
    slopes = []
    for item in sequence:
        f, r, s = ext.push(item)
        feats.append(f)
        raws.append(r)
        slopes.append(s)
    return (
        np.asarray(feats, dtype=np.float64),
        np.asarray(raws, dtype=np.float64),
        np.asarray(slopes, dtype=np.float64),
    )
