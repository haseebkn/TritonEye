"""Public position sources and metadata only for the Phase 9C pilot."""

from __future__ import annotations

import json
from collections import Counter
from datetime import date, timedelta
from typing import Any
from urllib.parse import quote

from shapely.geometry import Point, shape

from agents import phase8a_amundsen as am
from agents import phase8f_sources as src
from agents.acquisition import unique_acquisitions
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import PublicCache

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase9c"
YEARS = (2024, 2023, 2022, 2021, 2025, 2015)


def catalogue(
    cache: PublicCache, day: date, end: date, *, north: bool = False
) -> list[Row]:
    query = (
        "Collection/Name eq 'SENTINEL-1' and contains(Name,'IW_GRDH_1SDH') "
        f"and ContentDate/Start ge {day}T00:00:00.000Z "
        f"and ContentDate/Start lt {end}T00:00:00.000Z"
    )
    if north:
        query += (
            " and OData.CSC.Intersects(area=geography'SRID=4326;"
            "POLYGON((-115 64,-46 64,-46 82,-115 82,-115 64))')"
        )
    url = (
        "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter="
        + quote(query, safe="'")
        + "&$select=Id,Name,Online,GeoFootprint,ContentDate&$top=1000&$count=true"
    )
    page = json.loads(cache.fetch(url))
    if page["@odata.count"] != len(page["value"]):
        raise ValueError("Truncated catalogue")
    return sorted(
        (
            r
            for r in unique_acquisitions(page["value"])
            if r["Online"] and "_COG." not in r["Name"]
        ),
        key=lambda r: r["Id"],
    )


def canadian(year: int, *, online: bool) -> tuple[list[Row], Row]:
    cache = PublicCache(ROOT / "arctic", offline=not online)
    counts: Counter[str] = Counter()
    leads = []
    for month in range(7, 11):
        start, end = date(year, month, 1), date(year, month + 1, 1)
        track = am.coarse(ROOT, start, end, True)
        high = [(t, x, y) for t, x, y in track if -115 < x < -46 and 64 < y < 82]
        counts["coarse"] += len(high)
        if not high:
            continue
        day = start
        while day < end:
            stop = min(end, day + timedelta(days=7))
            if any(day <= t.date() < stop for t, _, _ in high):
                for rec in catalogue(cache, day, stop, north=True):
                    counts["slices"] += 1
                    if not am.near(high, rec):
                        continue
                    counts["near"] += 1
                    data = am.subset(ROOT, rec, not online)
                    if data is None:
                        continue
                    counts["complete"] += 1
                    samples, source = data
                    hit = src.candidate(rec)
                    raw = {
                        t: dict(lon=f.lon, lat=f.lat, flag="1")
                        for t, (f, gps) in samples.items()
                    }
                    try:
                        nav = src.tracked(hit, raw)
                    except src.RejectedError:
                        continue
                    if shape(rec["GeoFootprint"]).contains(
                        Point(nav["lon"], nav["lat"])
                    ):
                        leads.append(dict(candidate=hit, source=source, **nav))
            day = stop
    return leads, dict(
        counts=dict(counts),
        inside=len(leads),
        tracks_sha256=digest(leads),
        pages_sha256=[r["sha256"] for r in cache.receipts],
    )
