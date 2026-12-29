"""Point sightings only. Preserve source dependence and count no verified area."""

from __future__ import annotations

import csv
import hashlib
import io
import math
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from pyproj import Geod
from shapely.geometry import Point, shape
from shapely.ops import nearest_points

from agents.artifacts import digest
from agents.navigation_timing import _time
from agents.public_cache import read_metadata

Row = dict[str, Any]
HASHES = {
    2025: "bb394ece1e947be7adede5b85a3df5e1f044abf1948d7a7092b1512120893a4f",
    2026: "aa516c8305045f144d92592c9ff6e0739968693c7c0f4a3d1eceb882b1f6dd88",
}
HEADER = (
    "ICEBERG_YEAR,ICEBERG_NUMBER,SIGHTING_DATE,SIGHTING_TIME,SIGHTING_LATITUDE,"
    "SIGHTING_LONGITUDE,SIGHTING_METHOD,SIZE,SHAPE,SOURCE"
)
GEOD = Geod(ellps="WGS84")


def _reports(raw: bytes, year: int) -> tuple[list[Row], int]:
    reader = csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline=""), strict=True)
    if year not in HASHES or next(reader, None) != HEADER.split(","):
        raise ValueError("Unexpected Ice Patrol edition")
    rows = []
    seen = set()
    # These two editions use different year formats. The season is not the date.
    fmt = "%m/%d/%y" if year == 2025 else "%m/%d/%Y"
    duplicates = 0
    for fields in reader:
        if len(fields) != 10 or not all(x.strip() for x in fields):
            raise ValueError("Missing sighting fields")
        season, _, day, clock, lat, lon, method, _, _, _ = fields
        when = datetime.strptime(day, fmt).replace(tzinfo=UTC)
        x, y = float(lon), float(lat)
        if (
            season != str(year)
            or when.year not in (year - 1, year)
            or not (len(clock) == 4 and clock.isascii() and clock.isdigit())
            or not (-180 <= x < 0 and 0 < y <= 90)
        ):
            raise ValueError("Unexpected sighting time or position")
        when = when.replace(hour=int(clock[:2]), minute=int(clock[2:]))
        key = tuple(fields)
        if key in seen:
            duplicates += 1
            continue
        seen.add(key)
        rows.append(dict(when=when, point=Point(x, y), method=method))
    if not rows:
        raise ValueError("Empty Ice Patrol season")
    return rows, duplicates


def _cohort(windows: list[Row], sightings: list[Row]) -> Row:
    """Count window-report pairs, not independent objects or negative examples."""
    same_day = nearby = inside = same_minute = visual = 0
    distances = []
    for row in windows:
        first = _time(row["first_row_utc"])
        last = _time(row["last_row_utc"])
        footprint = shape(row["footprint"])
        if first >= last or not footprint.is_valid or footprint.area <= 0:
            raise ValueError("Invalid evaluation interval or footprint")
        for obs in sightings:
            when = obs["when"]
            day = first.date() <= when.date() <= last.date()
            # Expand a sighting to its recorded UTC minute for discovery only.
            end = when + timedelta(minutes=1)
            near_time = when <= last + timedelta(hours=1) and end > first - timedelta(
                hours=1
            )
            if not (day or near_time):
                continue
            p = obs["point"]
            edge, _ = nearest_points(footprint, p)
            distance = float(GEOD.inv(p.x, p.y, edge.x, edge.y)[2])
            if day:
                same_day += 1
                distances.append(distance)
                inside += int(footprint.covers(p))
            if near_time and distance <= 3900:
                nearby += 1
                visual += int(obs["method"] in {"VIS", "R/V"})
            if when <= last and end > first and footprint.covers(p):
                same_minute += 1
    return dict(
        windows=len(windows),
        same_day_pairs=same_day,
        nearest_same_day_approx_m=math.floor(min(distances)) if distances else None,
        same_day_inside_pairs=inside,
        inside_matching_minute_pairs=same_minute,
        within_hour_and_3900m_pairs=nearby,
        visual_or_radar_visual_subset=visual,
    )


def screen(rows: list[Row], folder: Path) -> Row:
    sightings = []
    seasons = {}
    for year, expected in HASHES.items():
        path = folder / f"IIP_{year}IcebergSeason.csv"
        if path.resolve() != path:
            raise ValueError("Indirect sightings archive")
        raw = read_metadata(path)
        if hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("Changed Ice Patrol file")
        records, duplicates = _reports(raw, year)
        sightings.extend(records)
        seasons[str(year)] = dict(
            sha256=expected,
            input_rows=len(records) + duplicates,
            exact_duplicates=duplicates,
        )
    return dict(
        database="G00807 v1",
        seasons=seasons,
        distinct_rows=len(sightings),
        **{
            cohort: _cohort([w for w in rows if w["cohort"] == cohort], sightings)
            for cohort in ("transfer", "labrador")
        },
        reference_windows_sha256=digest(rows),
        independently_measured_water_km2=0,
        labels_admitted=0,
    )
