"""Replay Canadian public radar catalogue metadata, never imagery or asset links."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape

from agents.ais_validation import parse_utc
from agents.artifacts import REPO_ROOT, digest
from agents.phase8ge_optical import BOUNDS, DAYS
from agents.phase8gf_survey import WINDOWS
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gg/rcm"
BASE = "https://eodms-sgdot.nrcan-rncan.gc.ca/search/collections/"
COLLECTIONS = ("RCMImageProducts", "rcm-ard", "Radarsat2RawProducts")
SNAPSHOT = "828e327045826d3a3535ead64ce5da6b9327f572921caa68fdd410de32f21eae"
PLANS = "6d078e11112b53438777234025e3bd7e8edacbfb60549df189410eff9ea7de87"
PLAN_URL = (
    "https://ftp.maps.canada.ca/pub/csa_asc/Space-technology_Technologie-spatiale/"
    "radarsat_constellation_mission_plan/radarsat_constellation_mission_past.csv"
)


def query(name: str, day: str) -> str:
    """Canonical self link. The Canadian service also answers on the www host."""
    if name not in COLLECTIONS or day not in DAYS:
        raise ValueError("Unexpected public search")
    bounds = ",".join(map(str, BOUNDS))
    return (
        f"{BASE}{name}/items?limit=100&bbox={bounds}"
        f"&datetime={day}T00:00:00Z/{day}T23:59:59.999999Z"
    )


def public() -> Row:
    return dict(
        queries_sha256=digest([query(name, d) for name in COLLECTIONS for d in DAYS]),
        collections=list(COLLECTIONS),
        days=list(DAYS),
        bounds=list(BOUNDS),
        windows_sha256=WINDOWS,
        stac_sha256=SNAPSHOT,
        plan_url=PLAN_URL,
        plan_sha256=PLANS,
    )


def _plans(raw: bytes) -> Row:
    """Account for the coverage of the rolling CSV separately from acquired products."""
    if hashlib.sha256(raw).hexdigest() != PLANS:
        raise ValueError("Changed CSA plans")
    spans = []
    with io.TextIOWrapper(io.BytesIO(raw), encoding="utf-8-sig", newline="") as stream:
        for row in csv.DictReader(stream):
            start, end = (
                datetime.fromisoformat(row[k]) for k in ("UTC_STRT", "UTC_END")
            )
            if start > end:
                raise ValueError("Inverted plan interval")
            spans.append((start.date().isoformat(), end.date().isoformat()))
    return dict(
        records=len(spans),
        first_day=min(a for a, b in spans),
        last_day=max(b for a, b in spans),
        records_spanning_target_days=sum(
            any(a <= d <= b for d in DAYS) for a, b in spans
        ),
    )


def _chain(name: str, day: str, pages: list[Row]) -> list[Row]:
    """Check the complete cursor chain, including the final empty response."""
    first = query(name, day)
    expected = first
    seen: set[str] = set()
    items: list[Row] = []
    for page in pages:
        current = [x["href"] for x in page["links"] if x["rel"] == "self"]
        following = [x["href"] for x in page["links"] if x["rel"] == "next"]
        rows = page["features"]
        if (
            not expected
            or current != [expected]
            or expected in seen
            or page["type"] != "FeatureCollection"
            or not isinstance(rows, list)
            or type(page["numberReturned"]) is not int
            or page["numberReturned"] != len(rows)
            or len(rows) > 100
            or len(following) != int(bool(rows))
        ):
            raise ValueError("Incomplete or inconsistent radar page")
        seen.add(expected)
        expected = following[0] if following else ""
        if expected and not re.fullmatch(
            re.escape(first) + r"&page_token=[A-Za-z0-9_=-]+", expected
        ):
            raise ValueError("Changed continuation scope")
        items.extend(rows)
    if expected or len({i["id"] for i in items}) != len(items):
        raise ValueError("Missing terminal page or duplicate radar product")
    for item in items:
        props = item["properties"]
        start, end = parse_utc(props["start_datetime"]), parse_utc(
            props["end_datetime"]
        )
        area = shape(item["geometry"])
        if (
            item["type"] != "Feature"
            or item["collection"] != name
            or not item["id"]
            or start is None
            or end is None
            or start >= end
            or start.date().isoformat() != day
            or end.date() != start.date()
            or parse_utc(props["datetime"]) != start
            or area.geom_type not in ("Polygon", "MultiPolygon")
            or not area.is_valid
            or area.is_empty
            or not box(-180, -90, 180, 90).covers(area)
            or not area.intersects(box(*BOUNDS))
        ):
            raise ValueError("Invalid satellite footprint, date or collection")
    return items


def _catalogue(root: Path) -> dict[str, list[Row]]:
    if root.resolve() != root:
        raise ValueError("Indirect radar catalogue")
    files = sorted(root.iterdir())
    if len(files) != 21:
        raise ValueError("Changed radar inventory")
    raw = {p.name: read_metadata(p) for p in files}
    if digest({k: hashlib.sha256(v).hexdigest() for k, v in raw.items()}) != SNAPSHOT:
        raise ValueError("Changed radar metadata")
    result: dict[str, list[Row]] = {}
    for name in COLLECTIONS:
        items = []
        for day in DAYS:
            pages: list[Row] = []
            while (key := f"{day}-{name}-{len(pages)}.json") in raw:
                pages.append(json.loads(raw.pop(key)))
            items.extend(_chain(name, day, pages))
        if len({i["id"] for i in items}) != len(items):
            raise ValueError("Repeated product across days")
        result[name] = items
    if raw:
        raise ValueError("Unconsumed radar pages")
    return result


def _compare(windows: list[Row], items: list[Row]) -> Row:
    """A time gap of zero is only a candidate. Touching edges have zero area."""
    hits: set[str] = set()
    covered: set[str] = set()
    gaps: list[float] = []
    intervals = set()
    for item in items:
        props = item["properties"]
        start, end = parse_utc(props["start_datetime"]), parse_utc(
            props["end_datetime"]
        )
        if start is None or end is None or start >= end:
            raise ValueError("Invalid catalogue clock")
        intervals.add((start, end))
        outer = shape(item["geometry"])
        for window in windows:
            first, last = parse_utc(window["first_row_utc"]), parse_utc(
                window["last_row_utc"]
            )
            if first is None or last is None or first > last:
                raise ValueError("Invalid radar clock")
            if start.date() != first.date():
                continue
            area = shape(window["footprint"])
            if not area.intersection(outer).area:
                continue
            hits.add(window["id"])
            if outer.covers(area):
                covered.add(window["id"])
            gaps.append(
                max(0.0, (first - end).total_seconds(), (start - last).total_seconds())
            )
    return dict(
        products=len(items),
        distinct_time_intervals=len(intervals),
        intersecting_pairs=len(gaps),
        windows_intersected=len(hits),
        windows_fully_enclosed=len(covered),
        pairs_overlapping_in_time_and_area=gaps.count(0.0),
        closest_gap_s=min(gaps, default=None),
    )


def screen(rows: list[Row], root: Path = ROOT) -> Row:
    windows = [w for w in rows if w["cohort"] == "labrador"]
    if digest(windows) != WINDOWS or not all(
        box(*BOUNDS).covers(shape(w["footprint"])) for w in windows
    ):
        raise ValueError("Changed search windows")
    collection = _catalogue(root / "stac")
    return dict(
        past_plans=_plans(read_metadata(root / "past.csv", limit=50_000_000)),
        by_collection={
            name: _compare(windows, items) for name, items in collection.items()
        },
        combined=_compare(windows, [i for items in collection.values() for i in items]),
        pages=21,
        images_opened=0,
        verified_visibility_masks=0,
    )
