"""Synthetic historical size records cannot establish a current hull length."""

from __future__ import annotations

import hashlib
import json
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_vv_external as external
from agents import phase8gc_size as size
from agents.artifacts import digest
from agents.hh_hv_offshore import _HEADER

DAY = date(2025, 1, 1)
ID = "123456789"


def _record(key: str, length: str) -> bytes:
    return (
        f'{key},{DAY} 15:00:00,-80,27,0,90,90,"SHIP, A",0,x,20,0,{length},8,0,0,A\n'
    ).encode()


def _bracket(moving: bool) -> dict[str, Any]:
    return {"mmsi": ID, "moving": moving, "displacement_moving": True, "spans": True}


def test_calendar_and_mmsi_do_not_verify_size(tmp_path: Path) -> None:
    path = tmp_path / "archive.csv"
    body = (
        _HEADER
        + b"\n"
        + _record(ID, "10")
        + _record(ID, "11")
        + _record(ID, "10")
        + _record("234567891", "90")
        + _record("987654321", "NaN")
    )
    path.write_bytes(body)
    history: size.History = {}
    assert size._daily(path, DAY, {ID.encode(), b"987654321"}, history) == (
        5,
        4,
        hashlib.sha256(body).hexdigest(),
    )
    assert history == {ID: {10.0, 11.0}, "987654321": set()}
    result = size._summary([_bracket(True), _bracket(False)], history)
    assert result["tokens_with_conflicting_lengths"] == 1
    assert result["brackets_with_historical_length"] == 2
    assert result["motion_brackets_with_historical_length"] == 1
    assert result["independently_verified_hull_lengths"] == 0
    assert result["size_threshold_m"] is None
    assert result["labels_admitted"] == 0
    assert ID not in json.dumps(result)


@pytest.mark.parametrize(
    "body",
    [
        b"mmsi,length\n",
        _HEADER + b"\n",
        _HEADER + b"\n" + _record("987654321", "22").replace(b"2025", b"2026"),
        _HEADER + b"\n" + _record(ID, "22").rsplit(b",", 1)[0],
    ],
)
def test_changed_or_missing_history_rejected(tmp_path: Path, body: bytes) -> None:
    path = tmp_path / "archive.csv"
    path.write_bytes(body)
    with pytest.raises(ValueError):
        size._daily(path, DAY, {ID.encode()}, {})


def test_external_metadata_uses_only_positive_lengths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    raw = (
        f"timestamp_s1,vessel_mmsi,vessel_length\n"
        f"1656400000,{ID}.0,-1\n1656400010,{ID}.0,32\n"
    ).encode()
    monkeypatch.setattr(external, "_SHA", hashlib.sha256(raw).hexdigest())
    assert size._external(raw, {ID}) == (2, {ID: {32.0}})
    with pytest.raises(ValueError, match="Changed external"):
        size._external(raw + b"\n", {ID})


def test_cached_aggregate_still_checks_archives(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(size, "_supports", lambda: [_bracket(True)])
    monkeypatch.setattr(size, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(external, "OUTPUT", tmp_path)
    monkeypatch.setattr(external, "_COUNT", 1)
    raw = b"timestamp_s1,vessel_mmsi,vessel_length\n1656400000,987654321.0,120\n"
    monkeypatch.setattr(external, "_SHA", hashlib.sha256(raw).hexdigest())
    (tmp_path / "ship_labels_metadata.csv").write_bytes(raw)
    for d in range(1, 11):
        name = f"ais-2025-01-{d:02d}"
        path = tmp_path / "data/raw" / name / name
        path.parent.mkdir(parents=True)
        path.write_bytes(
            _HEADER
            + b"\n"
            + _record(ID, "14").replace(DAY.isoformat().encode(), name[4:].encode())
        )
    stats = size._scan(tmp_path, rebuild=True)
    assert stats["daily_rows"] == 10
    monkeypatch.setattr(size, "FROZEN", digest(stats))
    aggregate = tmp_path / "size/aggregate.json"
    aggregate.parent.mkdir()
    aggregate.write_text(json.dumps(stats))
    assert size.screen(tmp_path) == stats
    assert size.screen(tmp_path, rebuild=True) == stats
    path.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Historical AIS input changed"):
        size.screen(tmp_path)
    aggregate.write_text("{}")
    with pytest.raises(ValueError, match="aggregate changed"):
        size.screen(tmp_path)
