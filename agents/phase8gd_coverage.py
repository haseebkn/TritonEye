"""Processing support on the unchanged Phase 8G-B footprints.

Inputs are validity masks and native geolocation metadata. Each visit contributes
its mapped water once, even where no valid dual-band background is available.
"""

from __future__ import annotations

import math
from collections import defaultdict
from functools import cache
from typing import Any

import numpy as np
from shapely import STRtree, build_area, union_all
from shapely.geometry import MultiLineString
from shapely.geometry.base import BaseGeometry

from agents import phase8gb
from agents.hh_hv_shoreline import locate
from agents.phase8gc_halo import RADIUS, READ, SIDE, Mask, supported

Row = dict[str, Any]
TARGET = 0.90


def _gaps(xml: bytes, window: list[int], missing: Mask) -> BaseGeometry:
    """Map the shared edges of unsupported cells, including islands and holes."""
    x, y = window[:2]

    @cache
    def corner(col: int, row: int) -> tuple[float, float]:
        # Same half-pixel convention as the full Phase 8G-B footprint.
        samples = [
            locate(xml, y + row + j, x + col + i) for i in (-1, 0) for j in (-1, 0)
        ]
        lon, lat = zip(*samples, strict=True)
        return sum(lon) / 4, sum(lat) / 4

    edges = []
    for axis in (0, 1):
        changes = np.diff(missing, axis=axis, prepend=False, append=False)
        for r, c in zip(*np.nonzero(changes), strict=True):
            i, j = int(c), int(r)
            edges.append((corner(i, j), corner(i + 1 - axis, j + axis)))
    area = build_area(MultiLineString(edges))
    if area.is_empty or not area.is_valid:
        raise ValueError("Invalid mapped support gaps")
    return area


def _water(
    xml: bytes, window: list[int], coverage: Mask, land: STRtree
) -> tuple[float, float, float]:
    outer, inner = (phase8gb._grid_polygon(xml, window, k) for k in (0, RADIUS))
    if not outer.contains(inner):
        raise ValueError("Core outside evaluation area")
    mask = union_all(land.geometries.take(land.query(outer)))
    full, core = outer.difference(mask), inner.difference(mask)
    total = phase8gb._area(full)
    if not total > 0:
        raise ValueError("No mapped water in evaluation area")
    if not coverage.any():
        return total, 0.0, 0.0
    # Inside the original core every required sample is inside the original
    # 512x512 crop. Extra context can only change support outside that core.
    interior = coverage[RADIUS:-RADIUS, RADIUS:-RADIUS]
    if coverage.all():
        return total, phase8gb._area(core), total
    if interior.all() and coverage.sum() == interior.size:
        original = phase8gb._area(core)
        return total, original, original
    missing = _gaps(xml, window, ~coverage)
    if not interior.any():
        original = 0.0
    elif interior.all():
        original = phase8gb._area(core)
    else:
        original = phase8gb._area(core.difference(missing))
    expanded = phase8gb._area(full.difference(missing))
    if coverage.sum() == interior.sum():
        expanded = original
    if not 0 <= original <= expanded <= total:
        raise ValueError("Inconsistent mapped water support")
    return total, original, expanded


def _summary(values: list[tuple[float, float, float]]) -> Row:
    water, old, new = map(math.fsum, zip(*values, strict=True))
    return dict(
        windows=len(values),
        water_km2=round(water / 1e6, 4),
        original_supported_water_km2=round(old / 1e6, 4),
        original_fraction=round(old / water, 6),
        supported_water_km2=round(new / 1e6, 4),
        fraction=round(new / water, 6),
        meets_processing_target=new / water >= TARGET,
    )


def measure(rows: list[Row], land: STRtree) -> Row:
    """Compare original and expanded support, weighting strata by water area.

    'estimated_water' mirrors the Phase 8G-B strata. Each entry includes the
    fixed water_km2, original and expanded supported_water_km2 and fractions.
    Apply the target to unrounded fractions in every represented stratum.
    """
    if not rows:
        raise ValueError("Missing evaluation windows")
    stats: dict[str, list[tuple[float, float, float]]] = defaultdict(list)
    seen = set()
    valid_pixels = valid_context = original = expanded = 0
    for row in rows:
        region, epoch, regime = row["region"], row["epoch"], row["regime"]
        group, window = row["acquisition_group"], row["window"]
        if (
            region not in ("Newfoundland", "Labrador")
            or epoch not in ("winter", "summer")
            or regime not in ("offshore", "coastal")
            or not isinstance(group, str)
            or not group.strip()
            or len(window) != 4
            or any(type(n) is not int for n in window)
            or min(window[:2]) < RADIUS
            or list(window[2:]) != [SIDE, SIDE]
        ):
            raise ValueError("Unexpected stratum or evaluation window")
        key = group, tuple(window)
        if key in seen:
            raise ValueError("Repeated acquisition window")
        seen.add(key)
        valid: Mask = row["valid"]
        coverage = supported(valid)
        both = np.asarray(valid.all(axis=0), dtype=np.bool_)
        valid_pixels += int(both[RADIUS:-RADIUS, RADIUS:-RADIUS].sum())
        valid_context += int(both.sum())
        original += int(coverage[RADIUS:-RADIUS, RADIUS:-RADIUS].sum())
        expanded += int(coverage.sum())
        areas = _water(row["xml"], window, coverage, land)
        for label in ("overall", region, epoch, regime, f"{region} {epoch} {regime}"):
            stats[label].append(areas)
    strata = {label: _summary(values) for label, values in stats.items()}
    return dict(
        windows=len(rows),
        acquisitions=len({r["acquisition_group"] for r in rows}),
        evaluation_pixels=len(rows) * SIDE**2,
        valid_dual_band_pixels=valid_pixels,
        context_pixels=len(rows) * READ**2,
        valid_context_pixels=valid_context,
        original_supported_pixels=original,
        supported_pixels=expanded,
        estimated_water=strata,
        processing_target=TARGET,
        all_strata_meet_processing_target=all(
            s["meets_processing_target"] for s in strata.values()
        ),
        independently_measured_water_km2=0,
        regional_scoring=False,
    )
