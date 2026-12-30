"""Auxiliary AIS matches. These are modelled tracks, never direct GPS fixes."""

from __future__ import annotations

import csv
import math
from collections import Counter, defaultdict
from datetime import date, timedelta
from typing import Any

from pyproj import Geod
from shapely.geometry import Point, box, shape

from agents import phase8f_sources as src
from agents import phase8gf_ais as noaa
from agents import phase9c_sources as inputs
from agents.ais_validation import valid_mmsi
from agents.artifacts import digest, sha256_file
from agents.navigation_timing import _time
from agents.public_cache import PublicCache
from agents.track_geometry import boundary_distance_m, distance_m

Row = dict[str, Any]
GEOD = Geod(ellps="WGS84")
DAYS = ("2026-07-08", "2026-09-18")


def estimate(track: list[Row], hit: Row) -> Row | None:
    mid = _time(hit["midpoint_utc"])
    start, end = (_time(hit[k]) for k in ("start_utc", "end_utc"))
    left = [r for r in track if r["t"] <= start]
    right = [r for r in track if r["t"] >= end]
    if not left or not right:
        return None
    a, b = left[-1], right[0]
    dt = (b["t"] - a["t"]).total_seconds()
    if not 0 < dt <= 120 or len({r["t"] for r in track}) != len(track):
        return None
    if any(
        len({r[k] for r in track}) != 1 or not a[k]
        for k in ("vessel_name", "length", "transceiver")
    ):
        return None
    length = float(a["length"])
    if not 5 <= length <= 400 or a["transceiver"] not in ("A", "B"):
        return None
    az, _, metres = GEOD.inv(*a["xy"], *b["xy"])
    speed = metres / dt
    if not 1 <= speed <= 12:
        return None
    errors = []
    for r in track:
        if not a["t"] <= r["t"] <= b["t"]:
            continue
        if not r["cog"] or not r["sog"]:
            return None
        cog, knots = float(r["cog"]), float(r["sog"])
        if not 0 <= cog < 360 or not 0 <= knots < 60:
            return None
        vel = knots * 1852 / 3600
        errors.append(
            math.hypot(
                speed - vel * math.cos(math.radians(cog - az)),
                vel * math.sin(math.radians(cog - az)),
            )
        )
        pos = GEOD.fwd(
            a["xy"][0], a["xy"][1], az, (r["t"] - a["t"]).total_seconds() * speed
        )
        if distance_m(*pos[:2], *r["xy"]) > 25:
            return None
    if max(errors) > 0.5:
        return None
    lon, lat, _ = GEOD.fwd(
        a["xy"][0], a["xy"][1], az, (mid - a["t"]).total_seconds() * speed
    )
    if not (-73 < lon < -68 and 40.1 < lat < 44):
        return None
    if not shape(hit["catalogue_record"]["GeoFootprint"]).contains(Point(lon, lat)):
        return None
    if boundary_distance_m(hit["catalogue_record"]["GeoFootprint"], lon, lat) <= 20000:
        return None
    return dict(
        lon=lon,
        lat=lat,
        speed=speed,
        heading=az,
        origin=a["xy"],
        t0=a["base_date_time"],
        duration_s=dt,
        velocity_error=max(errors),
        size="under25" if length < 25 else ("25to49" if length < 50 else "50plus"),
    )


def leads() -> tuple[list[Row], Row]:
    cache = PublicCache(inputs.ROOT / "screen", offline=True)
    files, _ = noaa._inventory(noaa.ROOT)
    found = []
    hashes = {}
    stats: Counter[str] = Counter()
    for day in DAYS:
        path = inputs.ROOT / (day + ".csv")
        hashes[day] = dict(subset=sha256_file(path), daily_md5=files[day]["md5"])
        tracks: dict[str, list[Row]] = defaultdict(list)
        with path.open(encoding="latin1", newline="") as stream:
            for row in csv.DictReader(stream, strict=True):
                stamp = _time(row["base_date_time"])
                assert stamp.date().isoformat() == day
                tracks[row["mmsi"]].append(
                    dict(
                        row,
                        t=stamp,
                        xy=[float(row["longitude"]), float(row["latitude"])],
                    )
                )
        for track in tracks.values():
            track.sort(key=lambda r: r["t"])
        d = date.fromisoformat(day)
        for rec in inputs.catalogue(cache, d, d + timedelta(days=1)):
            if not shape(rec["GeoFootprint"]).intersects(box(-73, 40.1, -68, 44)):
                continue
            hit = src.candidate(rec)
            mid = _time(hit["midpoint_utc"])
            nearby = [
                (m, r["xy"])
                for m, track in tracks.items()
                for r in track
                if abs((r["t"] - mid).total_seconds()) <= 180
            ]
            for m, track in tracks.items():
                if not valid_mmsi(m):
                    continue
                match = estimate(track, hit)
                if match is None:
                    continue
                stats["stable"] += 1
                if any(
                    other != m
                    and distance_m(p[0], p[1], match["lon"], match["lat"]) <= 1000
                    for other, p in nearby
                ):
                    stats["competitor"] += 1
                    continue
                stats[match["size"]] += 1
                found.append(dict(candidate=hit, ship=digest(m), **match))
    return found, dict(counts=dict(stats), hashes=hashes, leads_sha256=digest(found))
