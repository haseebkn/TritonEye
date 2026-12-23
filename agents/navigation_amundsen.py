"""Offline CCGS Amundsen navigation cross-check of archived June 2024 VV/VH passes.

Use --queries to list the five public ERDDAP CSV requests. Keep downloads
and private results under the ignored amundsen directory. No images or labels.
"""

import argparse
import csv
import hashlib
import io
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from agents.acquisition import unique_acquisitions
from agents.ais_validation import finite_number, parse_utc, utc_string
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_expansion import _group, _pages, _stem
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, _footprint
from agents.public_navigation import ROOT as ROOT
from agents.public_navigation import _json as _json
from agents.public_tracks import Fix
from agents.track_geometry import covers, distance_m
from agents.voyage_overlap import MAX_SPEED_M_S, screen

OUTPUT = ROOT / "amundsen"
EXPANSION = "f911a139ea3a70627ac2962f45f69da888c6a78b3e43abe02635585b370f374b"
RECEIPT = REPO_ROOT / "docs/evidence/navigation_expansion_20261212.json"
ENDPOINT = "https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.csv"
FIELDS = ["time", "latitude", "longitude", "Speed", "GPS"]
UNITS = ["UTC", "degrees_north", "degrees_east", "knots", "1"]
# All archived June VV/VH groups within the 2024 Leg 1 navigation file dates.
DAYS = ("20240617", "20240619", "20240621", "20240624", "20240626")
SECOND = timedelta(seconds=1)
Row = dict[str, Any]
Samples = dict[datetime, tuple[Fix, int | None]]


def _catalogue() -> tuple[Row, dict[str, list[Row]]]:
    """Bind the exact archived catalogue and regional geometry before filtering."""
    base = ROOT / "expansion"
    public = json.loads(read_metadata(RECEIPT))
    local = json.loads(read_metadata(base / "runs" / EXPANSION / "private.json"))
    pages, sha = _pages(base / "catalogue.json")
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    if (
        digest(public) != EXPANSION
        or digest(local) != public["private_evidence_sha256"]
        or sha != local["catalogue_bundle_sha256"]
        or digest(area) != public["area_sha256"]
    ):
        raise ValueError("Changed public navigation inputs")
    records = pages["MSM129_2"]["page"]["value"]
    by_day = {
        day: [r for r in records if r["Name"].startswith("S1A_IW_GRDH_1SDV_" + day)]
        for day in DAYS
    }
    if any(len({_group(r) for r in rows}) != 1 for rows in by_day.values()):
        raise ValueError("Expected a single native VV/VH acquisition per query")
    if len({_group(rows[0]) for rows in by_day.values()}) != len(DAYS):
        raise ValueError("Repeated native acquisition across queries")
    return area, by_day


def _interval(record: Row) -> tuple[datetime, datetime]:
    start = parse_utc(record["ContentDate"]["Start"])
    end = parse_utc(record["ContentDate"]["End"])
    if not start or not end or not start < end <= start + 120 * SECOND:
        raise ValueError("Invalid satellite interval")
    return start.replace(microsecond=0), end.replace(microsecond=0) + SECOND * bool(
        end.microsecond
    )


def _query(records: list[Row]) -> tuple[datetime, datetime, str]:
    spans = [_interval(r) for r in records]
    start = min(a for a, _ in spans) - 2 * SECOND
    end = max(b for _, b in spans) + 2 * SECOND
    url = (
        f"{ENDPOINT}?{','.join(FIELDS)}"
        f"&time%3E={utc_string(start)}&time%3C={utc_string(end)}"
    )
    return start, end, url


def _navigation(data: bytes, start: datetime, end: datetime) -> tuple[Samples, Row]:
    """Preserve positions with unknown GPS provenance for geometry checks only."""
    rows = csv.reader(io.StringIO(data.decode("utf-8-sig"), newline=""), strict=True)
    if next(rows, None) != FIELDS or next(rows, None) != UNITS:
        raise ValueError("Unexpected ERDDAP columns or units")
    previous = start - SECOND
    fixes: Samples = {}
    n = 0
    for n, row in enumerate(rows, 1):
        if len(row) != len(FIELDS):
            raise ValueError("Malformed ERDDAP row")
        timestamp = parse_utc(row[0])
        if (
            timestamp is None
            or not row[0].endswith("Z")
            or timestamp.microsecond
            or not previous < timestamp <= end
        ):
            raise ValueError("Invalid, repeated or out-of-window navigation second")
        previous = timestamp
        if any(v in {"NaN", ""} for v in row[1:4]):
            continue
        lat, lon, speed, gps = map(finite_number, row[1:])
        if (
            lat is None
            or not -90 <= lat <= 90
            or lon is None
            or not -180 <= lon <= 180
            or speed is None
            or not 0 <= speed * 1852 / 3600 <= MAX_SPEED_M_S
            or (row[4] not in {"NaN", ""} and gps not in (0, 1))
        ):
            raise ValueError("Invalid navigation coordinates, speed or GPS source")
        fixes[timestamp] = (Fix(timestamp, lon, lat), None if gps is None else int(gps))
    if not n:
        raise ValueError("Empty ERDDAP response")
    expected = (end - start) // SECOND + 1
    return fixes, {
        "expected_seconds": expected,
        "reported_rows": n,
        "missing_seconds": expected - n,
        "incomplete_rows": n - len(fixes),
        "position_fixes": len(fixes),
        "unknown_gps_source": sum(source is None for _, source in fixes.values()),
        "pos_mv": sum(source == 1 for _, source in fixes.values()),
        "cnav": sum(source == 0 for _, source in fixes.values()),
    }


def _slice(record: Row, fixes: Samples, area: Row) -> tuple[str, Row | None]:
    """Keep source-unverified overlaps separate even with complete positions."""
    start, end = _interval(record)
    support = [
        fixes.get(start + i * SECOND) for i in range((end - start) // SECOND + 1)
    ]
    samples = [p for p in support if p is not None]
    if len(samples) != len(support):
        return "navigation_gap", None
    sources = {source for _, source in samples}
    points = [f for f, _ in samples]
    counts, hits = screen(points, [record], area)
    if not hits:
        return next(k for k, n in counts["excluded"].items() if n), None
    hit = hits[0]
    if hit["classification"] != "interior":
        return "edge", hit
    if any(
        not covers(area, f.lon, f.lat)
        or not covers(record["GeoFootprint"], f.lon, f.lat)
        or distance_m(hit["lon"], hit["lat"], f.lon, f.lat) > hit["movement_buffer_m"]
        for f in points
    ):
        return "edge", hit
    if None in sources:
        return "interior_unknown_source", hit
    if len(sources) > 1:
        return "source_change", hit
    return "interior", hit


def assess() -> tuple[Row, Row]:
    area, by_day = _catalogue()
    totals: Counter[str] = Counter()
    outcomes: Counter[str] = Counter()
    days: Row = {}
    for day, records in by_day.items():
        start, end, url = _query(records)
        data = read_metadata(OUTPUT / f"{day}.csv", limit=128 * 1024)
        fixes, counts = _navigation(data, start, end)
        products = unique_acquisitions(records, footprint_validator=_footprint)
        results = []
        variants: dict[str, set[str]] = {}
        for item in products:
            status, candidate = _slice(item, fixes, area)
            outcomes[status] += 1
            variants.setdefault(_stem(item), set()).add(status)
            results.append({"id": item["Id"], "status": status, "candidate": candidate})
        consensus = any(v == {"interior"} for v in variants.values())
        spatial = any(
            v <= {"interior", "interior_unknown_source", "source_change"}
            for v in variants.values()
        )
        totals.update(counts)
        totals.update(
            catalogue_records=len(records),
            aliases_removed=len(records) - len(products),
            retained_slices=len(products),
            interior_geometry_datatakes=int(spatial),
            candidate_datatakes=int(consensus),
            variant_disagreements=sum(len(v) > 1 for v in variants.values()),
            datatakes=len({_group(p) for p in products}),
            fixes_in_region=sum(covers(area, f.lon, f.lat) for f, _ in fixes.values()),
        )
        days[day] = {
            "url": url,
            "csv_sha256": hashlib.sha256(data).hexdigest(),
            "navigation": counts,
            "slices": results,
            "unanimous_interior_slice": spatial,
            "single_known_source_interior_slice": consensus,
        }
    private = {"expansion_run": EXPANSION, "queries": days}
    return {
        "schema": "tritoneye.navigation_amundsen.v1",
        "status": "metadata_only",
        "expansion_run": EXPANSION,
        "private_evidence_sha256": digest(private),
        "source": "Amundsen Science, CCGS Amundsen NAV, June 2024 Leg 1",
        "doi": "10.5884/12447",
        "license": "CC-BY-4.0",
        "polarization": "VV/VH",
        "queries": len(days),
        "totals": dict(totals),
        "slice_outcomes": dict(outcomes),
        "identity_verified": False,
        "imagery_cleared": False,
        "training_approved": False,
        "evaluation_approved": False,
        "labels_admitted": 0,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--queries", action="store_true", help="Print public CSV requests only"
    )
    mode.add_argument("--verify", type=Path, help="Reproduce both records offline")
    args = parser.parse_args(argv)
    try:
        if args.queries:
            for day, rows in _catalogue()[1].items():
                print(f"{day}.csv {_query(rows)[2]}")
            return 0
        public, private = assess()
        key = digest(public)
        folder = OUTPUT / "runs" / key
        for name, obj in (("private", private), ("public_summary", public)):
            path = folder / f"{name}.json"
            if args.verify is None:
                publish_once(path, _json(obj))
            elif read_metadata(path) != _json(obj):
                raise ValueError("Saved evidence differs from replay")
        if (
            args.verify is not None
            and digest(json.loads(read_metadata(args.verify))) != key
        ):
            raise ValueError("Aggregate differs from replay")
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": args.verify is not None,
                    **public["totals"],
                    "outcomes": public["slice_outcomes"],
                }
            )
        )
        return 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        csv.Error,
    ) as exc:
        print(f"Amundsen review incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
