"""Phase 8G-B metadata screen. Only the first return value may be published.

Keep all identities until after interpolation. A slow or unclassified contact
can still compete with a moving one. Neither a bracket nor a lack of nearby
reports establishes SAR visibility, vessel identity or reception completeness.
"""

from __future__ import annotations

import csv
import hashlib
import io
from bisect import bisect_left, bisect_right
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from pyproj import Geod
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry

from agents.acquisition import native_acquisition_group
from agents.ais_validation import finite_number, parse_utc, speed_knots, valid_mmsi
from agents.artifacts import REPO_ROOT, digest

Row = dict[str, Any]
ARCHIVE = REPO_ROOT / "data/raw/ais_stream"
GEOD = Geod(ellps="WGS84")
MAX_GAP_S = 240
# The regional heuristic allows 100 m plus 2 m/s of endpoint age, up to 500 m.
MAX_AGE_S = 200
MAX_SPEED_KNOTS = 60.0
COMPETITOR_M = 1000.0


@dataclass(frozen=True, slots=True)
class _Fix:
    time: datetime
    mmsi: str
    lon: float
    lat: float
    speed: float | None
    class_b: bool
    has_length: bool


def _archive(directory: Path) -> tuple[list[_Fix], Row]:
    files = sorted(
        f
        for f in directory.glob("ais_stream_????-??-??.csv")
        if "2026-08-18" <= f.stem[-10:] <= "2026-11-04"
    )
    if not files:
        raise ValueError("Missing daily AIS files")
    commitments = []
    fixes = []
    legacy = 0
    for file in files:
        if file.resolve() != file:
            raise ValueError("Indirect AIS archive path")
        raw = file.read_bytes()
        if not raw.endswith(b"\n"):
            raise ValueError("Incomplete daily AIS file")
        commitments.append((file.name, hashlib.sha256(raw).hexdigest()))
        stream = io.StringIO(raw.decode("utf-8-sig"), newline="")
        for row in csv.DictReader(stream, strict=True):
            when = parse_utc(row["timestamp"], allow_naive=True)
            identity = valid_mmsi(row["mmsi"])
            lon, lat = finite_number(row["lon"]), finite_number(row["lat"])
            if (
                when is None
                or when.date().isoformat() != file.stem[-10:]
                or identity is None
                or lon is None
                or not -180 <= lon <= 180
                or lat is None
                or not -90 <= lat <= 90
            ):
                raise ValueError("Invalid AIS time, identity or position")
            legacy += parse_utc(row["timestamp"]) is None
            fixes.append(
                _Fix(
                    when,
                    str(identity),
                    lon,
                    lat,
                    speed_knots(row["speed_knots"]),
                    row.get("message_type")
                    in ("StandardClassBPositionReport", "ExtendedClassBPositionReport"),
                    (finite_number(row.get("length")) or 0) > 0,
                )
            )
    if not fixes:
        raise ValueError("No AIS observations")
    fixes.sort(key=lambda fix: fix.time)
    return fixes, {
        "daily_csv_files": len(files),
        "daily_csv_sha256": digest(commitments),
        "reports": len(fixes),
        "first_day_utc": fixes[0].time.date().isoformat(),
        "last_day_utc": fixes[-1].time.date().isoformat(),
        "legacy_naive_utc_reports": legacy,
        "distinct_identities": len({f.mmsi for f in fixes}),
        "reports_with_positive_length": sum(f.has_length for f in fixes),
        "class_b_reports": sum(f.class_b for f in fixes),
    }


def _interpolate(
    history: list[_Fix], start: datetime, mid: datetime, end: datetime
) -> Row | None:
    # Same-time conflicts leave the identity ambiguous, even if one fix is
    # inside the footprint. Exact duplicates cannot create a second endpoint.
    by_time = {f.time: f for f in history}
    if len(set(history)) != len(by_time):
        return None
    left = max((t for t in by_time if t < mid), default=None)
    right = min((t for t in by_time if t > mid), default=None)
    if left is None or right is None:
        return None
    gap = (right - left).total_seconds()
    if gap > MAX_GAP_S:
        return None
    a, b = by_time[left], by_time[right]
    azimuth, _, metres = GEOD.inv(a.lon, a.lat, b.lon, b.lat)
    knots = metres / gap * 3600 / 1852
    if not 0 <= knots <= MAX_SPEED_KNOTS:
        return None
    fraction = (mid - left).total_seconds() / gap
    lon, lat, _ = GEOD.fwd(a.lon, a.lat, azimuth, metres * fraction)
    return {
        "lon": float(lon),
        "lat": float(lat),
        "mmsi": a.mmsi,
        "moving": all(f.speed is not None and f.speed >= 1 for f in (a, b)),
        "displacement_moving": knots >= 1,
        "spans": left <= start and right >= end,
        "class_b": a.class_b or b.class_b,
        "has_length": a.has_length or b.has_length,
        "competitors": 0,
    }


def screen(products: list[Row], region: BaseGeometry) -> tuple[Row, list[Row]]:
    """Screen deduplicated slices and return aggregates plus PRIVATE supports.

    Use only bracketing fixes within 200 s of the catalogue midpoint. A gap
    of at most 240 s also puts the nearer fix within 120 s. Count competing
    identities within 1 km on the same slice before any subsequent selection.
    """
    fixes, archive = _archive(ARCHIVE)
    times = [f.time for f in fixes]
    tolerance = timedelta(seconds=MAX_AGE_S)
    supports: list[Row] = []
    seen: set[str] = set()
    for p in products:
        group = native_acquisition_group(p["Name"])
        start = parse_utc(p["ContentDate"]["Start"])
        end = parse_utc(p["ContentDate"]["End"])
        if not group or not start or not end or start >= end or p["Id"] in seen:
            raise ValueError("Invalid or repeated SAR slice")
        seen.add(p["Id"])
        mid = start + (end - start) / 2
        histories: dict[str, list[_Fix]] = defaultdict(list)
        first = bisect_left(times, mid - tolerance)
        last = bisect_right(times, mid + tolerance)
        for fix in fixes[first:last]:
            histories[fix.mmsi].append(fix)
        swath = shape(p["GeoFootprint"])
        if swath.is_empty or not swath.is_valid:
            raise ValueError("Invalid SAR footprint")
        current: list[Row] = []
        for history in histories.values():
            row = _interpolate(history, start, mid, end)
            if row is None:
                continue
            position = Point(row["lon"], row["lat"])
            if not (region.covers(position) and swath.covers(position)):
                continue
            row.update(id=p["Id"], group=group, mode=p["Name"].split("_")[3])
            for other in current:
                _, _, dist = GEOD.inv(
                    row["lon"], row["lat"], other["lon"], other["lat"]
                )
                if dist <= COMPETITOR_M:
                    row["competitors"] += 1
                    other["competitors"] += 1
            current.append(row)
        supports.extend(current)
    pairs = {(r["group"], r["mmsi"]) for r in supports}
    repeats = Counter(identity for _, identity in pairs)
    return {
        "archive": archive,
        "slices_screened": len(products),
        "slices_with_support": len({r["id"] for r in supports}),
        "groups_with_support": len({r["group"] for r in supports}),
        "bracketed_supports": len(supports),
        "supports_by_mode": dict(Counter(r["mode"] for r in supports)),
        "distinct_group_identity_pairs": len(pairs),
        "distinct_supported_identities": len(repeats),
        "identities_in_multiple_groups": sum(n > 1 for n in repeats.values()),
        "supports_with_competitor_1km": sum(r["competitors"] > 0 for r in supports),
        "class_b_on_either_endpoint": sum(r["class_b"] for r in supports),
        "positive_length_on_either_endpoint": sum(r["has_length"] for r in supports),
        "both_endpoints_at_least_1kn": sum(r["moving"] for r in supports),
        "displacement_at_least_1kn": sum(r["displacement_moving"] for r in supports),
        "spanning_whole_slice": sum(r["spans"] for r in supports),
        "moving_and_spanning": sum(r["moving"] and r["spans"] for r in supports),
        "small_vessel_confirmations": 0,
        "identity_verified": False,
        "labels_admitted": 0,
    }, supports
