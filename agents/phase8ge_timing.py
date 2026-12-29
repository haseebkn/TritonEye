"""Private evaluation footprints and UTC sampling clocks for reference searches.

Only the published commitments, the two frozen plans and HH/HV annotation
XML are read. The line clock gives a nominal sample time. Target position,
motion and geolocation error need separate evidence.
"""

from __future__ import annotations

import hashlib
import json
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from agents import phase8ga, phase8gb, phase8gc, phase8gd, phase8gd_plan
from agents.ais_validation import utc_string
from agents.artifacts import digest
from agents.hh_hv_native import _element, _text
from agents.hh_hv_shoreline import _grid
from agents.navigation_timing import _time
from agents.phase8gc_halo import RADIUS, READ, SIDE
from agents.public_cache import read_metadata

Row = dict[str, Any]


def _sample(start: datetime, interval: str, index: int) -> datetime:
    try:
        step = Decimal(interval)
    except InvalidOperation as error:
        raise ValueError("Invalid radar line clock") from error
    if not step.is_finite() or not Decimal("0.001") < step < Decimal("0.002"):
        raise ValueError("Invalid radar line clock")
    # Round once at the absolute scene row, never accumulate a rounded interval.
    return start + timedelta(microseconds=round(index * step * 1_000_000))


def row_time(row: Row, index: int) -> datetime:
    """UTC of an evaluation row in [0, 511], relative to the top of the crop."""
    if type(index) is not int or not 0 <= index < SIDE:
        raise ValueError("Expected a zero-based evaluation row")
    return _sample(
        _time(row["product_first_row_utc"]),
        row["line_interval_s"],
        row["evaluation_xywh"][1] + index,
    )


def _band(
    folder: Path, entry: Row, pol: str
) -> tuple[bytes, tuple[datetime, str, int, int]]:
    key = "annotation/iw-" + pol.lower() + ".xml"
    path = folder / key
    if path.resolve() != path:
        raise ValueError("Indirect radar annotation")
    raw = read_metadata(path)
    if hashlib.sha256(raw).hexdigest() != entry["archive"]["annotation_sha256"][key]:
        raise ValueError("Changed radar annotation")
    rows, cols, _ = _grid(raw)
    doc = ET.fromstring(raw.decode("utf-8-sig"))
    header = _element(doc, "adsHeader")
    info = _element(doc, "imageAnnotation/imageInformation")
    start = _time(_text(info, "productFirstLineUtcTime"))
    stop = _time(_text(info, "productLastLineUtcTime"))
    step = _text(info, "azimuthTimeInterval")
    if (
        _text(header, "polarisation") != pol
        or _time(_text(header, "startTime")) != start
        or _time(_text(header, "stopTime")) != stop
        or abs(_sample(start, step, rows[-1]) - stop) > timedelta(microseconds=2)
    ):
        raise ValueError("Inconsistent annotated radar clock")
    return raw, (start, step, cols[-1] + 1, rows[-1] + 1)


def _window(root: Path, cohort: str, entry: Row) -> Row:
    product = entry["product_id"] if cohort == "transfer" else entry["id"]
    folder = root / "archive" / entry["group"] / product
    hh, timing = _band(folder, entry, "HH")
    hv, other = _band(folder, entry, "HV")
    if timing != other or _grid(hh) != _grid(hv):
        raise ValueError("Unregistered HH/HV clocks or grids")
    start, step, width, height = timing
    crop = entry["evaluation_xywh"]
    x, y, w, h = crop
    if (
        any(type(v) is not int for v in crop)
        or (w, h) != (SIDE, SIDE)
        or min(x, y) < RADIUS
        or x + w + RADIUS > width
        or y + h + RADIUS > height
        or entry["context_xywh"] != [x - RADIUS, y - RADIUS, READ, READ]
    ):
        raise ValueError("Changed evaluation or context bounds")
    area = phase8gb._grid_polygon(hh, crop, 0)
    row: Row = dict(
        cohort=cohort,
        id=entry["id"],
        group=entry["group"],
        zone=entry["zone"],
        evaluation_xywh=crop,
        product_first_row_utc=utc_string(start),
        line_interval_s=step,
        footprint=dict(
            type="Polygon", coordinates=[[list(p) for p in area.exterior.coords]]
        ),
    )
    row.update(
        first_row_utc=utc_string(row_time(row, 0)),
        center_row_utc=utc_string(row_time(row, SIDE // 2)),
        last_row_utc=utc_string(row_time(row, SIDE - 1)),
    )
    if cohort == "labrador" and _time(entry["center_row_utc"]) != row_time(
        row, SIDE // 2
    ):
        raise ValueError("Changed 8G-C centre line time")
    return row


def _summary(rows: list[Row]) -> Row:
    spans = [
        round((row_time(r, SIDE - 1) - row_time(r, 0)).total_seconds() * 1_000_000)
        for r in rows
    ]
    return dict(
        windows=len(rows),
        acquisitions=len({r["group"] for r in rows}),
        months_utc=sorted(
            {r[k][:7] for r in rows for k in ("first_row_utc", "last_row_utc")}
        ),
        min_first_to_last_us=min(spans),
        max_first_to_last_us=max(spans),
        private_windows_sha256=digest(rows),
    )


def extract() -> tuple[Row, list[Row]]:
    """Return a shareable summary and private evaluation-window records."""
    frozen = phase8ga._read(phase8gd_plan.PLAN)
    if digest(frozen) != phase8gd.READ_PLAN:
        raise ValueError("Changed 8G-D read plan")
    summary: Row = dict(
        read_plan_sha256=phase8gd.READ_PLAN,
        evaluation_rows=SIDE,
        center_row_index=SIDE // 2,
    )
    rows = []
    for cohort, root, filename in (
        ("transfer", phase8gd_plan.ROOT, "transfer_plan.json"),
        ("labrador", phase8gc.ROOT, "acquisition_plan.json"),
    ):
        plan = phase8ga._read(root / filename)
        if digest(plan) != frozen["public"][cohort + "_plan_sha256"]:
            raise ValueError("Changed private acquisition plan")
        windows = [_window(root, cohort, entry) for entry in plan["entries"]]
        stats = _summary(windows)
        if (
            stats["windows"] != frozen[cohort]["windows"]
            or stats["acquisitions"] != frozen[cohort]["passes"]
            or len({r["id"] for r in windows}) != len(windows)
        ):
            raise ValueError("Unexpected reference roster")
        summary[cohort] = stats
        rows.extend(windows)
    return summary, rows


if __name__ == "__main__":
    print(json.dumps(extract()[0], sort_keys=True, indent=2))
