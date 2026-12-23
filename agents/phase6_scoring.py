"""Phase 6 validation-only baseline and conditional statistics."""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy import ndimage

from agents import hh_hv_metrics as metrics
from agents.baseline_statistics import binomial_interval, poisson_interval

Row = dict[str, Any]
Point = tuple[int, int]
BASELINE = {
    "outer": 61,
    "guard": 11,
    "threshold_db": 10,
    "min_pixels": 3,
    "connectivity": 8,
    "radius_px": metrics.RADIUS_PX,
    "spacing_m": 10,
}


def detect(image: np.ndarray[Any, Any]) -> list[Point]:
    """Fixed dual-pol annular power contrast. No tuning on these windows."""
    return _detect_grid(image, 512)


def _detect_grid(image: np.ndarray[Any, Any], side: int) -> list[Point]:
    if (
        side not in (264, 512)
        or image.shape != (2, side, side)
        or not np.isfinite(image).all()
        or (image == -60).any()
    ):
        raise ValueError("Expected two complete calibrated bands")
    power = np.power(10.0, image.astype(float) / 10.0)

    def total(side: int) -> np.ndarray[Any, Any]:
        return ndimage.uniform_filter(power, size=(1, side, side)) * side**2  # type: ignore[no-any-return]

    outer, guard = BASELINE["outer"], BASELINE["guard"]
    background = (total(outer) - total(guard)) / (outer**2 - guard**2)
    crop = np.s_[:, 30:-30, 30:-30]
    if not np.isfinite(power).all() or not np.all(background[crop] > 0):
        raise ValueError("Invalid reference power")
    score = np.min(power[crop] / background[crop], axis=0)
    labels, _ = ndimage.label(
        score >= 10 ** (BASELINE["threshold_db"] / 10), np.ones((3, 3))
    )
    peaks = []
    for i, region in enumerate(ndimage.find_objects(labels), 1):
        mask = labels[region] == i
        if mask.sum() < BASELINE["min_pixels"]:
            continue
        local = np.where(mask, score[region], -np.inf)
        y, x = np.unravel_index(local.argmax(), local.shape)
        peaks.append((int(x) + region[1].start + 30, int(y) + region[0].start + 30))
    return peaks


def _f1(p: float, r: float) -> float:
    return 2 * p * r / (p + r) if p + r else 0.0


def score(predictions: dict[str, list[Point]], review: Row, template: Row) -> Row:
    """Only for a separately admitted reference. Never called for AI returns."""
    truth = metrics._truth(review, template)
    if not truth or set(predictions) != set(truth):
        raise ValueError("Prediction and reference coverage differ")
    rows = []
    for key, points in predictions.items():
        checked = [metrics._point(list(p)) for p in points]
        if len(set(checked)) != len(checked):
            raise ValueError("Duplicate prediction")
        rows.append(metrics._match(checked, truth[key]))
    result = metrics._summary(rows)
    tp, fp, fn = (result[k] for k in ("tp", "fp", "fn"))
    area = len(rows) * ((482 - 30) * BASELINE["spacing_m"] / 1000) ** 2
    result.update(
        nominal_km2=area,
        false_alarms_per_km2=fp / area,
        false_alarms_per_km2_ci95_conditional=poisson_interval(fp, area),
        f1=2 * tp / (2 * tp + fp + fn) if tp + fp + fn else None,
        f1_ci95_conditional=None,
    )
    # Bonferroni simultaneous bounds transformed by the monotone harmonic mean.
    p = binomial_interval(tp, tp + fp, 0.025)
    r = binomial_interval(tp, tp + fn, 0.025)
    if p and r:
        result["f1_ci95_conditional"] = [_f1(a, b) for a, b in zip(p, r, strict=True)]
    return result
