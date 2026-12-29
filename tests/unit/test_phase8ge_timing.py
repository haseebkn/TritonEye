"""Synthetic radar timing and footprint checks without private plans or pixels."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import shape

from agents import phase8ga, phase8gd, phase8gd_plan
from agents import phase8ge_timing as timing
from agents.artifacts import digest

Row = dict[str, Any]
START = datetime(2026, 2, 1, 23, 59, 59, 810000, tzinfo=UTC)


def _annotation(pol: str, interval: str, *, shifted: bool = False) -> bytes:
    first = START.replace(tzinfo=None)
    stop = first + timedelta(seconds=float(interval) * 999)
    grid = "".join(
        f"<geolocationGridPoint><line>{y}</line><pixel>{x}</pixel>"
        f"<longitude>{-54 + (x + int(shifted)) / 10000}</longitude>"
        f"<latitude>{50 + y / 10000}</latitude></geolocationGridPoint>"
        for y in (0, 999)
        for x in (0, 999)
    )
    return (
        f"<product><adsHeader><polarisation>{pol}</polarisation>"
        f"<startTime>{first.isoformat()}</startTime><stopTime>{stop.isoformat()}</stopTime>"
        "</adsHeader><imageAnnotation><imageInformation>"
        f"<productFirstLineUtcTime>{first.isoformat()}</productFirstLineUtcTime>"
        f"<productLastLineUtcTime>{stop.isoformat()}</productLastLineUtcTime>"
        f"<azimuthTimeInterval>{interval}</azimuthTimeInterval>"
        "<numberOfLines>1000</numberOfLines><numberOfSamples>1000</numberOfSamples>"
        "</imageInformation></imageAnnotation><geolocationGrid>"
        f'<geolocationGridPointList count="4">{grid}</geolocationGridPointList>'
        "</geolocationGrid></product>"
    ).encode()


def _write(root: Path, entry: Row, pol: str, xml: bytes) -> None:
    name = "annotation/iw-" + pol.lower() + ".xml"
    path = root / "archive" / entry["group"] / entry["id"] / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(xml)
    entry["archive"]["annotation_sha256"][name] = hashlib.sha256(xml).hexdigest()


@pytest.fixture
def entry(tmp_path: Path) -> Row:
    row: Row = dict(
        id="private-product",
        group="private-group",
        zone="coastal",
        archive=dict(annotation_sha256={}),
        evaluation_xywh=[200, 100, 512, 512],
        context_xywh=[170, 70, 572, 572],
        center_row_utc=(START + timedelta(microseconds=534089)).isoformat(),
    )
    for pol in ("HH", "HV"):
        _write(tmp_path, row, pol, _annotation(pol, "0.00150025"))
    return row


def test_line_clock_uses_absolute_row_and_evaluation_polygon(
    tmp_path: Path, entry: Row
) -> None:
    row = timing._window(tmp_path, "labrador", entry)
    assert row["first_row_utc"] == "2026-02-01T23:59:59.960025Z"
    assert row["center_row_utc"] == "2026-02-02T00:00:00.344089Z"
    assert row["last_row_utc"] == "2026-02-02T00:00:00.726653Z"
    assert timing.row_time(row, 3) == START + timedelta(microseconds=154526)
    assert shape(row["footprint"]).bounds == pytest.approx(
        (-53.98005, 50.00995, -53.92885, 50.06115), abs=1e-10, rel=0
    )
    stats = timing._summary([row])
    assert stats["min_first_to_last_us"] == stats["max_first_to_last_us"] == 766628
    assert stats["private_windows_sha256"] == digest([row])
    assert stats["months_utc"] == ["2026-02"]
    assert all(
        value not in json.dumps(stats)
        for value in (
            "private-product",
            "private-group",
            "53.98",
            "coordinates",
            "23:59:59",
        )
    )
    invalid: list[Any] = [-1, 512, True, 12.2]
    for out_of_bounds in invalid:
        with pytest.raises(ValueError, match="zero-based"):
            timing.row_time(row, out_of_bounds)


def test_private_xml_and_planned_center_are_bound(tmp_path: Path, entry: Row) -> None:
    entry["center_row_utc"] = START.isoformat()
    with pytest.raises(ValueError, match="centre"):
        timing._window(tmp_path, "labrador", entry)
    entry["archive"]["annotation_sha256"]["annotation/iw-hv.xml"] = "f" * 64
    with pytest.raises(ValueError, match="Changed radar annotation"):
        timing._window(tmp_path, "labrador", entry)


def test_unchanged_evaluation_extent_required(tmp_path: Path, entry: Row) -> None:
    entry["product_id"] = entry["id"]
    entry["id"] = "transfer-window"
    assert timing._window(tmp_path, "transfer", entry)["id"] == entry["id"]
    entry["context_xywh"][0] -= 1
    with pytest.raises(ValueError, match="bounds"):
        timing._window(tmp_path, "transfer", entry)
    entry["context_xywh"] = [170, 470, 572, 572]
    entry["evaluation_xywh"] = [200, 500, 512, 512]
    with pytest.raises(ValueError, match="bounds"):
        timing._window(tmp_path, "transfer", entry)


@pytest.mark.parametrize("step,shift", [("0.00150030", False), ("0.00150025", True)])
def test_different_band_clocks_or_grids(
    tmp_path: Path, entry: Row, step: str, shift: bool
) -> None:
    _write(tmp_path, entry, "HV", _annotation("HV", step, shifted=shift))
    with pytest.raises(ValueError, match="Unregistered"):
        timing._window(tmp_path, "labrador", entry)


def test_frozen_plan_checked_before_opening_annotations(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    initial: Row = dict(public=dict(transfer_plan_sha256=digest({"entries": []})))

    def source(path: Path) -> Row:
        if path == phase8gd_plan.PLAN:
            return initial
        assert path == phase8gd_plan.ROOT / "transfer_plan.json"
        return dict(entries=[{}])

    monkeypatch.setattr(phase8ga, "_read", source)
    with pytest.raises(ValueError, match="read plan"):
        timing.extract()
    monkeypatch.setattr(phase8gd, "READ_PLAN", digest(initial))
    with pytest.raises(ValueError, match="private acquisition plan"):
        timing.extract()
