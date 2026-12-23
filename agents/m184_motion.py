"""Estimate the M184 navigation position and Doppler shift without reading pixels.

Preflight requires only the two original annotation XMLs, the inventory and
the one-second public track. The same prediction is replayed against the
metadata of the calibrated crop before any radar association.
"""

import hashlib
import math
import xml.etree.ElementTree as ET
from bisect import bisect_right
from datetime import datetime, timedelta
from itertools import islice, pairwise
from typing import Any
from zipfile import ZipFile

from agents import navigation_intake as intake
from agents.ais_validation import utc_string as utc_string
from agents.artifacts import digest
from agents.azimuth_motion import Cell
from agents.azimuth_motion import predict_cell as predict_cell
from agents.expansion_tracks import _HEADER, TRACKS, _member, ensure_track
from agents.hh_hv_native import _element, _text
from agents.mastertrack import bracket, position
from agents.navigation_annotation import _FIELDS, _TIMING
from agents.navigation_annotation import _HEADER as FIELDS
from agents.navigation_timing import _blend, _inverse
from agents.navigation_timing import _time as _time
from agents.public_cache import read_metadata
from agents.track_geometry import distance_m as distance_m

Row = dict[str, Any]
_SITE = "M184"
_STEP = timedelta(seconds=1)


def _fixes(hit: Row) -> list[Row]:
    """Keep original source flags, including ten seconds beyond each endpoint."""
    times = bracket(hit)
    start = times[0] - 10 * _STEP
    count = len(times) + 20
    index = (start - _time(TRACKS[_SITE].first_utc)) // _STEP
    if index < 0:
        raise ValueError("Acquisition precedes track")
    rows: list[Row] = []
    # The hash of the entire archive is verified before seeking the time range.
    with ZipFile(ensure_track(_SITE)) as archive:
        with archive.open(_member(archive, _SITE)) as stream:
            if stream.readline(128).rstrip(b"\r\n") != _HEADER:
                raise ValueError("Invalid track header")
            for i, raw in enumerate(islice(stream, index, index + count)):
                stamp, y, x, flag = raw.decode("ascii").rstrip("\r\n").split("\t")
                t = start + i * _STEP
                if _time(stamp) != t or flag != "1":
                    raise ValueError("Incomplete primary M184 navigation")
                rows.append(
                    {
                        "time": utc_string(t),
                        "lon": float(x),
                        "lat": float(y),
                        "flag": flag,
                    }
                )
    if len(rows) != count or any(
        distance_m(a["lon"], a["lat"], b["lon"], b["lat"]) > 15
        for a, b in pairwise(rows)
    ):
        raise ValueError("Missing or discontinuous M184 fixes")
    return rows


def _solve(refined: Row, doc: Row, rows: list[Row]) -> Row:
    """Solve the clock/position fixed point inside the central grid cell."""
    fixes = {_time(r["time"]): r for r in rows}
    mid = _time(refined["midpoint_utc"])
    if (
        len(fixes) != len(rows)
        or distance_m(*position(fixes, mid), refined["lon"], refined["lat"]) > 0.01
    ):
        raise ValueError("Pinned navigation midpoint mismatch")
    clock = doc["timing"]
    start, stop = (_time(clock[f"product{k}LineUtcTime"]) for k in ("First", "Last"))
    dt = float(clock["azimuthTimeInterval"])
    points = [doc["points"][j] for j in (5, 6, 9, 10)]
    corners = [(float(p[3]), float(p[2])) for p in points]
    offsets = [(_time(p[4]) - start).total_seconds() for p in points]
    if not 0.001 < dt < 0.002 or any(
        abs(s - float(p[0]) * dt) > dt for s, p in zip(offsets, points, strict=True)
    ):
        raise ValueError("Invalid grid clock")
    t = mid
    for _ in range(8):
        xy = position(fixes, t)
        u, v = _inverse(corners, xy)
        updated = start + timedelta(seconds=_blend(offsets, u, v))
        if abs((updated - t).total_seconds()) <= 1e-6:
            break
        t = updated
    else:
        raise ValueError("M184 time did not converge")
    y, x = (_blend([float(p[k]) for p in points], u, v) for k in (0, 1))
    error = (t - start).total_seconds() - y * dt
    if not start <= t <= stop or abs(error) > dt:
        raise ValueError("Invalid line time")
    return {
        "status": "estimated_from_annotations",
        "line": y,
        "pixel": x,
        "lon": xy[0],
        "lat": xy[1],
        "estimated_utc": utc_string(t),
        "offset_from_midpoint_s": round((t - mid).total_seconds(), 6),
        "difference_from_line_clock_ms": round(error * 1000, 4),
        "track_sha256": TRACKS[_SITE].sha256,
        "fix_count": len(rows),
        "fixes_sha256": digest(rows),
    }


def _orbit(root: ET.Element, t: datetime, cell: Cell) -> Row:
    """Select four Earth-fixed states and slant geometry from the actual local cell."""
    info = _element(root, "generalAnnotation")
    direction = _text(info, "productInformation/pass")
    states = _element(info, "orbitList")
    if direction != "Descending" or len(states) != int(states.attrib["count"]):
        raise ValueError("Unexpected M184 pass or orbit count")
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


def _document(body: bytes, band: str, hit: Row) -> tuple[ET.Element, Row]:
    if b"<!DOCTYPE" in body.upper():
        raise ValueError("Unexpected XML document type")
    root = ET.fromstring(body.decode("utf-8-sig"))
    header = {k: _text(root, f"adsHeader/{k}") for k in FIELDS}
    clock = {k: _text(root, f"imageAnnotation/imageInformation/{k}") for k in _TIMING}
    name = hit["product_name"].split("_")
    if (
        root.tag != "product"
        or header["polarisation"] != band
        or header["missionId"] != name[0]
        or header["mode"] != "IW"
        or header["productType"] != "GRD"
        or int(header["absoluteOrbitNumber"]) != int(name[6])
        or int(header["missionDataTakeId"]) != int(name[7], 16)
    ):
        raise ValueError("Annotation identity mismatch")
    for key, source, endpoint in (
        ("First", "start", "startTime"),
        ("Last", "end", "stopTime"),
    ):
        stamp = _time(clock[f"product{key}LineUtcTime"])
        if (
            stamp != _time(header[endpoint])
            or abs((stamp - _time(hit[f"{source}_utc"])).total_seconds()) >= 0.001
        ):
            raise ValueError("Annotation clock mismatch")
    grid = _element(root, "geolocationGrid/geolocationGridPointList")
    points = {
        (int(_text(p, "line")), int(_text(p, "pixel"))): [_text(p, k) for k in _FIELDS]
        for p in grid
    }
    if len(points) != len(grid) or len(grid) != int(grid.attrib["count"]):
        raise ValueError("Incomplete annotation grid")
    return root, {"header": header, "timing": clock, "points": points}


def preflight(private: Row | None = None) -> tuple[Row, Row]:
    """Compute an amplitude-blind M184 prediction from the pinned public metadata."""
    prefix, inventory = intake._manifest(_SITE)
    chosen = intake._selection(_SITE, prefix)
    hit = chosen["candidate"]
    hashes = {}
    roots = []
    docs = []
    for band in ("HH", "HV"):
        key = f"annotation/iw-{band.lower()}.xml"
        body = read_metadata(intake._target(intake.OUTPUT / _SITE, key))
        item = inventory[key]
        if (
            len(body) != item.size
            or hashlib.md5(body, usedforsecurity=False).hexdigest() != item.etag
        ):
            raise ValueError("M184 annotation disagrees with archive")
        hashes[key] = hashlib.sha256(body).hexdigest()
        root, fields = _document(body, band, hit)
        roots.append(root)
        docs.append(fields)
    doc, x, y = intake._locate(docs[0], docs[1], hit)
    if private is not None and (
        private["prefix"] != prefix
        or any(private[k] != value for k, value in chosen.items())
        or private["annotation"] != doc
        or private["window"]
        != [math.floor(x + 0.5) - 256, math.floor(y + 0.5) - 256, 512, 512]
        or any(private["source_sha256"][k] != v for k, v in hashes.items())
    ):
        raise ValueError("M184 intake mismatch")
    return forecast(chosen, roots, doc, hashes)


def forecast(
    chosen: Row, roots: list[ET.Element], doc: Row, hashes: dict[str, str]
) -> tuple[Row, Row]:
    """Apply the same line-time and motion calculation to a checked M184 pair."""
    fixes = _fixes(chosen["candidate"])
    timing = _solve(chosen["refined"], doc, fixes)
    cell = tuple(
        (int(p[0]), int(p[1]))
        for i, p in enumerate(doc["points"])
        if i in (5, 6, 9, 10)
    )
    first, second = (_orbit(r, _time(timing["estimated_utc"]), cell) for r in roots)
    if digest(first) != digest(second):
        raise ValueError("M184 orbit annotations disagree")
    timing.update(orbit_sha256=digest(first), annotation_sha256=hashes)
    prediction = predict_cell(
        first, timing, doc, fixes, cell=cell, direction="Descending"
    )
    return timing, prediction


def estimate(private: Row) -> tuple[Row, Row]:
    """Reproduce the amplitude-blind prediction for a specific M184 intake result."""
    return preflight(private)
