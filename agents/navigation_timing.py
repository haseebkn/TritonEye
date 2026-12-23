"""Estimate a moving ship's nominal Sentinel-1 line time from public metadata.

This deliberately does not open measurements. A grid time is not the time or
location of a verified radar return. Doppler displacement is not corrected.
"""

import json
import math
from bisect import bisect_right
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import digest
from agents.mastertrack import position
from agents.public_cache import read_metadata
from agents.track_geometry import distance_m

# Hash over the browser-rendered fields, not the original XML bytes.
EXTRACT = "367f60d90773edbccda3dd0f27fe401b010ef979bcdcef717b36e5f6a476286e"
_ROOT = "https://sentinel-s1-l1c.s3.eu-central-1.amazonaws.com/GRD/2023/12/24/IW/DV/"
_Row = dict[str, Any]
_Point = tuple[float, float]


def _time(value: str) -> datetime:
    parsed = parse_utc(value, allow_naive=True)  # Annotation fields are UTC.
    if parsed is None:
        raise ValueError("Invalid annotation time")
    return parsed


def _blend(corners: list[float], u: float, v: float) -> float:
    a, b, c, d = corners
    return (1 - v) * ((1 - u) * a + u * b) + v * ((1 - u) * c + u * d)


def _inverse(cell: list[_Point], target: _Point) -> _Point:
    """Bilinear inverse on one small, ordered regional grid cell."""
    x = [p[0] for p in cell]
    y = [p[1] for p in cell]
    u = v = 0.5
    for _ in range(12):
        dx, dy = _blend(x, u, v) - target[0], _blend(y, u, v) - target[1]
        ax, ay = (_blend(q, 1, v) - _blend(q, 0, v) for q in (x, y))
        bx, by = (_blend(q, u, 1) - _blend(q, u, 0) for q in (x, y))
        determinant = ax * by - ay * bx
        if abs(determinant) < 1e-12:
            raise ValueError("Degenerate annotation cell")
        if max(abs(dx), abs(dy)) < 1e-10:
            if 0 <= u <= 1 and 0 <= v <= 1:
                return u, v
            break
        u -= (dx * by - dy * bx) / determinant
        v -= (dy * ax - dx * ay) / determinant
    raise ValueError("Cannot locate position inside the annotation cell")


def _validate(candidate: _Row, doc: _Row) -> tuple[datetime, float]:
    name = candidate["product_name"].split("_")
    start = _time(candidate["start_utc"])
    stop = _time(candidate["end_utc"])
    for header, pol in zip(doc["headers"], ("VV", "VH"), strict=True):
        if (
            candidate["polarization"] != "VV/VH"
            or header["polarisation"] != pol
            or header["missionId"] != name[0]
            or header["productType"] != "GRD"
            or header["mode"] != "IW"
            or int(header["absoluteOrbitNumber"]) != int(name[6])
            or int(header["missionDataTakeId"]) != int(name[7], 16)
            or _time(header["startTime"]) != start
            or _time(header["stopTime"]) != stop
        ):
            raise ValueError("Annotation and selected scene disagree")
    timing = doc["timing"]
    interval = float(timing["azimuthTimeInterval"])
    height = int(timing["numberOfLines"])
    width = int(timing["numberOfSamples"])
    if (
        _time(timing["productFirstLineUtcTime"]) != start
        or _time(timing["productLastLineUtcTime"]) != stop
        or not 0 < interval < 1
        or abs(interval * (height - 1) - (stop - start).total_seconds()) > 2e-6
        or len(doc["points"]) != 16
    ):
        raise ValueError("Inconsistent native timing")
    for line, pixel, lat, lon, stamp in doc["points"]:
        if (
            not 0 <= int(line) < height
            or not 0 <= int(pixel) < width
            or not -90 <= float(lat) <= 90
            or not -180 <= float(lon) <= 180
            or abs((_time(stamp) - start).total_seconds() - interval * int(line))
            > interval
        ):
            raise ValueError("Invalid geolocation point or clock")
    return start, interval


def return_clock(doc: _Row, timing: _Row, col: int, row: int) -> _Row:
    """Check a measured peak's nominal line clock against grid azimuth times.

    This post-screen diagnostic never changes the search centre or selects a
    peak. The grid and the first-line clock come from the same instrument.
    """
    points = doc["points"]
    info = doc["timing"]
    start = _time(info["productFirstLineUtcTime"])
    interval = float(info["azimuthTimeInterval"])
    cols = [int(p[1]) for p in points[:4]]
    rows = [int(p[0]) for p in points[::4]]
    if not (cols[0] <= col <= cols[-1] and rows[0] <= row <= rows[-1]):
        raise ValueError("Peak outside the annotation grid")
    i = min(bisect_right(cols, col) - 1, 2)
    j = min(bisect_right(rows, row) - 1, 2)
    u = (col - cols[i]) / (cols[i + 1] - cols[i])
    v = (row - rows[j]) / (rows[j + 1] - rows[j])
    cell = [points[j * 4 + i + d] for d in (0, 1, 4, 5)]
    offset = _blend([(_time(p[4]) - start).total_seconds() for p in cell], u, v)
    error = offset - row * interval
    if not abs(error) <= interval:
        raise ValueError("Peak time fails line-clock check")
    stamp = start + timedelta(seconds=offset)
    return {
        "nominal_line_utc": utc_string(start + timedelta(seconds=row * interval)),
        "grid_utc": utc_string(stamp),
        "grid_minus_line_ms": round(error * 1000, 3),
        "grid_minus_navigation_ms": round(
            (stamp - _time(timing["estimated_utc"])).total_seconds() * 1000, 3
        ),
    }


def estimate(path: Path, candidate: _Row, window: _Row) -> _Row:
    """Solve for the point where navigation time agrees with grid azimuth time."""
    doc = json.loads(read_metadata(path))
    if digest(doc) != EXTRACT or window["product_id"] != candidate["product_id"]:
        raise ValueError("Unrecognized timing extract or candidate")
    start, interval = _validate(candidate, doc)
    if window["status"] != "direct_navigation":
        return {"status": "insufficient_navigation", "extract_sha256": EXTRACT}
    fixes = {_time(f["time"]): f for f in window["fixes"]}
    # The four central points in row-major order enclose this candidate.
    # The outer ring provides additional independent clock checks.
    points = [doc["points"][i] for i in (5, 6, 9, 10)]
    cell = [(float(p[3]), float(p[2])) for p in points]
    offsets = [(_time(p[4]) - start).total_seconds() for p in points]
    mid = _time(candidate["midpoint_utc"])
    t = mid
    for _ in range(8):
        xy = position(fixes, t)
        u, v = _inverse(cell, xy)
        predicted = start + timedelta(seconds=_blend(offsets, u, v))
        if abs((predicted - t).total_seconds()) <= 1e-6:
            break
        t = predicted
    else:
        raise ValueError("Navigation and annotation time did not converge")
    line = _blend([float(p[0]) for p in points], u, v)
    pixel = _blend([float(p[1]) for p in points], u, v)
    delta = (t - start).total_seconds() - line * interval
    if abs(delta) > interval or not start <= t <= _time(candidate["end_utc"]):
        raise ValueError("Estimated azimuth time fails line-clock check")
    if not math.isfinite(pixel):
        raise ValueError("Invalid grid position")
    base = _ROOT + candidate["product_name"].removesuffix(".SAFE") + "/annotation/"
    return {
        "status": "estimated_from_annotations",
        "extract_sha256": EXTRACT,
        "annotation_urls": [base + f"iw-{pol}.xml" for pol in ("vv", "vh")],
        "line": line,
        "pixel": pixel,
        "lon": xy[0],
        "lat": xy[1],
        "estimated_utc": utc_string(t),
        "offset_from_midpoint_s": round((t - mid).total_seconds(), 3),
        "movement_from_midpoint_m": round(distance_m(*position(fixes, mid), *xy), 1),
        "difference_from_line_clock_ms": round(delta * 1000, 3),
    }
