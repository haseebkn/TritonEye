"""Research-only support for HH/HV peaks. Never deletes a detection.

These are conservative queueing heuristics, not calibrated false-alarm rates.
The ring quantiles compare returns on the same native grid, without assuming
independent pixels, a particular sea state, or a fitted speckle distribution.
"""

from __future__ import annotations

import math
from typing import Any

import numpy as np

VERSION = "hh_hv_clutter_v1"
_RADIUS = 15
_COORD = np.arange(-_RADIUS, _RADIUS + 1)
_RING = np.maximum(abs(_COORD[:, None]), abs(_COORD[None, :])) > 5
# Divide the 31 x 31 ring (11 x 11 guard) into four sectors for a coarse
# heterogeneity check. Keep the axes on the bottom and right.
_SECTORS = (np.nonzero(_RING)[0] >= _RADIUS).astype(int) * 2 + (
    np.nonzero(_RING)[1] >= _RADIUS
)
_BANDS = ("HH", "HV")


def classify(images: np.ndarray[Any, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    """Rank one local-contrast peak for review, preserving ambiguous returns.

    The 3 x 3 core allows a one-pixel offset between band responses. Quantile
    evidence must also clear a dB floor to avoid ties in nearly flat water.
    A high tier means a stronger local response, not a verified vessel.
    """
    if images.shape != (2, 512, 512) or images.dtype.kind != "f":
        raise ValueError("Expected two native 512 x 512 float dB bands in HH/HV order")
    x, y = candidate["peak_pixel_xy"]
    bands = candidate["triggered_polarizations"]
    size = candidate["component_pixels"]
    margin = candidate["threshold_margin_db"]
    if (
        any(type(i) is not int or not 0 <= i < 512 for i in (x, y))
        or bands not in (["HH"], ["HV"], ["HH", "HV"])
        or type(size) is not int
        or size < 1
        or type(margin) not in (int, float)
        or not math.isfinite(margin)
        or margin < 0
    ):
        raise ValueError("Invalid HH/HV component")
    if min(x, y, 511 - x, 511 - y) < _RADIUS:
        return {"tier": "review", "reason": "incomplete_context"}
    window = images[
        :, y - _RADIUS : y + _RADIUS + 1, x - _RADIUS : x + _RADIUS + 1
    ].astype(float)
    if not np.isfinite(window).all() or np.any(window <= -60):
        return {"tier": "review", "reason": "invalid_context"}

    ring = window[:, _RING]
    core = images[:, y - 1 : y + 2, x - 1 : x + 2].reshape(2, 9).astype(float)
    median, high, extreme = np.quantile(
        ring, [0.5, 0.98, 0.995], axis=1, method="higher"
    )
    sectors = np.array([np.median(ring[:, _SECTORS == n], axis=1) for n in range(4)])
    spread = np.ptp(sectors, axis=0)
    # Require at least double the local median power for spatial support.
    supported = core >= np.maximum(high, median + 3.0)[:, None]
    strong = core >= np.maximum(extreme, median + 4.5)[:, None]
    primary = _BANDS.index(bands[0])
    neighbors = int(supported[primary].sum()) - int(supported[primary, 4])
    # Count similar bright responses in the same band, outside the guard.
    repeated = int(np.count_nonzero(ring[primary] >= core[primary, 4] - 1.0))
    diagnostics = {
        "ring_pixels": int(ring.shape[1]),
        "sector_spread_db_hh_hv": spread.round(3).tolist(),
        "core_max_above_median_db_hh_hv": (core.max(axis=1) - median).round(3).tolist(),
        "core_support_px_hh_hv": supported.sum(axis=1).tolist(),
        "comparable_ring_px": repeated,
        "reference_band": _BANDS[primary],
    }
    tier = "review"
    if np.any(spread > 6.0):
        # A coast or abrupt sea-state transition makes a shared ring unreliable.
        reason = "heterogeneous_background"
    elif strong[:, 4].any() and strong.any(axis=1).all():
        tier, reason = "priority", "dual_band_local_extremes"
    elif len(bands) == 2 or supported[1 - primary].any():
        reason = "cross_band_support"
    elif margin > 1.5:
        reason = "strong_single_band"
    elif neighbors >= 2 or size > 2:
        reason = "spatial_support"
    elif repeated >= math.ceil(0.01 * ring.shape[1]):
        tier, reason = "likely_clutter", "repeated_weak_spikes"
    elif size == 1 and neighbors == 0:
        tier, reason = "likely_clutter", "isolated_weak_spike"
    else:
        reason = "limited_support"
    return {"tier": tier, "reason": reason, **diagnostics}
