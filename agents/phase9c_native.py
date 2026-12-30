"""Predict a position without amplitudes and bound all underlying storage reads."""

from __future__ import annotations

import math
from bisect import bisect_right
from datetime import datetime, timedelta
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from agents import navigation_intake as intake
from agents import phase8f_forecast as f
from agents import phase8f_geoid
from agents import phase8f_sources as src
from agents.artifacts import digest
from agents.azimuth_motion import _closest, _interpolate, ecef
from agents.hh_hv_shoreline import _grid
from agents.m184_motion import _document
from agents.navigation_measurements import Measurement
from agents.navigation_timing import _blend, _time
from agents.navigation_window import _axis
from agents.phase8gd_labrador import _Tiles
from agents.phase9c_ais import GEOD
from agents.phase9c_sources import ROOT
from agents.public_cache import read_metadata

Row = dict[str, Any]
BANDS = ("HH", "HV")


def _position(row: Row, when: datetime) -> tuple[float, float]:
    seconds = (when - _time(row["t0"])).total_seconds()
    if not 0 <= seconds <= row["duration_s"]:
        raise ValueError("AIS extrapolation")
    x, y, _ = GEOD.fwd(
        row["origin"][0], row["origin"][1], row["heading"], seconds * row["speed"]
    )
    return float(x), float(y)


def model(row: Row, folder: Path, level: float) -> Row:
    hit = row["candidate"]
    roots, docs = zip(
        *(
            _document(read_metadata(folder / f"annotation/iw-{b.lower()}.xml"), b, hit)
            for b in BANDS
        ),
        strict=True,
    )
    doc = docs[0]
    clock = doc["timing"]
    if clock != docs[1]["timing"] or doc["points"] != docs[1]["points"]:
        raise ValueError("Mismatched bands")
    t = _time(hit["midpoint_utc"])
    start, stop = (_time(clock[f"product{k}LineUtcTime"]) for k in ("First", "Last"))
    dt = float(clock["azimuthTimeInterval"])
    if not 0.001 < dt < 0.002:
        raise ValueError("Invalid line interval")
    for _ in range(10):
        pos = _position(row, t)
        cell, (u, v) = f.place(doc["points"], pos)
        offsets = [(_time(doc["points"][k][4]) - start).total_seconds() for k in cell]
        if any(abs(s - k[0] * dt) > dt for s, k in zip(offsets, cell, strict=True)):
            raise ValueError("Invalid grid clock")
        updated = start + timedelta(seconds=_blend(offsets, u, v))
        if abs((updated - t).total_seconds()) <= 1e-6:
            break
        t = updated
    else:
        raise ValueError("Unstable line time")
    line = _blend([float(k[0]) for k in cell], u, v)
    if not start <= t <= stop or abs((t - start).total_seconds() - line * dt) > dt:
        raise ValueError("Invalid line time")
    one, two = (f.orbit(r, t, cell) for r in roots)
    if one != two:
        raise ValueError("Orbit mismatch")
    states = np.array(
        [[(_time(o[0]) - t).total_seconds(), *o[1:]] for o in one["orbits"]]
    )
    sat, _ = _interpolate(states, 0.0)
    ship = ecef(*pos, level)
    slant = float(np.linalg.norm(sat - ship))
    px, other = (f.column(r, t, slant) for r in roots)
    if px != other:
        raise ValueError("Range disagreement")
    half = timedelta(seconds=0.5)
    velocity = ecef(*_position(row, t + half), level) - ecef(
        *_position(row, t - half), level
    )
    shift = (
        _closest(states, ship, velocity) - _closest(states, ship, np.zeros(3))
    ) / dt
    target = [px, line + shift]
    return dict(
        target=target,
        window=[round(px) - 256, round(line + shift) - 256, 512, 512],
        estimated_utc=t.isoformat(),
        position=pos,
        shift_rows=shift,
        sea_level_m=level,
        orbit_sha256=digest(one),
    )


def extent(xml: bytes, rect: list[int], lon: float, lat: float) -> int:
    """Envelope all pixel edges, including at Arctic latitudes.

    The interpolated lon/lat lies in the convex hull of subcell corners.
    Bound length along the straight coordinate path with a fixed upper
    bound on both WGS84 scale factors over the full latitude interval.
    """
    rows, cols, points = _grid(xml)
    x, y, w, h = rect
    corners = []
    for a, b in product(_axis(x, w, cols), _axis(y, h, rows)):
        i, j = bisect_right(cols, a) - 1, bisect_right(rows, b) - 1
        u, v = (a - cols[i]) / (cols[i + 1] - cols[i]), (b - rows[j]) / (
            rows[j + 1] - rows[j]
        )
        quad = [points[key] for key in product(rows[j : j + 2], cols[i : i + 2])]
        corners.append(tuple(_blend([p[k] for p in quad], u, v) for k in (0, 1)))
    low = min(lat, *(q[1] for q in corners))
    if low <= 0:
        raise ValueError("Outside northern study")
    scale = math.cos(math.radians(low))
    return math.ceil(
        112000 * max(math.hypot((a - lon) * scale, b - lat) for a, b in corners)
    )


def raster(folder: Path, archive: Row, pol: str) -> _Tiles:
    name = f"measurement/iw-{pol.lower()}.tiff"
    return _Tiles(
        folder,
        archive["prefix"],
        Measurement(name, *archive["listing"][name]),
        online=False,
    )


def entry(row: Row, level: float) -> Row:
    hit = row["candidate"]
    path, archive = src.annotations(ROOT, hit, True)
    if row["group"] == "ais":
        forecast = model(row, path, level)
    else:
        forecast = src.predicted(path, hit, row["fixes"], level)
        if row["source_kind"] == "reserve" and (
            digest(forecast) != digest(row["forecast"]) or archive != row["archive"]
        ):
            raise ValueError("Changed reserve prediction")
    window = forecast["window"]
    xml = read_metadata(path / "annotation/iw-hh.xml")
    plan = {}
    for pol in BANDS:
        doc, cal = intake._metadata(path, hit, pol)
        tif = raster(path, archive, pol)
        tiles, rect = intake._plan(tif, cal, window, doc)
        radius = extent(xml, rect, row["lon"], row["lat"])
        if not 0 < radius <= 20000:
            raise ValueError("Outside storage limit")
        plan[pol] = dict(
            storage_xywh=rect,
            tile_size=[tif.tile_width, tif.tile_height],
            directory=tif.spans,
            tile_xy_offset_length=tif.ranges(tiles),
            bound_m=radius,
        )
    return dict(row, plan=plan, archive=archive, forecast=forecast, window=window)


def layout(rows: list[Row]) -> list[Row]:
    levels = phase8f_geoid.undulation(
        src.geoid_grid(True), [(r["lon"], r["lat"]) for r in rows]
    )
    return [entry(r, level) for r, level in zip(rows, levels, strict=True)]
