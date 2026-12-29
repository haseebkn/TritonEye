"""Screen independent NASA sea-ice swath catalogue envelopes. No image access."""

from __future__ import annotations

import hashlib
import json
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from shapely.geometry import Polygon, shape

from agents import phase8ge_optical as dates
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_timing import _time
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gf/swaths"
BASE = "https://cmr.earthdata.nasa.gov/search/granules.json?"
SNAPSHOT = "e1ab57eb29adc7d6872e1f89a08e82816b9a943956b91179090d2156a5f1485a"
COLLECTIONS = {
    "MOD29": "C3835769115-NSIDC_CPRD",
    "MYD29": "C3835769321-NSIDC_CPRD",
    "VNP29": "C3173445758-NSIDC_CPRD",
    "VJ129": "C3173455803-NSIDC_CPRD",
    "VJ229": "C3824915327-NSIDC_CPRD",
}


def query(name: str, day: str) -> str:
    return urlencode(
        dict(
            collection_concept_id=COLLECTIONS[name],
            temporal=f"{day}T00:00:00Z,{day}T23:59:59Z",
            bounding_box=",".join(map(str, dates.BOUNDS)),
            page_size=100,
        )
    )


def _polygon(item: Row) -> Polygon:
    # CMR polygons in this snapshot each contain a single lat/lon ring.
    (rings,) = item["polygons"]
    (ring,) = rings
    coords = list(map(float, ring.split()))
    points = list(zip(coords[1::2], coords[::2], strict=True))
    if (
        len(points) < 4
        or points[0] != points[-1]
        or any(not (-180 <= x <= 180 and -90 <= y <= 90) for x, y in points)
    ):
        raise ValueError("Malformed swath coordinates")
    area = Polygon(points)
    if not area.is_valid or area.bounds[2] - area.bounds[0] >= 180:
        raise ValueError("Ambiguous swath bounds")
    return area


def _entries(name: str, day: str, page: Row) -> list[Row]:
    feed = page["page"]["feed"]
    items: list[Row] = feed["entry"]
    if (
        page["query"] != query(name, day)
        or feed["id"].replace("gov:443/", "gov/") != BASE + page["query"]
        or len(items) != page["hits"]
        or len(items) > 100
        or len({s["id"] for s in items}) != len(items)
    ):
        raise ValueError("Changed or incomplete CMR response")
    start = _time(day + "T00:00:00Z")
    for item in items:
        a, b = _time(item["time_start"]), _time(item["time_end"])
        if (
            item["collection_concept_id"] != COLLECTIONS[name]
            or item["data_center"] != "NSIDC_CPRD"
            or a >= b
            or a >= start + timedelta(days=1)
            or b < start
        ):
            raise ValueError("Wrong collection or acquisition interval")
    return items


def _summarize(windows: list[Row], pairs: list[tuple[Row, Row]]) -> Row:
    partial = set()
    full = set()
    above = set()
    near = set()
    gaps = []
    for window, item in pairs:
        outer = _polygon(item)
        area = shape(window["footprint"])
        if area.intersection(outer).area <= 0:
            continue
        key = window["id"]
        partial.add(key)
        start, end = _time(window["first_row_utc"]), _time(window["last_row_utc"])
        first, last = _time(item["time_start"]), _time(item["time_end"])
        gap = max(0.0, (start - last).total_seconds(), (first - end).total_seconds())
        gaps.append(gap)
        if not gap:
            near.add(key)
        if outer.covers(area):
            full.add(key)
            if first <= start and end <= last:
                above.add(key)
    return dict(
        queried_pairs=len(pairs),
        intersecting_pairs=len(gaps),
        intersected_windows=len(partial),
        fully_enclosed_windows=len(full),
        windows_with_overlapping_intervals=len(near),
        windows_with_full_space_and_time_envelope=len(above),
        minimum_interval_gap_s=min(gaps, default=None),
        windows_without_intersection=len(windows) - len(partial),
    )


def screen(rows: list[Row], root: Path = ROOT) -> Row:
    windows = [w for w in rows if w["cohort"] == "labrador"]
    if (
        len({w["id"] for w in windows}) != 4
        or sorted(w["first_row_utc"][:10] for w in windows) != list(dates.DAYS)
        or any(w["first_row_utc"][:10] != w["last_row_utc"][:10] for w in windows)
    ):
        raise ValueError("Changed Labrador window dates")
    paths = [f"{name}-{day}.json" for name in COLLECTIONS for day in dates.DAYS]
    if root.resolve() != root or {p.name for p in root.iterdir()} != set(paths):
        raise ValueError("Changed swath inventory")
    raw = {p: read_metadata(root / p) for p in paths}
    if digest({p: hashlib.sha256(v).hexdigest() for p, v in raw.items()}) != SNAPSHOT:
        raise ValueError("Changed swath metadata")
    pairs = []
    groups = {}
    for name in COLLECTIONS:
        subset: list[tuple[Row, Row]] = []
        for w in windows:
            day = w["first_row_utc"][:10]
            items = _entries(name, day, json.loads(raw[f"{name}-{day}.json"]))
            subset.extend((w, i) for i in items)
        groups[name] = _summarize(windows, subset)
        pairs.extend(subset)
    return dict(
        pages=len(paths),
        catalogue_sha256=SNAPSHOT,
        by_product=groups,
        combined=_summarize(windows, pairs),
        images_opened=0,
        verified_visibility_masks=0,
        verified_area_surveys=0,
    )
