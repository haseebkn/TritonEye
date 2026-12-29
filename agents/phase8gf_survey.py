"""Offline survey intake for the four development-only Labrador visits.

One record describes a continuously observable area throughout a closed UTC
interval. Split changing visibility into separate records. Source hashes and
independence declarations require external verification before adjudication.
"""

from __future__ import annotations

import math
import re
from datetime import datetime, timedelta
from typing import Any, NamedTuple

from shapely import STRtree, union_all
from shapely.errors import GEOSException
from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from agents import phase8gb
from agents.ais_validation import parse_utc
from agents.artifacts import digest

Row = dict[str, Any]
WINDOWS = "40099fe230582ff6206dcc4ecae929ae91a64a2c8c2a24a44bfa05972159bc86"
WATER_KM2 = 105.5070
FIELDS = (
    "source",
    "source_sha256",
    "licence",
    "permitted",
    "lineage",
    "independent",
    "independence_basis",
    "start_utc",
    "end_utc",
    "uncertainty_s",
    "footprint",
    "visible",
    "visibility_limits",
)


def public() -> Row:
    return dict(
        schema="tritoneye.phase8gf.survey.v1",
        labrador_windows_sha256=WINDOWS,
        required_fields=list(FIELDS),
        water_km2=WATER_KM2,
        geography="WGS84 Polygon or MultiPolygon, longitude then latitude",
        time="Continuous visibility from first through last radar row, padded "
        "on both sides by the combined worst-case clock uncertainty",
        aggregation="Union visible masks per visit and intersect mapped water",
        independent_verification_required=True,
        automatic_label_admission=False,
        regional_scoring=False,
    )


def _polygon(data: Row) -> BaseGeometry:
    if (
        not isinstance(data, dict)
        or "crs" in data
        or data.get("type") not in ("Polygon", "MultiPolygon")
    ):
        raise ValueError("Expected WGS84 area geometry")
    area = shape(data)
    west, south, east, north = area.bounds
    if (
        not area.is_valid
        or not area.area
        or area.has_z
        or not -180 <= west < east <= 180
        or not -90 <= south < north <= 90
        or east - west >= 180
    ):
        raise ValueError("Invalid or ambiguous survey geometry")
    return area


class _Mask(NamedTuple):
    start: datetime
    end: datetime
    visible: BaseGeometry


def _documented(value: Any) -> bool:
    return isinstance(value, str) and value.strip().casefold() not in {
        "",
        "unknown",
        "unverified",
        "n/a",
        "tbd",
    }


def _mask(record: Row, radar_ids: set[str]) -> _Mask | None:
    if not record.keys() >= set(FIELDS):
        return None
    lineage = record["lineage"]
    if (
        record["permitted"] is not True
        or record["independent"] is not True
        or not isinstance(lineage, list)
        or not lineage
        or not isinstance(record["source_sha256"], str)
        or not re.fullmatch("[a-fA-F0-9]{64}", record["source_sha256"])
    ):
        return None
    sources = [record["source"], *lineage]
    if not all(
        _documented(v)
        for v in (
            *sources,
            record["licence"],
            record["visibility_limits"],
            record["independence_basis"],
        )
    ):
        return None
    # Reject known product and acquisition references even if independence
    # was asserted. An unrecognised alias still needs a human provenance check.
    if any(
        ref in value.casefold().replace("-", "")
        for ref in radar_ids
        for value in sources
    ):
        return None
    try:
        start, end = parse_utc(record["start_utc"]), parse_utc(record["end_utc"])
        seconds = record["uncertainty_s"]
        if (
            start is None
            or end is None
            or type(seconds) not in (int, float)
            or not math.isfinite(seconds)
            or seconds < 0
        ):
            return None
        margin = timedelta(microseconds=math.ceil(seconds * 1e6))
        if start + margin >= end - margin:
            return None
        visible = _polygon(record["visible"])
        if not _polygon(record["footprint"]).covers(visible):
            return None
        return _Mask(start + margin, end - margin, visible)
    except (ValueError, KeyError, TypeError, IndexError, OverflowError, GEOSException):
        return None


def screen(rows: list[Row], records: list[Row], land: STRtree) -> Row:
    """Use phase8ge_timing.extract rows and the pinned phase8gb land index."""
    windows = [r for r in rows if r["cohort"] == "labrador"]
    if len(windows) != 4 or digest(windows) != WINDOWS:
        raise ValueError("Changed Labrador observations")
    radar_ids = {
        w[key].casefold().replace("-", "") for key in ("group", "id") for w in windows
    }
    masks = [m for r in records if (m := _mask(r, radar_ids)) is not None]
    areas = []
    for window in windows:
        first, last = parse_utc(window["first_row_utc"]), parse_utc(
            window["last_row_utc"]
        )
        if first is None or last is None or first >= last:
            raise ValueError("Invalid radar interval")
        footprint = _polygon(window["footprint"])
        water = footprint.difference(
            union_all(land.geometries.take(land.query(footprint)))
        )
        total = phase8gb._area(water)
        if total <= 0:
            raise ValueError("Missing mapped water")
        visibility = union_all(
            [m.visible for m in masks if m.start <= first and m.end >= last]
        )
        # A full overlay can introduce new vertices on a geodesic boundary.
        overlap = (
            total
            if visibility.covers(water)
            else phase8gb._area(water.intersection(visibility))
        )
        areas.append((total, min(total, overlap)))
    water_m2, covered_m2 = map(math.fsum, zip(*areas, strict=True))
    if round(water_m2 / 1e6, 4) != WATER_KM2:
        raise ValueError("Changed Labrador mapped-water denominator")
    return dict(
        windows=len(windows),
        records=len(records),
        usable_masks=len(masks),
        windows_with_candidate_water=sum(v > 0 for _, v in areas),
        water_km2=WATER_KM2,
        candidate_water_km2=round(covered_m2 / 1e6, 4),
        candidate_fraction=round(covered_m2 / water_m2, 6),
        independently_measured_water_km2=0,
        labels_admitted=0,
        regional_scoring=False,
    )
