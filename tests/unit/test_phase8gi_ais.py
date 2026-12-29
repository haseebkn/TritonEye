"""Synthetic fixtures only. No access to the frozen daily archives."""

import io
import json
from pathlib import Path
from typing import Any

import pytest

from agents import hh_hv_offshore as historic
from agents import phase8gf_ais as ais
from agents import phase8gi_ais as a
from agents.artifacts import digest

ENTRY = {"call_sign": " Test123 ", "token": "123456789"}
IMO = "7654321"
DAY = "2000-01-01"
HEADER = historic._HEADER + b"\r\n"


def _line(mmsi: str, value: str, call: str, name: str = '"Test, name"') -> bytes:
    return (
        f"{mmsi},{DAY} 00:00:00,0,0,0,0,0,{name},{value},{call},0,0,0,0,0,0,A".encode()
    )


def test_exact_matches_conflicts_and_absences() -> None:
    mmsi = ENTRY["token"]
    other = "987654321"
    body = b"\r\n".join(
        [
            _line(mmsi, " imo " + IMO, "  test123 "),
            _line(mmsi, "NULL", "N/A"),
            _line(other, IMO, "Other"),
            _line(other, "1234567", "TEST123"),
            _line(other, IMO + "0", "Test1234", name=mmsi),
        ]
    )
    count, hits = a._scan(io.BytesIO(HEADER + body), DAY, IMO, ENTRY)
    assert count == 5
    assert a._summarize(hits, IMO, ENTRY) == dict(
        matching_rows=4,
        distinct_radio_numbers=2,
        exact_imo_rows=2,
        exact_call_sign_rows=2,
        original_mmsi_rows=2,
        all_three_rows=1,
        imo_with_other_mmsi=1,
        call_sign_with_other_mmsi=1,
        mmsi_or_call_with_other_imo=1,
        mmsi_or_imo_with_other_call=1,
    )


def test_batch_split_keeps_whole_row() -> None:
    line = _line(ENTRY["token"], IMO, "tEST123", "x" * 4096)
    payload = (line + b"\n") * 1024
    count, hits = a._scan(io.BytesIO(HEADER + payload), DAY, IMO, ENTRY)
    assert count == len(hits) == 1024


@pytest.mark.parametrize(
    "data", [b"BAD\n", HEADER, HEADER + b"invalid", HEADER + _line("unknown", IMO, "")]
)
def test_reject_changed_layout(data: bytes) -> None:
    with pytest.raises(ValueError):
        a._scan(io.BytesIO(data), DAY, IMO, ENTRY)


def test_no_match_still_checks_day() -> None:
    stream = io.BytesIO(HEADER + _line("987654321", "", ""))
    with pytest.raises(ValueError, match="day"):
        a._scan(stream, "2000-01-02", IMO, ENTRY)


def test_archive_pin(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(ais, "ROOT", tmp_path)
    monkeypatch.setattr(ais, "DAYS", (DAY,))
    monkeypatch.setattr(ais, "_inventory", lambda _: ({DAY: {}}, {DAY}))
    monkeypatch.setattr(ais, "_verify", lambda path, meta: "different")
    with pytest.raises(ValueError, match="archive"):
        a._archive()


@pytest.mark.parametrize("rebuild", [False, True])
def test_pins_both_modes(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, rebuild: bool
) -> None:
    checks = []
    monkeypatch.setattr(a, "ROOT", tmp_path)
    monkeypatch.setattr(a, "IDENTITY", digest(dict(entry=ENTRY, imo=IMO)))
    monkeypatch.setattr(a, "_archive", lambda: checks.append("verified"))
    expected: dict[str, Any] = dict(files=len(ais.DAYS), rows=a.ROWS)
    monkeypatch.setattr(a, "DIAGNOSTIC", digest(expected))
    if rebuild:
        monkeypatch.setattr(a, "_rebuild", lambda *_: expected)
    else:
        (tmp_path / "diagnostic.json").write_text(json.dumps(expected))
    with pytest.raises(ValueError, match="registration"):
        a.screen(IMO, dict(ENTRY, token="987654321"), rebuild=rebuild)
    assert a.screen(IMO, ENTRY, rebuild=rebuild) == expected
    monkeypatch.setattr(a, "DIAGNOSTIC", "wrong")
    with pytest.raises(ValueError, match="diagnostic"):
        a.screen(IMO, ENTRY, rebuild=rebuild)
    assert checks == ["verified", "verified"]
    assert IMO not in json.dumps(a.public())
    assert ENTRY["token"] not in json.dumps(a.public())
