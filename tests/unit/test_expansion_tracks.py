"""Synthetic minute sampling, direct one-second brackets and offline pinning."""

import hashlib
import io
from collections import Counter
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from agents import expansion_tracks as tracks
from agents.ais_validation import utc_string
from agents.public_tracks import Fix

_START = datetime(2023, 12, 31, 23, 59, 29, tzinfo=UTC)
_NAME = "MSMtest"
_FILE = f"{_NAME}_mastertrack.zip"
_FLAGS = {4: "2", 5: "3", 23: "INTERP", 60: "GAP"}


def _at(seconds: float) -> datetime:
    return _START + timedelta(seconds=seconds)


def _rows() -> list[bytes]:
    rows = []
    for n in range(121):
        stamp = _at(n).replace(tzinfo=None).isoformat()
        flag = _FLAGS.get(n, "1")
        coords = "\t" if flag == "GAP" else f"48.25\t{-55 + n / 100000:.5f}"
        rows.append(f"{stamp}\t{coords}\t{flag}".encode())
    return rows


def _archive(
    monkeypatch: pytest.MonkeyPatch,
    *,
    rows: list[bytes] | None = None,
    header: bytes = tracks._HEADER,
    end: bytes = b"\n",
    mode: int = ZIP_STORED,
    name: str = f"{_NAME}_mastertrack.txt",
    extra: bool = False,
    save: bool = True,
) -> bytes:
    buf = io.BytesIO()
    with ZipFile(buf, "w", mode) as archive:
        body = end.join([header, *(_rows() if rows is None else rows)]) + end
        archive.writestr(name, body)
        if extra:
            archive.writestr("second.txt", b"")
    data = buf.getvalue()
    counts = Counter(_FLAGS.get(n, "1") for n in range(121))
    pinned = tracks._track(
        _NAME,
        123456,
        len(data),
        hashlib.sha256(data).hexdigest(),
        utc_string(_START),
        tuple(counts[s.decode()] for s in tracks._FLAGS),
    )
    monkeypatch.setitem(tracks.TRACKS, _NAME, pinned)
    if save:
        (tracks.ROOT / _FILE).write_bytes(data)
    return data


@pytest.fixture(autouse=True)
def offline(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(tracks, "ROOT", tmp_path)
    monkeypatch.setattr(tracks, "_download", lambda _: pytest.fail("network"))


@pytest.mark.parametrize("mode,end", [(ZIP_STORED, b"\n"), (ZIP_DEFLATED, b"\r\n")])
def test_full_scan_and_decimation(
    monkeypatch: pytest.MonkeyPatch, mode: int, end: bytes
) -> None:
    _archive(monkeypatch, mode=mode, end=end)
    fixes, summary = tracks.read_track(_NAME)
    assert [f.time for f in fixes] == [_at(0), _at(120)]
    assert (fixes[0].lon, fixes[0].lat) == (-55, 48.25)
    assert summary["rows"] == 121
    assert summary["first_utc"] == utc_string(_START)
    assert summary["last_utc"] == utc_string(_at(120))
    assert summary["flag_counts"] == {"1": 117, "2": 1, "3": 1, "INTERP": 1, "GAP": 1}
    assert summary["minute_fixes"] == 2
    assert summary["doi"] == "10.1594/PANGAEA.123456"
    assert summary["source"].endswith("/dataset/123456/files/MSMtest_mastertrack.zip")
    assert summary["vessel_group"] == "Maria S. Merian"
    assert summary["license"] == "CC-BY-4.0"
    assert not tracks.has_direct_coverage(fixes, _at(0), _at(1))


def test_interval_union_brackets_floor_ceil_duplicates_and_offsets(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _archive(monkeypatch)
    begin = _at(3.78).astimezone(timezone(timedelta(hours=-3.5)))
    intervals = [(_at(7), _at(9.1)), (begin, _at(7.1)), (_at(4), _at(4))]
    fixes, summary = tracks.read_track(_NAME, intervals)
    assert [f.time for f in fixes] == [_at(i) for i in [0, *range(3, 11), 120]]
    assert summary["minute_fixes"] == 2
    assert tracks.has_direct_coverage(fixes, begin, _at(9.1))
    assert not tracks.has_direct_coverage(fixes, begin, _at(10.1))
    assert not tracks.has_direct_coverage(fixes, _at(-1), _at(9))
    assert not tracks.has_direct_coverage(fixes, _at(120), _at(121))


@pytest.mark.parametrize("missing", [23, 60])
def test_skip_interpolation_and_gaps(
    monkeypatch: pytest.MonkeyPatch, missing: int
) -> None:
    _archive(monkeypatch)
    start, end = _at(missing - 2.1), _at(missing + 1.7)
    fixes, _ = tracks.read_track(_NAME, [(start, end)])
    assert _at(missing) not in {f.time for f in fixes}
    assert not tracks.has_direct_coverage(fixes, start, end)
    assert tracks.has_direct_coverage(fixes, start, _at(missing - 1))
    assert tracks.has_direct_coverage(fixes, _at(missing + 1), end)


def test_cannot_match_jumps_or_ill_defined_intervals() -> None:
    jump = [Fix(_at(0), -55, 47), Fix(_at(1), -54.9, 47)]
    assert not tracks.has_direct_coverage(jump, _at(0), _at(1))
    for interval in [(_at(1), _at(0)), (_START.replace(tzinfo=None), _at(1))]:
        with pytest.raises(ValueError, match="timezone-aware"):
            tracks.read_track(_NAME, [interval])


@pytest.mark.parametrize(
    "mutation",
    [
        "missing",
        "repeat",
        "extra",
        "short",
        "flag",
        "distribution",
        "coords",
        "nan",
        "gap",
    ],
)
def test_validate_even_unretained_seconds(
    monkeypatch: pytest.MonkeyPatch, mutation: str
) -> None:
    rows = _rows()
    if mutation == "missing":
        rows.pop(20)
    elif mutation == "repeat":
        rows[20] = rows[19]
    elif mutation == "extra":
        rows[20] += b"\textra"
    elif mutation == "short":
        rows.pop()
    elif mutation == "gap":
        rows[60] = rows[60].replace(b"\t\t\t", b"\t48\t-55\t")
    elif mutation in ("distribution", "flag"):
        rows[20] = rows[20][:-1] + (b"3" if mutation == "distribution" else b"9")
    else:
        rows[20] = rows[20].replace(b"48.25", b"nan" if mutation == "nan" else b"91")
    _archive(monkeypatch, rows=rows)
    with pytest.raises(ValueError):
        tracks.read_track(_NAME)


def test_archive_layout_and_checksum(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Unknown"):
        tracks.ensure_track("../test")
    _archive(monkeypatch, extra=True)
    with pytest.raises(ValueError, match="layout"):
        tracks.read_track(_NAME)
    _archive(monkeypatch, name="../track.txt")
    with pytest.raises(ValueError, match="layout"):
        tracks.read_track(_NAME)
    raw = _archive(monkeypatch, header=b"wrong")
    with pytest.raises(ValueError, match="header"):
        tracks.read_track(_NAME)
    (tracks.ROOT / _FILE).write_bytes(b"x" + raw[1:])
    with pytest.raises(ValueError, match="SHA-256"):
        tracks.ensure_track(_NAME, offline=False)


def test_download_only_on_explicit_missing_opt_in(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    data = _archive(monkeypatch, save=False)
    with pytest.raises(ValueError, match="offline"):
        tracks.ensure_track(_NAME)
    monkeypatch.setattr(tracks, "require_space", lambda *args, **kwargs: None)
    monkeypatch.setattr(tracks, "_download", lambda _: (c for c in [data[:-2]]))
    with pytest.raises(ValueError, match="size"):
        tracks.ensure_track(_NAME, offline=False)
    assert not list(tracks.ROOT.iterdir())
    monkeypatch.setattr(
        tracks, "_download", lambda _: (c for c in [data[:2], data[2:]])
    )
    assert tracks.ensure_track(_NAME, offline=False).read_bytes() == data
    assert tracks.ensure_track(_NAME).read_bytes() == data
