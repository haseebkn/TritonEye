"""Point the earlier public-source searches at the 18 areas that could be scored.

8G-E to 8G-G screened the four Labrador leads and, for some sources, the eight
transfer windows. The ten benchmark validation areas supply three of the five
possible blocks and were outside every 8G search. All area geometry and dates used here
are already tracked in Git. Remote queries use a province-wide box only.
Overlap in a catalogue is a lead. It never establishes visibility or a label.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from shapely.geometry import box, shape

from agents import phase8ga
from agents import phase8ge_ice as ice
from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gj/catalogue"
IIP = REPO_ROOT / "data/research/phase8ge/iip"
BOUNDS = (-61, 46, -51, 57)
RADAR_BASE = "https://eodms-sgdot.nrcan-rncan.gc.ca/search/collections/"
RADAR = ("RCMImageProducts", "rcm-ard", "Radarsat2RawProducts")
OPTICAL_BASE = "https://earth-search.aws.element84.com/v1/search"
OPTICAL = ("sentinel-2-l2a", "landsat-c2-l2")
TRANSFER_PLAN = "reservations/hh_hv/v0.1.0/manifest.json"
SNAPSHOT = "00595aae881c8c0b500f778155ae59d7fae1669512d6f7970741394f76133fab"


def _interval(name: str) -> tuple[datetime, datetime]:
    """Whole-product UTC interval. The name truncates the end to a second."""
    match = re.match(r"S1[A-D]_IW_GRDH_1S[DS][HV]_(\d{8}T\d{6})_(\d{8}T\d{6})_", name)
    if not match:
        raise ValueError("Unexpected Sentinel-1 product name")
    start, end = (
        datetime.strptime(s + "+0000", "%Y%m%dT%H%M%S%z") for s in match.groups()
    )
    end += timedelta(seconds=1)
    if not timedelta(0) < end - start < timedelta(seconds=90):
        raise ValueError("Unexpected product duration")
    return start, end


def areas(inputs: dict[str, Row]) -> list[Row]:
    """The 18 validation areas. Training and both test areas never enter."""
    names = {
        s["product_id"]: s["name"]
        for path in (f"{phase8ga.BENCH}/manifest.json", TRANSFER_PLAN)
        for s in inputs[path]["scenes"]
        if s["split"] == "validation"
    }
    primary = phase8ga._benchmark(inputs)[1]
    transfer = [
        r for r in phase8ga._reserved(inputs)[1] if r["collection"] == phase8ga.TRANSFER
    ]
    rows = []
    for r in primary + transfer:
        if r["split"] != "validation":
            continue
        start, end = _interval(names[r["product_id"]])
        footprint = shape(r["geometry"])
        if not footprint.is_valid or not box(*BOUNDS).covers(footprint):
            raise ValueError("Area outside the search box")
        rows.append(
            dict(
                cohort="benchmark" if r["collection"] == phase8ga.BENCH else "transfer",
                id=r["id"],
                acquisition_group=r["acquisition_group"],
                geographic_group=r["geographic_group"],
                first_row_utc=utc_string(start),
                last_row_utc=utc_string(end),
                footprint=r["geometry"],
            )
        )
    if Counter(r["cohort"] for r in rows) != {"benchmark": 10, "transfer": 8}:
        raise ValueError("Changed validation pool")
    return rows


def days(rows: list[Row]) -> list[str]:
    return sorted({r["first_row_utc"][:10] for r in rows})


def queries(dates: list[str]) -> dict[str, str]:
    """First page of each full-day search, keyed by cache prefix."""
    bounds = ",".join(map(str, BOUNDS))
    result = {}
    for day in dates:
        period = f"{day}T00:00:00Z/{day}T23:59:59.999999Z"
        for name in RADAR:
            result[f"{day}-{name}"] = (
                f"{RADAR_BASE}{name}/items?limit=100&bbox={bounds}&datetime={period}"
            )
        for name in OPTICAL:
            result[f"{day}-{name}"] = (
                f"{OPTICAL_BASE}?collections={name}&bbox={bounds}"
                f"&datetime={period}&limit=200"
            )
    return result


def public(rows: list[Row]) -> Row:
    return dict(
        areas=len(rows),
        area_roster_sha256=digest(rows),
        days=days(rows),
        bounds=list(BOUNDS),
        queries_sha256=digest(queries(days(rows))),
        raw_pages_sha256=SNAPSHOT,
        ice_patrol_sha256={str(k): v for k, v in ice.HASHES.items()},
        time_rule="whole_product_interval",
    )


def _next(page: Row) -> str | None:
    links = [x["href"] for x in page["links"] if x["rel"] == "next"]
    if len(links) > 1:
        raise ValueError("Ambiguous continuation")
    return links[0] if links else None


def _complete(url: str, pages: list[Row]) -> list[Row]:
    """Require every page of a search, ending where the service says it ends."""
    items: list[Row] = []
    optical = url.startswith(OPTICAL_BASE)
    if not pages:
        raise ValueError("Missing catalogue pages")
    expected: str | None = url
    for page in pages:
        rows = page["features"]
        following = _next(page)
        if (
            expected is None
            or page["type"] != "FeatureCollection"
            or not isinstance(rows, list)
            or page["numberReturned"] != len(rows)
        ):
            raise ValueError("Incomplete or extra catalogue page")
        if optical:
            if len(pages) != 1 or page["numberMatched"] != len(rows):
                raise ValueError("Truncated optical search")
            following = None
        else:
            current = [x["href"] for x in page["links"] if x["rel"] == "self"]
            if current != [expected] or (following is None) != (not rows):
                raise ValueError("Broken radar continuation")
            if following and not following.startswith(url + "&page_token="):
                raise ValueError("Changed continuation scope")
        items.extend(rows)
        expected = following
    if expected is not None:
        raise ValueError("Missing terminal page")
    if len({i["id"] for i in items}) != len(items):
        raise ValueError("Repeated product")
    return items


def _span(item: Row) -> tuple[datetime, datetime]:
    props = item["properties"]
    first = parse_utc(props.get("start_datetime") or props["datetime"])
    last = parse_utc(props.get("end_datetime") or props["datetime"])
    if first is None or last is None or first > last:
        raise ValueError("Invalid catalogue clock")
    return first, last


def compare(rows: list[Row], items: list[Row]) -> Row:
    """Same-day overlaps with positive area. A zero gap is only a candidate."""
    gaps: list[float] = []
    touched: set[str] = set()
    enclosed: set[str] = set()
    for item in items:
        start, end = _span(item)
        outer = shape(item["geometry"])
        if not outer.is_valid or outer.is_empty:
            raise ValueError("Invalid catalogue footprint")
        for row in rows:
            first, last = parse_utc(row["first_row_utc"]), parse_utc(
                row["last_row_utc"]
            )
            if first is None or last is None or first >= last:
                raise ValueError("Invalid area interval")
            area = shape(row["footprint"])
            if start.date() != first.date() or not area.intersection(outer).area:
                continue
            touched.add(row["id"])
            if outer.covers(area):
                enclosed.add(row["id"])
            gaps.append(
                max(0.0, (first - end).total_seconds(), (start - last).total_seconds())
            )
    return dict(
        products=len(items),
        overlapping_pairs=len(gaps),
        areas_touched=len(touched),
        areas_enclosed=len(enclosed),
        closest_gap_s=min(gaps, default=None),
        simultaneous_pairs=gaps.count(0.0),
        pairs_within_15_min=sum(g <= 900 for g in gaps),
    )


def near(rows: list[Row], items: list[Row], limit_s: float = 900) -> Row:
    """Areas wholly inside a pass at most 15 minutes away, by product type."""
    kinds: dict[str, set[str]] = {}
    for item in items:
        size = item["properties"].get("spatial_resolution")
        kind = {"rcm-ard": "RCM analysis ready", RADAR[2]: "RADARSAT-2 raw"}.get(
            item["collection"], f"RCM {size} m"
        )
        for row in rows:
            pair = compare([row], [item])
            if pair["areas_enclosed"] and pair["closest_gap_s"] <= limit_s:
                kinds.setdefault(kind, set()).add(row["id"])
    return dict(
        limit_s=limit_s,
        areas=len(set().union(*kinds.values())),
        areas_by_product={k: len(v) for k, v in sorted(kinds.items())},
    )


def _pages(folder: Path, key: str) -> list[Row]:
    pages: list[Row] = []
    while (path := folder / f"{key}-{len(pages)}.json").exists():
        pages.append(json.loads(read_metadata(path)))
    return pages


def catalogue(folder: Path, dates: list[str]) -> dict[str, list[Row]]:
    if folder.resolve() != folder:
        raise ValueError("Indirect catalogue cache")
    files = {p.name: read_metadata(p) for p in sorted(folder.iterdir())}
    if (
        digest({k: hashlib.sha256(v).hexdigest() for k, v in files.items()}) != SNAPSHOT
        or not files
    ):
        raise ValueError("Changed catalogue metadata")
    result: dict[str, list[Row]] = {name: [] for name in RADAR + OPTICAL}
    used = 0
    for key, url in queries(dates).items():
        day, name = key[:10], key[11:]
        pages = _pages(folder, key)
        used += len(pages)
        for item in _complete(url, pages):
            if item["collection"] != name or _span(item)[0].date().isoformat() != day:
                raise ValueError("Unexpected product collection or date")
            result[name].append(item)
    if used != len(files):
        raise ValueError("Unconsumed catalogue pages")
    return result


def sightings(rows: list[Row], folder: Path = IIP) -> Row:
    reports = []
    for year, expected in ice.HASHES.items():
        raw = read_metadata(folder / f"IIP_{year}IcebergSeason.csv")
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Changed Ice Patrol file")
        reports.extend(ice._reports(raw, year)[0])
    return dict(distinct_rows=len(reports), **ice._cohort(rows, reports))


def screen(rows: list[Row], folder: Path = ROOT) -> Row:
    found = catalogue(folder, days(rows))
    benchmark = [r for r in rows if r["cohort"] == "benchmark"]
    transfer = [r for r in rows if r["cohort"] == "transfer"]

    def _group(names: tuple[str, ...]) -> Row:
        items = [i for n in names for i in found[n]]
        return dict(
            by_collection={n: compare(rows, found[n]) for n in names},
            benchmark=compare(benchmark, items),
            transfer=compare(transfer, items),
        )

    return dict(
        pages=len(list(folder.iterdir())),
        radar=_group(RADAR),
        radar_near=near(rows, [i for n in RADAR for i in found[n]]),
        optical=_group(OPTICAL),
        ice_patrol_benchmark=sightings(benchmark),
        images_opened=0,
        verified_visibility_masks=0,
        labels_admitted=0,
    )
