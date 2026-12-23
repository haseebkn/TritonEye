"""Advisory proximity to nominal aids for HH/HV research candidates.

Stress-test the frozen 20 m rule with one native sample of geolocation
uncertainty plus two additional samples of possible mooring displacement
for buoys. These are sensitivity scenarios, not calibrated error bounds.
Preserve every original route, even for a possible aid in open water.
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Sequence
from typing import Any

from agents import hh_hv_aids as aids
from agents import hh_hv_shoreline
from agents import hh_hv_trial_comparison as comparison
from agents.artifacts import digest

coast = hh_hv_shoreline

Row = dict[str, Any]
GEOLOCATION_M = 10.0
BUOY_SWING_M = 20.0


def policy(
    geolocation_m: float = GEOLOCATION_M, buoy_swing_m: float = BUOY_SWING_M
) -> Row:
    """Add possible offsets in the same direction, without assuming independence."""
    for value in (geolocation_m, buoy_swing_m):
        if (
            isinstance(value, bool)
            or not isinstance(value, (int, float))
            or not math.isfinite(value)
            or value < 0
        ):
            raise ValueError("Expected finite non-negative uncertainty in metres")
    if not math.isfinite(geolocation_m + buoy_swing_m):
        raise ValueError("Non-finite combined uncertainty")
    return {
        "inventory_sha256": aids.AID_SHA256,
        "frozen_radius_m": aids.RADIUS_M,
        "geolocation_m": geolocation_m,
        "buoy_swing_m": buoy_swing_m,
        "advisory_only": True,
        "historical_position_verified": False,
    }


def _check(lon: float, lat: float, settings: Row) -> tuple[Row, Row]:
    frozen = aids.screen(lon, lat)
    matches = []
    for aid in aids._inventory():
        allowance = settings["geolocation_m"]
        if aid.kind == "buoy":
            allowance += settings["buoy_swing_m"]
        radius = aids.RADIUS_M + allowance
        distance = aids._distance(lon, lat, aid)
        if distance <= radius:
            matches.append(
                (
                    distance,
                    {
                        "id": aid.id,
                        "kind": aid.kind,
                        "schedule": aid.schedule,
                        "distance_m": round(distance, 1),
                        "radius_m": radius,
                        "within_20m": distance <= aids.RADIUS_M,
                        "minimum_distance_m": round(max(0.0, distance - allowance), 1),
                    },
                )
            )
    matches.sort(key=lambda pair: (pair[0], pair[1]["id"]))
    closest = matches[0][1] if matches else {}
    advisory = bool(matches) and not frozen["nearby"]
    status = "within_20m" if frozen["nearby"] else "advisory" if advisory else "none"
    return frozen, {
        "status": status,
        "nearby": frozen["nearby"],
        "advisory": advisory,
        "id": closest.get("id"),
        "kind": closest.get("kind"),
        "schedule": closest.get("schedule"),
        "distance_m": closest.get("distance_m"),
        "matches": [item for _, item in matches],
    }


def screen(
    lon: float,
    lat: float,
    *,
    geolocation_m: float = GEOLOCATION_M,
    buoy_swing_m: float = BUOY_SWING_M,
) -> Row:
    """Check one native peak. An advisory only flags an additional possibility."""
    return _check(lon, lat, policy(geolocation_m, buoy_swing_m))[1]


def assess(
    peaks: Sequence[Row],
    points: Iterable[coast.Point],
    *,
    geolocation_m: float = GEOLOCATION_M,
    buoy_swing_m: float = BUOY_SWING_M,
) -> Row:
    """Return a parallel audit and a list of advisory indices, never reroute peaks."""
    settings = policy(geolocation_m, buoy_swing_m)
    checks = []
    for i, (peak, (lon, lat)) in enumerate(zip(peaks, points, strict=True)):
        frozen, result = _check(lon, lat, settings)
        route = peak["route"]
        if (
            digest(peak["aid"]) != digest(frozen)
            or route not in comparison.ROUTES
            or (
                route != "fixed_infrastructure"
                and (route == "navigation_aid") != frozen["nearby"]
            )
        ):
            raise ValueError("Inconsistent frozen navigation aid screen or route")
        checks.append({"source_index": i, "route": route, **result})
    extra = [r for r in checks if r["advisory"]]
    return {
        "policy": settings,
        "summary": {
            "candidates": len(checks),
            "within_20m": sum(r["nearby"] for r in checks),
            "advisory": len(extra),
            "advisory_by_route": dict(Counter(r["route"] for r in extra)),
            "advisory_by_kind": dict(Counter(r["kind"] for r in extra)),
            "multiple_markers": sum(len(r["matches"]) > 1 for r in checks),
            "no_match": sum(not r["matches"] for r in checks),
        },
        "checks": checks,
        "advisory_indices": [r["source_index"] for r in extra],
    }


def for_window(
    peaks: Sequence[Row],
    annotation: bytes,
    x0: int,
    y0: int,
    *,
    geolocation_m: float = GEOLOCATION_M,
    buoy_swing_m: float = BUOY_SWING_M,
) -> Row:
    """Project the native peaks from their original crop, without temporal shifts."""
    from agents.hh_hv_metrics import _point

    if any(type(v) is not int or v < 0 for v in (x0, y0)):
        raise ValueError("Invalid crop origin")
    pixels = (_point(p["peak_pixel_xy"]) for p in peaks)
    return assess(
        peaks,
        (coast.locate(annotation, y0 + y, x0 + x) for x, y in pixels),
        geolocation_m=geolocation_m,
        buoy_swing_m=buoy_swing_m,
    )
