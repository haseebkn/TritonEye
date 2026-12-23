"""Location-blind, dual-polarization local contrast screen, revision 1.

Inputs are aligned native unsigned 16-bit amplitude panels. Screen each band
separately, then retain every plausible spatial pairing. Coordinates are pixel
centres, with (0, 0) at the top left. All results are private.

An outer square of radius 12 excludes a guard square of radius 4. Median and
quartiles of this ring estimate background in each band. In log amplitude,
the support and seed thresholds are one and two interquartile ranges above
the median, with amplitude floors of 2x and 4x. This assumes approximately
stationary local texture. It is a contrast rule, with no calibrated false
alarm rate. The core filter rejects isolated spikes and thin sidelobes, but
compact sidelobes can survive and nearby reflectors can merge. Reanalyzing
the same pixels cannot independently establish identity or object class.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterator
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

VERSION = "local_annulus_v1"
_RADIUS = 12
_GUARD = 4
_SIDE = 2 * _RADIUS + 1
_TOLERANCE = 3
_Point = tuple[int, int]
_Array = np.ndarray[Any, Any]
_Record = dict[str, Any]


def _footprint(shape: tuple[int, ...], radius: int) -> _Array:
    """Number of in-panel cells in a square, including at truncated edges."""
    lengths = []
    for size in shape:
        pos = np.arange(size)
        lengths.append(np.minimum(size, pos + radius + 1) - np.maximum(0, pos - radius))
    return np.multiply.outer(*lengths)  # type: ignore[no-any-return]


def _background(image: _Array) -> tuple[_Array, _Array] | None:
    """Compute order statistics in bounded strips without reflected samples."""
    r = _RADIUS
    axis = np.abs(np.arange(-r, r + 1))
    ring = np.maximum.outer(axis, axis) > _GUARD
    area = _footprint(image.shape, r) - _footprint(image.shape, _GUARD)
    windows = sliding_window_view(np.pad(image, r), (_SIDE, _SIDE))
    median = np.empty(image.shape, dtype=float)
    spread = np.empty_like(median)
    for start in range(0, len(image), 8):
        rows = slice(start, start + 8)
        samples = np.ascontiguousarray(windows[rows][:, :, ring])
        n = np.count_nonzero(samples, axis=-1)
        if np.any(4 * n < 3 * area[rows]):
            return None
        samples.sort(axis=-1)
        # Padding and missing samples sort before every valid positive DN.
        first = samples.shape[-1] - n
        indices = first[..., None] + (n[..., None] * np.arange(1, 4)) // 4
        q = np.take_along_axis(samples, indices, axis=-1)
        median[rows] = q[:, :, 1]
        spread[rows] = q[:, :, 2] / q[:, :, 0]
    return median, spread


def _groups(points: set[_Point]) -> Iterator[list[_Point]]:
    """Partition a private working set by eight-neighbour connectivity."""
    while points:
        group = [points.pop()]
        for x, y in group:
            for u in range(x - 1, x + 2):
                for v in range(y - 1, y + 2):
                    if (u, v) in points:
                        points.remove((u, v))
                        group.append((u, v))
        yield group


def _detect(image: _Array) -> tuple[list[_Record], int] | None:
    background = _background(image)
    if background is None:
        return None
    median, spread = background
    ratio = image / median
    support = ratio >= np.maximum(2.0, spread)
    seed = ratio >= np.maximum(4.0, spread**2)
    # Require the seed itself to lie in a 2x2 patch with >=3 support cells.
    a = support.astype(np.uint8)
    blocks = a[:-1, :-1] + a[1:, :-1] + a[:-1, 1:] + a[1:, 1:] >= 3
    core = np.zeros_like(seed)
    height, width = image.shape
    for i in (0, 1):
        for j in (0, 1):
            core[i : i + height - 1, j : j + width - 1] |= blocks
    core &= seed
    found: list[_Record] = []
    extended = 0
    coordinates = {(int(x), int(y)) for y, x in np.argwhere(support)}
    for group in _groups(coordinates):
        strong = {(x, y) for x, y in group if core[y, x]}
        if not strong:
            continue
        xs, ys = zip(*group, strict=True)
        # Exclude clipped or extended structures at the reference-ring scale.
        if (
            min(xs) == 0
            or min(ys) == 0
            or max(xs) == width - 1
            or max(ys) == height - 1
            or max(xs) - min(xs) >= _SIDE
            or max(ys) - min(ys) >= _SIDE
            or len(group) > _RADIUS**2
        ):
            extended += 1
            continue
        # Separate strong cores joined only by weaker support.
        for component in _groups(strong):
            n = len(component)
            found.append(
                {
                    "x": sum(x for x, _ in component) / n,
                    "y": sum(y for _, y in component) / n,
                    "core_pixels": n,
                    "peak_multiple": float(max(ratio[y, x] for x, y in component)),
                }
            )
    found.sort(key=lambda p: (p["y"], p["x"]))
    return found, extended


def _pairs(vv: list[_Record], vh: list[_Record]) -> list[_Record]:
    """Report every pairing within tolerance, including one-to-many alternatives."""
    bins: dict[_Point, list[int]] = defaultdict(list)
    for j, b in enumerate(vh):
        bins[math.floor(b["x"] / _TOLERANCE), math.floor(b["y"] / _TOLERANCE)].append(j)
    matches: list[_Record] = []
    for i, a in enumerate(vv):
        cx, cy = math.floor(a["x"] / _TOLERANCE), math.floor(a["y"] / _TOLERANCE)
        for x in range(cx - 1, cx + 2):
            for y in range(cy - 1, cy + 2):
                for j in bins.get((x, y), []):
                    b = vh[j]
                    distance = math.hypot(a["x"] - b["x"], a["y"] - b["y"])
                    if distance <= _TOLERANCE:
                        matches.append(
                            {
                                "x": (a["x"] + b["x"]) / 2,
                                "y": (a["y"] + b["y"]) / 2,
                                "vv_index": i,
                                "vh_index": j,
                                "separation_px": distance,
                            }
                        )
    left = Counter(p["vv_index"] for p in matches)
    right = Counter(p["vh_index"] for p in matches)
    for row in matches:
        row["ambiguous"] = left[row["vv_index"]] > 1 or right[row["vh_index"]] > 1
    return matches


def analyze(vv: list[list[int]], vh: list[list[int]]) -> _Record:
    """Require 95% jointly valid samples and 75% coverage in each local ring."""
    bands = [np.asarray(grid) for grid in (vv, vh)]
    if bands[0].shape != bands[1].shape or any(
        b.ndim != 2
        or max(b.shape) > 512
        or b.dtype.kind not in "iu"
        or np.any(b < 0)
        or np.any(b > 65535)
        for b in bands
    ):
        raise ValueError("Expected aligned uint16 panels up to 512 by 512")
    result: _Record = {
        "version": VERSION,
        "status": "insufficient_support",
        "tolerance_px": _TOLERANCE,
        "peaks": [],
        "vv_count": 0,
        "vh_count": 0,
    }
    if min(bands[0].shape) < _SIDE:
        return {**result, "reason": "panel_too_small"}
    valid = [(b > 0) & (b < 65535) for b in bands]
    if np.mean(valid[0] & valid[1]) < 0.95:
        return {**result, "reason": "missing_samples"}
    for key, band, mask in zip(("vv", "vh"), bands, valid, strict=True):
        detected = _detect(np.where(mask, band, 0).astype(np.uint16))
        if detected is None:
            return {**result, "reason": "incomplete_local_reference"}
        candidates, extended = detected
        result[key] = candidates
        result[key + "_count"] = len(candidates)
        result[key + "_extended_count"] = extended
    result["peaks"] = _pairs(result["vv"], result["vh"])
    result["status"] = "ok"
    return result
