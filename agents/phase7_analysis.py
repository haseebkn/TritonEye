"""Development-only duplicate and environmental diagnostics and regional scoring."""

import math
from collections import Counter
from typing import Any

import numpy as np

from agents import hh_hv_metrics
from agents import phase6_external as us
from agents import phase6_scoring as baseline
from agents.baseline_statistics import poisson_interval

metrics = hh_hv_metrics

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
Point = tuple[int, int]


def suppress(
    image: Array, peaks: list[Point]
) -> tuple[list[Point], list[tuple[Point, Point]]]:
    """Greedy strongest-first suppression. Protect peaks separated by a deep saddle."""
    power = 10.0 ** (image.astype(float) / 10)
    if len(set(peaks)) != len(peaks):
        raise ValueError("Duplicate input centre")
    ranked = []
    for x, y in peaks:
        if not (30 <= x < image.shape[2] - 30 and 30 <= y < image.shape[1] - 30):
            raise ValueError("Outside support")
        ring = power[:, y - 30 : y + 31, x - 30 : x + 31].sum((1, 2)) - power[
            :, y - 5 : y + 6, x - 5 : x + 6
        ].sum((1, 2))
        ranked.append((-min(power[:, y, x] * 3600 / ring), y, x))
    kept: list[Point] = []
    suppressed: list[tuple[Point, Point]] = []
    for _, y, x in sorted(ranked):
        for u, v in kept:
            d = math.dist((x, y), (u, v))
            if d > 10:
                continue
            xx, yy = (
                np.rint(np.linspace((x, y), (u, v), math.ceil(d) + 1)).astype(int).T
            )
            line = image[:, yy, xx]
            # Preserve a pair if either band falls 6 dB below both ends.
            if np.any(line.min(axis=1) <= np.minimum(line[:, 0], line[:, -1]) - 6):
                continue
            suppressed.append(((x, y), (u, v)))
            break
        else:
            kept.append((x, y))
    return kept, suppressed


def external() -> dict[str, int]:
    result: Counter[str] = Counter()
    for row, data in us.samples():
        image, point, delta, _ = us.decode(row, data)
        if delta > 0.71:
            raise ValueError("Unaligned external control")
        raw = baseline._detect_grid(image, 264)
        kept, _ = suppress(image, raw)
        for key, peaks in (("raw", raw), ("retained", kept)):
            result[key] += len(peaks)
            result[key + "_paired"] += int(
                any(math.dist(point, p) <= 10 for p in peaks)
            )
        result["windows"] += 1
    return dict(result)


def environment(candidate: Row, clutter: Row, shore: Row) -> str:
    if not shore["keep"]:
        return "coastal_or_infrastructure"
    if clutter["tier"] == "likely_clutter":
        return "speckle_or_sea_clutter"
    if clutter["reason"] == "heterogeneous_background":
        return "mixed_surface_review"
    if candidate["component_pixels"] >= 25:
        return "extended_return_ice_or_vessel_review"
    if clutter["tier"] == "priority":
        return "compact_dual_band_review"
    return "ambiguous_review"


def score_subset(rows: list[Row], truth: dict[str, list[Point]]) -> Row:
    """Called only with separately admitted exhaustive support labels."""
    if not rows or set(truth) != {r["file"] for r in rows} or len(rows) != len(truth):
        raise ValueError("Incomplete reference")
    result = {}
    for mode in ("raw", "retained"):
        total = metrics._summary(
            [metrics._match(r[mode], truth[r["file"]]) for r in rows]
        )
        tp, fp, fn = (total[k] for k in ("tp", "fp", "fn"))
        area = len(rows) * 4.52**2
        total.update(
            f1=2 * tp / (2 * tp + fp + fn) if 2 * tp + fp + fn else None,
            false_alarms_per_km2=fp / area,
            conditional_fa_ci95=poisson_interval(fp, area),
        )
        result[mode] = total
    return result
