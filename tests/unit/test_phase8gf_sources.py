"""No remote calls, real registry rows, or private imagery in these tests."""

from __future__ import annotations

import base64
import hashlib
import io
import json
import zlib
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase8gf_ais as ais
from agents import phase8gf_swaths as cmr
from agents.hh_hv_offshore import _HEADER
from agents.navigation_timing import _time

Row = dict[str, Any]
DAY = "2026-02-06"


def _window() -> Row:
    return dict(
        id="window",
        first_row_utc=DAY + "T11:00:00Z",
        last_row_utc=DAY + "T11:00:00.8Z",
        center_row_utc=DAY + "T11:00:00.4Z",
        footprint=mapping(box(-56, 54, -55.9, 54.1)),
    )


def _item() -> Row:
    return dict(
        id="a",
        time_start=DAY + "T10:59:00Z",
        time_end=DAY + "T11:04:00Z",
        polygons=[["54 -56 55 -56 55 -55 54 -55 54 -56"]],
        data_center="NSIDC_CPRD",
        collection_concept_id=cmr.COLLECTIONS["MOD29"],
    )


def test_coverage_requires_both_space_and_time() -> None:
    w, g = _window(), _item()
    result = cmr._summarize([w], [(w, g)])
    assert result["windows_with_full_space_and_time_envelope"] == 1
    assert result["minimum_interval_gap_s"] == 0
    late = dict(g, time_start=DAY + "T11:00:03Z")
    result = cmr._summarize([w], [(w, late)])
    assert result["minimum_interval_gap_s"] == 2.2
    assert result["fully_enclosed_windows"] == 1
    assert not result["windows_with_overlapping_intervals"]
    edge = dict(g, polygons=[["54 -55.9 55 -55.9 55 -55 54 -55 54 -55.9"]])
    result = cmr._summarize([w], [(w, edge)])
    assert result["minimum_interval_gap_s"] is None
    assert result["windows_without_intersection"] == 1
    overlap = dict(g, time_start=DAY + "T11:00:00.3Z")
    result = cmr._summarize([w], [(w, overlap)])
    assert result["windows_with_overlapping_intervals"] == 1
    assert result["windows_with_full_space_and_time_envelope"] == 0


def test_catalogue_response_controls() -> None:
    query = cmr.query("MOD29", DAY)
    page: Row = dict(
        query=query, hits=1, page={"feed": {"id": cmr.BASE + query, "entry": [_item()]}}
    )
    assert cmr._entries("MOD29", DAY, page) == [_item()]
    for other in (dict(page, hits=2), dict(page, query="other")):
        with pytest.raises(ValueError, match="incomplete"):
            cmr._entries("MOD29", DAY, other)
    page["page"]["feed"]["entry"][0]["time_end"] = DAY + "T09:00:00Z"
    with pytest.raises(ValueError, match="interval"):
        cmr._entries("MOD29", DAY, page)
    with pytest.raises(ValueError):
        cmr._polygon(dict(polygons=[["1 2 3 4 5 6"]]))


def _row(t: str, token: str = "999999999") -> bytes:
    return (
        f'{token},{DAY} {t},-55.95,54.05,1,1,1,"mock, boat",'
        "IMO1234567,X,1,1,9,4,1,1,A\r\n"
    ).encode()


def test_ais_keeps_unselected_competitors_and_avoids_identity_leakage() -> None:
    raw = (
        _HEADER
        + b"\r\n"
        + _row("10:59:50")
        + _row("11:00:10")
        + _row("11:00:05", "999999998")
    )
    stats, hits = ais._scan(io.BytesIO(raw), DAY, {"999999999"}, [_window()])
    assert stats["rows"] == stats["time_local_fixes"] == 3
    assert stats["nearby_pairs"] == 3 and stats["bracketing_pairs"] == 1
    assert len(hits) == 2
    lead = dict(
        start=_time(DAY + "T11:00:00Z"),
        end=_time(DAY + "T11:01:00Z"),
        token="999999999",
    )
    summary = ais._matches(hits, [lead])
    assert summary["motion_brackets_matched_within_padding"] == 1
    assert summary["identities_with_both_on_one_row"] == 1
    conflict = dict(hits[0], imo="2234567", length=12)
    mixed = ais._matches(hits + [conflict], [lead])
    assert mixed["conflicting_lengths"] == mixed["multiple_imo_tokens"] == 1
    for secret in ("999999999", "1234567", "mock", "54.05"):
        assert secret not in json.dumps([stats, mixed])
    with pytest.raises(ValueError, match="format"):
        ais._scan(io.BytesIO(raw), "2026-02-07", set(), [])
    with pytest.raises(ValueError, match="Empty"):
        ais._scan(io.BytesIO(_HEADER + b"\n"), DAY, set(), [])


def test_register_entry_is_not_an_assignment() -> None:
    table = dict(
        metaData="cp|fs|radio|name|imo|ExtReference|stockAuths|lengthInM|motorMaxKw",
        data="A~B~X~Mock~1234567~F~X~20~7~",
    )
    raw = base64.b64encode(zlib.compress(json.dumps(table).encode(), wbits=-15))
    result = ais._notified(raw, [dict(imo="1234567")])
    assert result["matching_rows_with_length"] == 1
    assert result["dated_mmsi_assignments"] == 0
    assert "1234567" not in json.dumps(result)


def test_changed_local_object(tmp_path: Path) -> None:
    path = tmp_path / "day.zst"
    path.write_bytes(b"mock")
    checksum = hashlib.md5(b"mock", usedforsecurity=False).digest()
    meta = dict(size=4, md5=base64.b64encode(checksum).decode())
    assert ais._verify(path, meta) == hashlib.sha256(b"mock").hexdigest()
    path.write_bytes(b"diff")
    with pytest.raises(ValueError, match="checksum"):
        ais._verify(path, meta)
