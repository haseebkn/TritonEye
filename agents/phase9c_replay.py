"""Reconstruct the navigation evidence offline, with no measurement reads."""

from __future__ import annotations

import hashlib
import io
from datetime import timedelta
from typing import Any

from shapely.geometry import Point, box, shape

from agents import phase8f
from agents import phase8f_sources as src
from agents import phase8gf_ais as noaa
from agents.artifacts import digest, sha256_file
from agents.navigation_timing import _time
from agents.phase9c_ais import DAYS
from agents.phase9c_sources import ROOT, catalogue
from agents.public_cache import PublicCache

Row = dict[str, Any]


def extract(day: str) -> Row:
    """Recompute the same wide, padded NOAA extract from the checked daily file."""
    from datetime import date

    files, _ = noaa._inventory(noaa.ROOT)
    path = noaa.ROOT / (day + ".zst")
    daily = noaa._verify(path, files[day])
    d = date.fromisoformat(day)
    cache = PublicCache(ROOT / "screen", offline=True)
    windows = []
    for rec in catalogue(cache, d, d + timedelta(days=1)):
        geom = shape(rec["GeoFootprint"])
        if not box(-93, 41, -65, 49).intersects(geom):
            continue
        t = _time(src.candidate(rec)["midpoint_utc"])
        first, last = (
            (t + timedelta(seconds=x)).strftime("%Y-%m-%d %H:%M:%S").encode()
            for x in (-300, 300)
        )
        windows.append((first, last, geom))
    low = min(w[0] for w in windows)
    high = max(w[1] for w in windows)
    with io.BufferedReader(
        noaa._zstd().open(path, "rb"), buffer_size=1048576
    ) as stream:
        checksum = hashlib.sha256(stream.readline())
        while lines := stream.readlines(4 * 1024**2):
            for line in lines:
                stamp = line[10:29]
                if not low <= stamp <= high:
                    continue
                parts = line.split(b",", 4)
                if not (
                    b"-64" <= parts[2][:3] <= b"-95" and b"39" <= parts[3][:2] <= b"51"
                ):
                    continue
                if any(
                    first <= stamp <= last
                    and geom.distance(Point(float(parts[2]), float(parts[3]))) < 0.05
                    for first, last, geom in windows
                ):
                    checksum.update(line)
    if checksum.hexdigest() != sha256_file(ROOT / (day + ".csv")):
        raise ValueError("NOAA subset differs from source")
    return dict(archive=daily, subset=checksum.hexdigest())


def navigation(rows: list[Row]) -> Row:
    leads = {r["product"]: r for r in phase8f.load(src.ROOT / "leads.json")["passes"]}
    ships = [r for r in rows if r["source_kind"] == "reserve"]
    for voyage in sorted({r["voyage"] for r in ships}):
        group = [r for r in ships if r["voyage"] == voyage]
        spans = [src.interval(r["candidate"]) for r in group]
        result = src.navigation(leads[group[0]["product"]], spans, True)
        for r in group:
            fixes = src.tracked(r["candidate"], result["fixes"])
            if result["source"] != r["source"] or any(fixes[k] != r[k] for k in fixes):
                raise ValueError("Navigation changed")
    return dict(
        reserve_positions_sha256=digest([r["fixes"] for r in ships]),
        noaa={day: extract(day) for day in DAYS},
    )
