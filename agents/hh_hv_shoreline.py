"""Offline shoreline screening of native HH/HV candidate peaks in Newfoundland.

Apply the existing coastal research policy to a conservative map clearance.
Keep all original components, including those withheld from open-water review.
"""

import argparse
import hashlib
import json
import math
import mmap
import struct
import sys
import xml.etree.ElementTree as ET
from bisect import bisect_right
from collections import Counter
from functools import lru_cache
from itertools import groupby
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_development as dev
from agents import navigation_water as water
from agents.artifacts import REPO_ROOT, digest
from agents.coastal_policy import POLICY_VERSION, annotations
from agents.hh_hv_native import _element, _text
from agents.infrastructure import EXCLUSION_RADIUS_M, INSTALLATIONS
from agents.navigation_timing import _blend
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json
from agents.track_geometry import covers

Point = tuple[float, float]
Row = dict[str, Any]
Array = np.ndarray[Any, Any]
OUTPUT = ROOT / "hh_shoreline"
DEVELOPMENT = "0147f1f621d9c87e7e5beec196353cf58f0bf6963edd976730aef69e91456de4"
_CAP_M = 500
_MARGIN = 0.02


@lru_cache(maxsize=2)
def _grid(raw: bytes) -> tuple[list[int], list[int], dict[tuple[int, int], Point]]:
    if not 0 < len(raw) <= 8 * 1024**2 or b"\x00" in raw or b"<!DOCTYPE" in raw:
        raise ValueError("Unsafe native annotation")
    doc = ET.fromstring(raw.decode("utf-8-sig"))
    grid = _element(doc, "geolocationGrid/geolocationGridPointList")
    info = _element(doc, "imageAnnotation/imageInformation")
    if (
        doc.tag != "product"
        or not 4 <= len(grid) <= 4096
        or grid.get("count") != str(len(grid))
    ):
        raise ValueError("Invalid geolocation grid")
    points: dict[tuple[int, int], Point] = {}
    for p in grid:
        k = (int(_text(p, "line")), int(_text(p, "pixel")))
        x, y = float(_text(p, "longitude")), float(_text(p, "latitude"))
        if (
            p.tag != "geolocationGridPoint"
            or k in points
            or not (-180 <= x <= 180 and -90 <= y <= 90)
        ):
            raise ValueError("Invalid geolocation tie point")
        points[k] = x, y
    rows, cols = sorted({r for r, c in points}), sorted({c for r, c in points})
    if (
        min(len(rows), len(cols)) < 2
        or len(rows) * len(cols) != len(points)
        or rows[0] != 0
        or cols[0] != 0
        or rows[-1] != int(_text(info, "numberOfLines")) - 1
        or cols[-1] != int(_text(info, "numberOfSamples")) - 1
    ):
        raise ValueError("Incomplete native geolocation grid")
    return rows, cols, points


def locate(annotation: bytes, row: int, col: int) -> Point:
    """Return lon,lat at a full-image zero-based native sample. No extrapolation."""
    rows, cols, points = _grid(annotation)

    def span(axis: list[int], value: int) -> tuple[int, int, float]:
        if type(value) is not int or not 0 <= value <= axis[-1]:
            raise ValueError("Invalid native sample")
        i = min(bisect_right(axis, value), len(axis) - 1)
        a, b = axis[i - 1 : i + 1]
        return a, b, (value - a) / (b - a)

    top, bottom, v = span(rows, row)
    left, right, u = span(cols, col)
    cell = [points[r, c] for r in (top, bottom) for c in (left, right)]
    x, y = [p[0] for p in cell], [p[1] for p in cell]
    if max(x) - min(x) > 1 or max(y) - min(y) > 1:
        raise ValueError("Unexpected geographic discontinuity")
    # A folded or degenerate cell fails the orientation test at its corners.
    cross = []
    for a, b, c, d in ((0, 1, 0, 2), (0, 1, 1, 3), (2, 3, 0, 2), (2, 3, 1, 3)):
        cross.append((x[b] - x[a]) * (y[d] - y[c]) - (y[b] - y[a]) * (x[d] - x[c]))
    if min(cross) <= 1e-14 and max(cross) >= -1e-14:
        raise ValueError("Folded or degenerate geolocation cell")
    return _blend(x, u, v), _blend(y, u, v)


def _control_points() -> list[tuple[Point, str]]:
    registry = json.loads(read_metadata(water._CONTROLS / "regional_controls.json"))
    collections = []
    for entry in registry["collections"]:
        path = (water._CONTROLS / entry["path"]).resolve()
        if path.parent != water._CONTROLS or path.suffix != ".geojson":
            raise ValueError("Invalid control path")
        collections.append(json.loads(read_metadata(path)))
    if digest([registry, *collections]) != water._CONTROL_SHA:
        raise ValueError("Unrecognized shoreline controls")
    return [
        (
            (f["geometry"]["coordinates"][0], f["geometry"]["coordinates"][1]),
            f["properties"]["expected"],
        )
        for c in collections
        for f in c["features"]
    ]


def _edges(data: mmap.mmap, offset: int, parts: int, count: int) -> tuple[Array, Array]:
    """Read a complete polygon record, never connecting separate rings."""
    starts = np.frombuffer(data, dtype="<i4", count=parts, offset=offset).copy()
    ends = np.r_[starts[1:], count] - 1
    vertices = (
        np.frombuffer(data, dtype="<f8", count=2 * count, offset=offset + 4 * parts)
        .reshape(-1, 2)
        .copy()
    )
    if (
        starts[0] != 0
        or (ends - starts < 3).any()
        or not np.isfinite(vertices).all()
        or not np.array_equal(vertices[starts], vertices[ends])
    ):
        raise ValueError("Malformed land polygon rings")
    valid = np.ones(count, dtype=bool)
    valid[ends] = False
    return vertices[valid], vertices[1:][valid[:-1]]


def _measure(lon: float, lat: float, a: Array, b: Array) -> tuple[bool, float]:
    """Odd-even fill of all rings and a truncated WGS84 clearance lower bound.

    Within NL every point <500 m away is inside the +/-0.02 degree box.
    Inside that box, the haversine terms are bounded below by the local
    planar metric using the minimum cosine, 6300 km radius and a conservative
    sin(t)/t factor. Edges beyond that box cannot affect the clipped minimum.
    """
    x, y = a.T
    u, v = b.T
    across = (y > lat) != (v > lat)
    intercept = x[across] + (lat - y[across]) * (u[across] - x[across]) / (
        v[across] - y[across]
    )
    if np.count_nonzero(intercept > lon) % 2:
        return True, 0.0
    near = (
        (np.minimum(y, v) <= lat + _MARGIN)
        & (np.maximum(y, v) >= lat - _MARGIN)
        & (np.minimum(x, u) <= lon + _MARGIN)
        & (np.maximum(x, u) >= lon - _MARGIN)
    )
    if not near.any():
        return False, float(_CAP_M)
    scale = (
        math.radians(6_300_000)
        * 0.999999
        * np.array([math.cos(math.radians(abs(lat) + _MARGIN)), 1.0])
    )
    origin = (a[near] - (lon, lat)) * scale
    vec = (b[near] - a[near]) * scale
    denom = (vec * vec).sum(axis=1)
    t = np.divide(
        -(origin * vec).sum(axis=1), denom, out=np.zeros_like(denom), where=denom > 0
    )
    nearest = origin + np.clip(t, 0, 1)[:, None] * vec
    distance = float(np.sqrt((nearest**2).sum(axis=1).min()))
    return distance <= 1e-6, min(_CAP_M, distance)


def _mask(points: list[Point]) -> tuple[Array, Array]:
    """Stream the exact pinned OSM land snapshot once for this entire batch."""
    p = water._LAND
    prj = p.with_suffix(".prj")
    if (
        p.resolve() != p
        or prj.resolve() != prj
        or hashlib.sha256(read_metadata(prj)).hexdigest() != water._PRJ_SHA
    ):
        raise ValueError("Unexpected shoreline path or CRS")
    x, y = np.asarray(points, dtype=float).T
    left, bottom, right, top = (
        x.min() - _MARGIN,
        y.min() - _MARGIN,
        x.max() + _MARGIN,
        y.max() + _MARGIN,
    )
    land = np.zeros(len(x), dtype=bool)
    minimum = np.full(len(x), float(_CAP_M))
    with (
        p.open("rb") as stream,
        mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        if hashlib.sha256(data).hexdigest() != water._LAND_SHA:
            raise ValueError("Unverified land polygons")
        pos = 100
        for expected in range(1, water._POLYGONS + 1):
            index, words = struct.unpack_from(">2i", data, pos)
            kind, w, s, e, n, parts, count = struct.unpack_from("<i4d2i", data, pos + 8)
            start = pos + 52
            pos += 8 + 2 * words
            if (
                index != expected
                or kind != 5
                or 2 * words != 44 + 4 * parts + 16 * count
                or not count >= 4 * parts > 0
            ):
                raise ValueError("Malformed land polygon")
            if w > right or s > top or e < left or n < bottom:
                continue
            hits = np.flatnonzero(
                (x >= w - _MARGIN)
                & (x <= e + _MARGIN)
                & (y >= s - _MARGIN)
                & (y <= n + _MARGIN)
                & ~land
            )
            if hits.size:
                a, b = _edges(data, start, parts, count)
                for i in hits:
                    inside, dist = _measure(*points[i], a, b)
                    land[i] = inside
                    minimum[i] = min(minimum[i], dist)
        if pos != len(data):
            raise ValueError("Incomplete land survey")
    return land, minimum


def screen_points(points: list[Point]) -> list[Row]:
    """Return decisions in input order after regional controls pass in the same run."""
    area = json.loads(read_metadata(water._AREA))["features"][0]["geometry"]
    if (
        digest(area) != water._AREA_SHA
        or digest([EXCLUSION_RADIUS_M, INSTALLATIONS]) != water._INFRA_SHA
    ):
        raise ValueError("Unrecognized study boundary or infrastructure")
    controls = _control_points()
    batch = points + [p for p, _ in controls]
    if any(not covers(area, x, y) for x, y in batch):
        raise ValueError("Point outside the NL study area")
    land, minimum = _mask(batch)
    if any(
        ("land" if land[i] else "water") != expected
        for i, (_, expected) in enumerate(controls, len(points))
    ):
        raise ValueError("Regional control mismatch")
    results = []
    for i, (lon, lat) in enumerate(points):
        fixed = any(
            water._bound(lon, lat, s["lon"], s["lat"], s["lon"], s["lat"])
            <= EXCLUSION_RADIUS_M
            for s in INSTALLATIONS
            if s["fixed"]
        )
        distance = float(minimum[i])
        if not 0 <= distance <= _CAP_M:
            raise ValueError("Invalid shoreline clearance")
        policy = annotations(
            "land" if land[i] else "water", distance, infrastructure=fixed
        )
        results.append(
            {
                "keep": policy["alert_eligible"],
                "reason": policy["alert_eligibility_reason"],
                "physical_surface": policy["physical_surface"],
                "clearance_lower_bound_m": 0 if land[i] else math.floor(distance),
                "infrastructure_proximity": fixed,
                "operational_alert": False,
            }
        )
    return results


def _summary(rows: list[Row]) -> Row:
    points = [p["shoreline"] for w in rows for p in w["candidates"]]
    kept = sum(p["keep"] for p in points)
    return {
        "windows": len(rows),
        "candidates": len(points),
        "kept": kept,
        "excluded": len(points) - kept,
        "reasons": dict(Counter(p["reason"] for p in points)),
    }


def assess() -> tuple[Row, Row]:
    public = json.loads(
        read_metadata(REPO_ROOT / "docs/evidence/hh_hv_development_20261212.json")
    )
    source = dev.OUTPUT / DEVELOPMENT
    private = json.loads(read_metadata(source / "private.json", 128 * 1024**2))
    if (
        digest(public) != DEVELOPMENT
        or digest(json.loads(read_metadata(source / "public_summary.json")))
        != DEVELOPMENT
        or digest(private) != public["private_evidence_sha256"]
    ):
        raise ValueError("Unverified development evidence")
    release, _, _ = dev._release()
    areas = {a["id"]: a for a in release["areas"]}
    rows = private["windows"]
    peaks = []
    for w in rows:
        area = areas.pop(w["id"])
        if area["split"] not in ("train", "validation") or any(
            area[k] != w[k] for k in ("split", "window")
        ):
            raise ValueError("Unregistered development window")
        xml = dev._bound(area["native_bands"][0]["annotation"])[1]
        # The sealed footprint samples both endpoints of each side. Collapse
        # adjacent duplicate corner vertices only, preserving the closed ring.
        footprint = {
            "type": area["geometry"]["type"],
            "coordinates": [
                [point for point, _ in groupby(ring)]
                for ring in area["geometry"]["coordinates"]
            ],
        }
        x, y, width, height = w["window"]
        for candidate in w["candidates"]:
            col, row = candidate["peak_pixel_xy"]
            if not (0 <= col < width and 0 <= row < height):
                raise ValueError("Peak outside window")
            lon, lat = locate(xml, y + row, x + col)
            if not covers(footprint, lon, lat):
                raise ValueError("Peak outside approved footprint")
            candidate.update(lon=lon, lat=lat)
            peaks.append(candidate)
    if areas:
        raise ValueError("Incomplete development replay")
    decisions = screen_points([(p["lon"], p["lat"]) for p in peaks])
    for p, decision in zip(peaks, decisions, strict=True):
        p["shoreline"] = decision
    return {
        "schema": "tritoneye.hh_hv_shoreline.v1",
        "status": "open_water_research_screen",
        "development_run": DEVELOPMENT,
        "private_evidence_sha256": digest(private),
        "shoreline": {
            "source": "https://osmdata.openstreetmap.de/data/land-polygons.html",
            "licence": "ODbL, © OpenStreetMap contributors",
            "snapshot_utc": "2026-08-24T00:00:00Z",
            "shp_sha256": water._LAND_SHA,
            "prj_sha256": water._PRJ_SHA,
            "regional_controls_sha256": water._CONTROL_SHA,
            "regional_controls_passed": len(_control_points()),
            "polygons_checked": water._POLYGONS,
            "infrastructure_sha256": water._INFRA_SHA,
            "infrastructure_radius_m": EXCLUSION_RADIUS_M,
            "policy": POLICY_VERSION,
            "buffer_m": annotations("water", 0.0)["coastal_buffer_m"],
            "clearance_cap_m": _CAP_M,
        },
        "totals": _summary(rows),
        "by_split": {
            s: _summary([w for w in rows if w["split"] == s])
            for s in ("train", "validation")
        },
        "by_regime": {
            s: _summary([w for w in rows if w["regime"] == s])
            for s in ("coastal", "offshore")
        },
        "test_windows_read": 0,
        "labels_admitted": 0,
        "operational_alerts": 0,
        "promotion_eligible": False,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", type=Path, help="Recompute and verify both saved reports"
    )
    args = parser.parse_args(argv)
    try:
        public, private = assess()
        key = digest(public)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Shoreline replay mismatch")
        for name, data in (("private", private), ("public_summary", public)):
            path = OUTPUT / key / (name + ".json")
            if args.verify:
                if read_metadata(path, 128 * 1024**2) != _json(data):
                    raise ValueError("Saved shoreline evidence differs")
            else:
                publish_once(path, _json(data))
        print(
            json.dumps({"run": key, "verified": bool(args.verify), **public["totals"]})
        )
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
        ET.ParseError,
        struct.error,
    ) as exc:
        print(f"Shoreline replay incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
