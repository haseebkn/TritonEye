"""Screen voyage fixes against unique Sentinel-1 catalogue slices.

The public result contains counts only. Keep the second return value private.
Footprint proximity does not establish pixel support, detection or identity.
"""

from bisect import bisect_left, bisect_right
from collections import Counter
from datetime import datetime
from typing import Any

from agents.acquisition import native_acquisition_group, product_id
from agents.ais_validation import parse_utc, utc_string
from agents.public_tracks import Fix
from agents.track_geometry import (
    boundary_distance_m,
    covers,
    distance_m,
    validate_geometry,
)

MAX_BRACKET_S = 12 * 60
MAX_SPEED_M_S = 15.0
FIX_TIME_ALLOWANCE_S = 60
_POLARIZATIONS = {"DV": "VV/VH", "DH": "HH/HV", "SV": "single", "SH": "single"}
_CANDIDATES = ("interior", "uncertain_edge", "possible_edge")
_EXCLUSIONS = ("no_bracket", "gap", "speed", "outside_region", "outside_footprint")


def _estimate(
    fixes: list[Fix], times: list[datetime], start: datetime, end: datetime
) -> dict[str, Any] | str:
    """Require continuous, plausible support across the entire radar interval."""
    first = bisect_right(times, start) - 1
    last = bisect_left(times, end)
    if first < 0 or last == len(times):
        return "no_bracket"
    for index in range(first, last):
        a, b = fixes[index], fixes[index + 1]
        seconds = (b.time - a.time).total_seconds()
        if seconds > MAX_BRACKET_S:
            return "gap"
        if distance_m(a.lon, a.lat, b.lon, b.lat) > MAX_SPEED_M_S * seconds:
            return "speed"

    midpoint = start + (end - start) / 2
    right = bisect_left(times, midpoint)
    after = fixes[right]
    before = after if after.time == midpoint else fixes[right - 1]
    bracket = (after.time - before.time).total_seconds()
    elapsed = (midpoint - before.time).total_seconds()
    fraction = elapsed / bracket if bracket else 0.0
    lon = before.lon + fraction * (after.lon - before.lon)
    lat = before.lat + fraction * (after.lat - before.lat)
    nearest = before if fraction <= 0.5 else after
    offset = abs((midpoint - nearest.time).total_seconds())
    # Bound travel from the nearest known fix to either end of the slice.
    # A full minute accounts for publisher timestamp precision. Translate
    # this radius from the observed fix to the interpolated point.
    travel_s = offset + (end - start).total_seconds() / 2 + FIX_TIME_ALLOWANCE_S
    displacement_m = distance_m(nearest.lon, nearest.lat, lon, lat)
    return {
        "midpoint_utc": utc_string(midpoint),
        "lon": lon,
        "lat": lat,
        "bracket_seconds": bracket,
        "movement_buffer_m": MAX_SPEED_M_S * travel_s + displacement_m,
    }


def _summary(outcomes: list[tuple[str, str]]) -> dict[str, Any]:
    """Count slices by outcome and deduplicate datatakes across outcomes."""
    counts = Counter(status for _, status in outcomes)
    return {
        "slices": len(outcomes),
        "datatakes": len({group for group, _ in outcomes}),
        "candidate_slices": sum(counts[key] for key in _CANDIDATES),
        "candidate_datatakes": len(
            {group for group, status in outcomes if status in _CANDIDATES}
        ),
        **{key: counts[key] for key in _CANDIDATES},
        "excluded": {key: counts[key] for key in _EXCLUSIONS},
    }


def screen(
    fixes: list[Fix], products: list[dict[str, Any]], area: dict[str, Any]
) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Screen one ordered voyage and pre-deduplicated CDSE product records.

    Interior and uncertain_edge have their midpoint in the footprint.
    possible_edge is outside, within the movement allowance. All three
    require the estimated point itself to fall inside the study area.
    """
    validate_geometry(area)
    times: list[datetime] = []
    for fix in fixes:
        if fix.time.utcoffset() is None or (times and fix.time <= times[-1]):
            raise ValueError("Navigation timestamps must be aware and increasing")
        times.append(fix.time)

    candidates: list[dict[str, Any]] = []
    outcomes: dict[str, list[tuple[str, str]]] = {
        pol: [] for pol in dict.fromkeys(_POLARIZATIONS.values())
    }
    for product in products:
        name = product.get("Name")
        if not isinstance(name, str) or not (group := native_acquisition_group(name)):
            raise ValueError("Missing native Sentinel-1 acquisition group")
        pol = _POLARIZATIONS.get(name.split("_")[3][-2:])
        if not pol:
            raise ValueError("Unknown Sentinel-1 polarization")
        uid = product_id(product.get("Id", ""))
        dates = product.get("ContentDate")
        if not isinstance(dates, dict):
            raise ValueError("Missing acquisition interval")
        start, end = parse_utc(dates.get("Start")), parse_utc(dates.get("End"))
        if not start or not end or start >= end:
            raise ValueError("Invalid acquisition interval")
        footprint = product.get("GeoFootprint")
        if not isinstance(footprint, dict):
            raise ValueError("Missing catalogue footprint")
        validate_geometry(footprint)
        point = _estimate(fixes, times, start, end)
        if isinstance(point, str):
            status = point
        elif not covers(area, point["lon"], point["lat"]):
            status = "outside_region"
        else:
            lon, lat = point["lon"], point["lat"]
            distance = boundary_distance_m(footprint, lon, lat)
            near = distance <= point["movement_buffer_m"]
            if covers(footprint, lon, lat):
                status = "uncertain_edge" if near else "interior"
            else:
                status = "possible_edge" if near else "outside_footprint"
            if status in _CANDIDATES:
                candidates.append(
                    {
                        "product_id": uid,
                        "product_name": name,
                        "acquisition_group": group,
                        "polarization": pol,
                        "classification": status,
                        "start_utc": utc_string(start),
                        "end_utc": utc_string(end),
                        "boundary_distance_m": distance,
                        **point,
                    }
                )
        outcomes[pol].append((group, status))
    summary = _summary([row for rows in outcomes.values() for row in rows])
    summary["by_polarization"] = {pol: _summary(rows) for pol, rows in outcomes.items()}
    return summary, candidates
