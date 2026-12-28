"""Predict where a tracked ship appears in a native Sentinel-1 image.

Reads annotations and navigation only, never measurements. The Doppler shift is
the frozen Phase 8D model (azimuth_motion.predict_cell). Three steps around it
differ from that phase:

- ascending passes are accepted. Phase 8D only met descending ones;
- a position is placed in the annotation grid in metres on a local plane. Plain
  interpolation in degrees bends with latitude, by tens of metres above 80 N;
- the image column comes from the satellite-to-ship distance at sea level. The
  grid carries terrain heights, so near mountains it can misplace a ship by
  hundreds of metres, and over sea it ignores the height of the sea surface.
"""

import math
import xml.etree.ElementTree as ET
from bisect import bisect_right
from datetime import datetime, timedelta
from itertools import pairwise, product
from typing import Any

import numpy as np

from agents.ais_validation import utc_string
from agents.artifacts import digest
from agents.azimuth_motion import _C, Cell, _interpolate, ecef, predict_cell
from agents.hh_hv_native import _element, _text
from agents.m184_motion import _document
from agents.mastertrack import position
from agents.navigation_timing import _blend, _inverse, _time

Row = dict[str, Any]
Point = tuple[float, float]
BANDS = ("HH", "HV")
# _inverse stops at 1e-10 units. In units of 100 km that is 0.01 mm.
_UNIT_M = 100_000.0


def plane(origin: Point, points: list[Point]) -> list[Point]:
    """East and north offsets from the origin, on its WGS84 tangent plane."""
    lam, phi = map(math.radians, origin)
    east = np.array([-math.sin(lam), math.cos(lam), 0.0])
    north = np.array(
        [
            -math.sin(phi) * math.cos(lam),
            -math.sin(phi) * math.sin(lam),
            math.cos(phi),
        ]
    )
    base = ecef(*origin)
    deltas = [ecef(*p) - base for p in points]
    return [(float(d @ east) / _UNIT_M, float(d @ north) / _UNIT_M) for d in deltas]


def place(points: dict[tuple[int, int], Any], target: Point) -> tuple[Cell, Point]:
    """Find the one annotation cell that holds a position, and where in it."""
    rows, cols = (sorted({k[i] for k in points}) for i in (0, 1))
    if len(rows) * len(cols) != len(points) or min(len(rows), len(cols)) < 2:
        raise ValueError("Incomplete geolocation mesh")
    keys = list(points)
    xy = dict(
        zip(
            keys,
            plane(target, [(float(points[k][3]), float(points[k][2])) for k in keys]),
            strict=True,
        )
    )
    found: list[tuple[Cell, Point]] = []
    for (top, bottom), (left, right) in product(pairwise(rows), pairwise(cols)):
        cell = ((top, left), (top, right), (bottom, left), (bottom, right))
        corners = [xy[k] for k in cell]
        if not all(
            min(c[i] for c in corners) <= 0 <= max(c[i] for c in corners)
            for i in (0, 1)
        ):
            continue
        try:
            found.append((cell, _inverse(corners, (0.0, 0.0))))
        except ValueError:
            continue
    spots = [
        tuple(_blend([float(k[i]) for k in cell], u, v) for i in (0, 1))
        for cell, (u, v) in found
    ]
    # A point on a shared edge belongs to both cells at the same image position.
    if not found or any(math.dist(s, spots[0]) > 1e-3 for s in spots):
        raise ValueError("Missing or ambiguous image position")
    return found[0]


def orbit(root: ET.Element, t: datetime, cell: Cell) -> Row:
    """Four Earth-fixed states around t and the slant geometry of one cell."""
    info = _element(root, "generalAnnotation")
    direction = _text(info, "productInformation/pass")
    states = _element(info, "orbitList")
    if direction not in ("Ascending", "Descending") or len(states) != int(
        states.attrib["count"]
    ):
        raise ValueError("Unexpected pass or orbit count")
    times = [_time(_text(s, "time")) for s in states]
    if any(abs((b - a).total_seconds() - 10) > 0.001 for a, b in pairwise(times)):
        raise ValueError("Invalid orbital cadence")
    i = bisect_right(times, t)
    if i < 2 or i + 2 > len(states):
        raise ValueError("Missing orbit bracket")
    orbits = []
    for s in states[i - 2 : i + 2]:
        if s.tag != "orbit" or _text(s, "frame") != "Earth Fixed":
            raise ValueError("Invalid orbit frame")
        values = [
            float(_text(s, f"{kind}/{axis}"))
            for kind in ("position", "velocity")
            for axis in "xyz"
        ]
        orbits.append([_text(s, "time"), *values])
    points = {}
    for point in _element(root, "geolocationGrid/geolocationGridPointList"):
        key = int(_text(point, "line")), int(_text(point, "pixel"))
        if key in cell:
            values = [
                float(_text(point, k))
                for k in ("slantRangeTime", "incidenceAngle", "height")
            ]
            if key in points or not all(map(math.isfinite, values)):
                raise ValueError("Invalid slant grid point")
            points[key] = [*key, *values]
    if set(points) != set(cell):
        raise ValueError("Incomplete slant grid")
    return {"pass": direction, "orbits": orbits, "points": [points[k] for k in cell]}


def column(root: ET.Element, when: datetime, metres: float) -> float:
    """Image column of a slant range, with the processor's own polynomials.

    The nearest polynomial in time reproduces every annotated grid point.
    """
    spacing = float(_text(root, "imageAnnotation/imageInformation/rangePixelSpacing"))
    table = []
    for item in _element(root, "coordinateConversion/coordinateConversionList"):
        terms = [float(v) for v in _text(item, "srgrCoefficients").split()]
        table.append(
            (_time(_text(item, "azimuthTime")), float(_text(item, "sr0")), terms)
        )

    def at(t: datetime, distance: float) -> float:
        stamp, origin, terms = min(table, key=lambda c: abs(c[0] - t))
        if abs(stamp - t) > timedelta(seconds=1):
            raise ValueError("No range conversion near this time")
        return sum(c * (distance - origin) ** i for i, c in enumerate(terms)) / spacing

    for point in _element(root, "geolocationGrid/geolocationGridPointList"):
        slant = float(_text(point, "slantRangeTime")) * _C / 2
        error = at(_time(_text(point, "azimuthTime")), slant) - int(
            _text(point, "pixel")
        )
        if not abs(error) < 0.05:
            raise ValueError("Range conversion disagrees with the annotation grid")
    return at(when, metres)


def solve(doc: Row, fixes: list[Row], midpoint: str) -> tuple[Row, Cell]:
    """Iterate until the ship's position and its image line share one time."""
    track = {_time(r["time"]): r for r in fixes}
    if len(track) != len(fixes):
        raise ValueError("Duplicate navigation timestamp")
    clock = doc["timing"]
    start, stop = (_time(clock[f"product{k}LineUtcTime"]) for k in ("First", "Last"))
    dt = float(clock["azimuthTimeInterval"])
    if not 0.001 < dt < 0.002:
        raise ValueError("Invalid line interval")
    mid = t = _time(midpoint)
    for _ in range(10):
        lon, lat = position(track, t)
        cell, (u, v) = place(doc["points"], (lon, lat))
        offsets = [(_time(doc["points"][k][4]) - start).total_seconds() for k in cell]
        if any(abs(s - k[0] * dt) > dt for s, k in zip(offsets, cell, strict=True)):
            raise ValueError("Invalid grid clock")
        updated = start + timedelta(seconds=_blend(offsets, u, v))
        if abs((updated - t).total_seconds()) <= 1e-6:
            break
        t = updated
    else:
        raise ValueError("Line time did not converge")
    line, pixel = (_blend([float(k[i]) for k in cell], u, v) for i in (0, 1))
    error = (t - start).total_seconds() - line * dt
    if not start <= t <= stop or abs(error) > dt:
        raise ValueError("Invalid line time")
    return {
        "line": line,
        "pixel": pixel,
        "lon": lon,
        "lat": lat,
        "estimated_utc": utc_string(t),
        "offset_from_midpoint_s": round((t - mid).total_seconds(), 6),
        "difference_from_line_clock_ms": round(error * 1000, 4),
        "fix_count": len(fixes),
        "fixes_sha256": digest(fixes),
    }, cell


def forecast(
    hit: Row, fixes: list[Row], annotations: tuple[bytes, bytes], sea_level_m: float
) -> Row:
    """Motion-compensated native pixel and line, from HH and HV annotations."""
    roots, docs = zip(
        *(_document(xml, b, hit) for xml, b in zip(annotations, BANDS, strict=True)),
        strict=True,
    )
    doc = docs[0]
    if doc["timing"] != docs[1]["timing"] or doc["points"] != docs[1]["points"]:
        raise ValueError("Bands are not co-registered")
    timing, cell = solve(doc, fixes, hit["midpoint_utc"])
    first, second = (orbit(r, _time(timing["estimated_utc"]), cell) for r in roots)
    if first != second:
        raise ValueError("Orbit disagreement")
    prediction = predict_cell(
        first, timing, doc, fixes, cell=cell, direction=first["pass"]
    )
    when = _time(timing["estimated_utc"])
    states = np.array(
        [[(_time(o[0]) - when).total_seconds(), *o[1:]] for o in first["orbits"]]
    )
    satellite, _ = _interpolate(states, 0.0)
    ship = ecef(timing["lon"], timing["lat"], sea_level_m)
    slant = float(np.linalg.norm(satellite - ship))
    pixels = [column(root, when, slant) for root in roots]
    if pixels[0] != pixels[1]:
        raise ValueError("Range conversions disagree between bands")
    (model,) = [
        m
        for m in prediction["models"]
        if m["velocity_half_window_s"] == prediction["primary_half_window_s"]
    ]
    return {
        "timing": timing,
        "prediction": prediction,
        "pass": first["pass"],
        "orbit_sha256": digest(first),
        "sea_level_m": sea_level_m,
        "grid_pixel_error_m": round((timing["pixel"] - pixels[0]) * 10, 1),
        "target": [pixels[0], timing["line"] + model["shift_rows"]],
        "speed_m_s": model["speed_m_s"],
    }
