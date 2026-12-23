"""Research-only adaptive HH/HV contrast, with unchanged component rules.

Use the frozen arithmetic mean in linear power unless that background
exceeds the mean in dB by at least 3 dB. This gap between arithmetic and
geometric power means flags strongly heterogeneous rings. In those rings
use the exact median in dB to limit the effect of bright outliers. This
heuristic cannot tell a shoreline from rough sea or a vessel from clutter.
"""

from __future__ import annotations

from typing import Any

import numpy as np
from scipy.ndimage import uniform_filter

from agents.hh_hv_candidates import Settings, _components, frozen_settings

VERSION = "hh_hv_mixed_ring_v1"
GAP_DB = 3.0
Array = np.ndarray[Any, Any]


def _ring(values: Array, settings: Settings) -> Array:
    """Sum over the full square excluding the central guard."""
    outer, guard = settings.outer, settings.guard
    return (
        uniform_filter(values, outer, mode="constant") * outer**2
        - uniform_filter(values, guard, mode="constant") * guard**2
    )


def _potential(db: Array, mixed: Array, threshold: float, settings: Settings) -> Array:
    """Conservatively prune pixels where the median cannot trigger.

    At least half the ring must be <= centre minus threshold. Round that
    cutoff upwards and count the entire outer square including the guard.
    Both relaxations can only increase the count. This avoids computing
    thousands of exact median windows on dark water. The bound never sets
    a contrast, score or threshold.
    """
    result = np.zeros_like(mixed)
    if not mixed.any():
        return result
    cutoff = db - threshold
    outer = settings.outer
    half = (outer**2 - settings.guard**2) // 2
    levels = cutoff[mixed]
    # A fixed number of passes independent of the backscatter range.
    for edge in np.linspace(levels.min(), levels.max(), 17):
        test = mixed & (cutoff <= edge)
        if test.any():
            count = uniform_filter((db <= edge).astype(float), outer, mode="constant")
            result[test] = np.rint(count[test] * outer**2) >= half
            mixed = mixed & ~test
    return result


def _median(db: Array, centres: Array, settings: Settings) -> Array:
    """Exact ring median at selected centres in bounded batches."""
    radius = settings.outer // 2
    grid = np.arange(-radius, radius + 1)
    dy, dx = np.nonzero(
        np.maximum(abs(grid[:, None]), abs(grid[None, :])) > settings.guard // 2
    )
    dy, dx = dy - radius, dx - radius
    rows, cols = np.nonzero(centres)
    values = np.empty(len(rows))
    for start in range(0, len(rows), 128):
        batch = slice(start, start + 128)
        samples = db[rows[batch, None] + dy, cols[batch, None] + dx]
        values[batch] = np.median(samples, axis=1, overwrite_input=True)
    return values


def generate(images: Array) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Accept paired native HH then HV sigma0 in dB, using frozen support.

    Returns candidates and support in the same schema as hh_hv_candidates.
    The comparison is exploratory. No classifier or operational alerts.
    """
    settings, _ = frozen_settings()
    if (
        images.ndim != 3
        or images.shape[0] != 2
        or images.dtype.kind != "f"
        or min(images.shape[1:]) < settings.outer
        or images[0].size > settings.maximum_pixels
    ):
        raise ValueError("Expected bounded floating-point HH then HV in dB")
    valid = np.isfinite(images).all(axis=0) & (images > -60).all(axis=0)
    db = np.where(valid, images, 0).astype(float)
    with np.errstate(over="ignore"):
        power = np.power(10.0, db / 10.0)
    power[:, ~valid] = 0
    if not np.isfinite(power).all():
        raise ValueError("Nonfinite linear sigma0")
    count = settings.outer**2 - settings.guard**2
    supported = valid & (np.rint(_ring(valid.astype(float), settings)) == count)
    radius = settings.outer // 2
    supported[:radius, :] = supported[-radius:, :] = False
    supported[:, :radius] = supported[:, -radius:] = False

    contrast = np.full(images.shape, -np.inf, dtype=float)
    mixed = np.zeros(images.shape, dtype=bool)
    possible = np.zeros_like(valid)
    for b, threshold in enumerate(settings.thresholds):
        mean = _ring(power[b], settings) / count
        if not np.all(np.isfinite(mean[supported]) & (mean[supported] > 0)):
            raise ValueError("Invalid linear background")
        log_mean = _ring(db[b], settings) / count
        mixed[b, supported] = (
            10 * np.log10(mean[supported]) - log_mean[supported] >= GAP_DB
        )
        regular = supported & ~mixed[b]
        contrast[b, regular] = 10 * np.log10(power[b, regular] / mean[regular])
        possible |= (contrast[b] >= threshold) | _potential(
            db[b], mixed[b], threshold, settings
        )
    # Use the union across bands. A single-band trigger must still carry
    # the exact opposite-band contrast at its assigned peak.
    for b in (0, 1):
        needed = mixed[b] & possible
        contrast[b, needed] = db[b, needed] - _median(db[b], needed, settings)
    return _components(contrast, valid, supported, ("HH", "HV"), settings)
