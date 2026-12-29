"""Offline screen of optical metadata against the four private Labrador areas.

The remote query uses a broad box, never a window, AIS contact or reader ID.
Spatial overlap and catalogue timestamps do not establish local visibility.
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape

from agents import phase8gb
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_timing import _time
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8ge"
SEARCH = "https://earth-search.aws.element84.com/v1/search"
BOUNDS = (-62, 51, -50, 60)
DAYS = ("2026-02-05", "2026-02-06", "2026-02-07", "2026-02-22")
SOURCES = {
    "sentinel-2-l2a": {"sentinel-2b", "sentinel-2c"},
    "landsat-c2-l2": {"landsat-8", "landsat-9"},
}
SNAPSHOT = "fd5512f3ee2da0f804c09e2569a0d3303ea75b627a0d3dba49c14c5e39d8cce5"


def queries() -> dict[str, str]:
    """Initial public GETs. Match totals and raw responses are pinned separately."""
    bounds = ",".join(map(str, BOUNDS))
    return {
        f"{day}-{name}.json": (
            f"{SEARCH}?collections={name}&bbox={bounds}&datetime="
            f"{day}T00:00:00Z/{day}T23:59:59.999999Z&limit=200"
        )
        for day in DAYS
        for name in SOURCES
    }


def _items(page: Row, name: str, day: str) -> list[Row]:
    items: list[Row] = page["features"]
    if (
        page["type"] != "FeatureCollection"
        or not isinstance(items, list)
        or len(items) != page["numberMatched"]
        or len(items) != page["numberReturned"]
        or len(items) > 200
        or len({r["id"] for r in items}) != len(items)
    ):
        raise ValueError("Incomplete or repeated optical catalogue results")
    region = box(*BOUNDS)
    for item in items:
        props = item["properties"]
        area = shape(item["geometry"])
        if (
            item["type"] != "Feature"
            or item["collection"] != name
            or props["platform"] not in SOURCES[name]
            or _time(props["datetime"]).date().isoformat() != day
            or area.geom_type not in ("Polygon", "MultiPolygon")
            or not area.is_valid
            or not area.intersects(region)
        ):
            raise ValueError("Unexpected optical date, platform or footprint")
    return items


def _catalogue(folder: Path) -> list[Row]:
    names = queries()
    if folder.resolve() != folder or {p.name for p in folder.iterdir()} != set(names):
        raise ValueError("Unexpected optical cache")
    raw = {name: read_metadata(folder / name) for name in names}
    if (
        digest({name: hashlib.sha256(data).hexdigest() for name, data in raw.items()})
        != SNAPSHOT
    ):
        raise ValueError("Optical metadata changed")
    return [
        item
        for day in DAYS
        for name in SOURCES
        for item in _items(json.loads(raw[f"{day}-{name}.json"]), name, day)
    ]


def _overlaps(rows: list[Row], items: list[Row]) -> Row:
    """Compare the entire radar row interval to each single nominal optical time."""
    intersecting: set[str] = set()
    covering: set[str] = set()
    gaps = []
    fractions = []
    for row in rows:
        start = _time(row["first_row_utc"])
        end = _time(row["last_row_utc"])
        area = shape(row["footprint"])
        if (
            start >= end
            or start.date() != end.date()
            or area.is_empty
            or not area.is_valid
            or not box(*BOUNDS).covers(area)
        ):
            raise ValueError("Invalid window or search extent")
        for item in items:
            stamp = _time(item["properties"]["datetime"])
            if stamp.date() != start.date():
                continue
            footprint = shape(item["geometry"])
            overlap = area.intersection(footprint)
            if not overlap.area:
                continue
            fractions.append(phase8gb._area(overlap) / phase8gb._area(area))
            intersecting.add(row["id"])
            if footprint.covers(area):
                covering.add(row["id"])
            gaps.append(
                max(0.0, (start - stamp).total_seconds(), (stamp - end).total_seconds())
            )
    return dict(
        items=len(items),
        platforms=dict(Counter(i["properties"]["platform"] for i in items)),
        overlapping_item_window_pairs=len(gaps),
        windows_intersected=len(intersecting),
        windows_with_full_footprint=len(covering),
        largest_single_item_footprint_fraction=(
            round(max(fractions), 6) if fractions else None
        ),
        closest_time_gap_seconds=round(min(gaps), 6) if gaps else None,
        nominal_times_inside_radar_interval=gaps.count(0.0),
    )


def screen(rows: list[Row], folder: Path = ROOT / "optical") -> Row:
    windows = [r for r in rows if r["cohort"] == "labrador"]
    if (
        len(windows) != 4
        or len({r["id"] for r in windows}) != 4
        or sorted(r["first_row_utc"][:10] for r in windows) != list(DAYS)
    ):
        raise ValueError("Expected the four frozen Labrador dates")
    items = _catalogue(folder)
    return dict(
        search_url=SEARCH,
        collections=list(SOURCES),
        days_utc=list(DAYS),
        query_bounds=list(BOUNDS),
        queries_sha256=digest(queries()),
        raw_pages_sha256=SNAPSHOT,
        pages=len(queries()),
        by_collection={
            name: _overlaps(windows, [r for r in items if r["collection"] == name])
            for name in SOURCES
        },
        combined=_overlaps(windows, items),
        images_opened=0,
        independent_area_references=0,
        labels_admitted=0,
    )
