"""Synthetic tables only. No live fetch or redistribution of positions."""

import hashlib
from dataclasses import replace
from datetime import UTC, datetime, timedelta

import pytest

from agents import public_tracks as tracks

_SOURCE = tracks.SOURCES["M212"]
_PREFIX = (
    "/* DATA DESCRIPTION:\n"
    f"Citation:\tSynthetic voyage, https://doi.org/{_SOURCE.doi}\n"
    "Other version:\thttps://doi.org/10.1594/PANGAEA.987139\n"
    "License:\tCreative Commons Attribution 4.0 International (CC-BY-4.0)\n"
    "*/\nDate/Time\tLatitude\tLongitude\tSpeed [kn]\tCourse [deg]\n"
)
_ROWS = (
    "2025-07-30T08:20\t48.25\t-50.75\t3.0\t360.0\n"
    "2025-07-30T08:30\t48.25\t-50.73\t3.0\t0.0\n"
    "2025-09-02T07:59\t48.25\t-50.71\t\t\n"
)


@pytest.fixture
def short_table(monkeypatch: pytest.MonkeyPatch) -> None:
    table = replace(
        tracks._TABLES[_SOURCE],
        rows=3,
        matrix_sha256=hashlib.sha256(_ROWS.encode()).hexdigest(),
    )
    monkeypatch.setitem(tracks._TABLES, _SOURCE, table)


def test_public_sources() -> None:
    assert set(tracks.SOURCES) == {"MSM123", "M212", "M213"}
    for source in tracks.SOURCES.values():
        assert source.url == f"https://doi.pangaea.de/{source.doi}?format=textfile"
        assert source.license == "CC-BY-4.0"
        assert source.doi in source.attribution
    with pytest.raises(ValueError, match="Unrecognized"):
        tracks.parse_track(b"", replace(_SOURCE, url="https://example.invalid"))


def test_textfile_and_matrix_agree(short_table: None) -> None:
    raw = (_PREFIX + _ROWS).replace("\n", "\r\n").encode("utf-8-sig")
    fixes = tracks.parse_track(raw, _SOURCE)
    assert fixes == tracks.parse_matrix(_ROWS.encode(), _SOURCE)
    assert fixes[0] == tracks.Fix(
        datetime(2025, 7, 30, 8, 20, tzinfo=UTC), -50.75, 48.25
    )
    assert len(fixes) == 3
    assert fixes[2].time - fixes[1].time > timedelta(days=30)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("Citation:", "Reference:"),
        (_SOURCE.doi, "10.1594/PANGAEA.987139"),
        ("CC-BY-4.0", "CC-BY-NC-4.0"),
        ("Latitude\tLongitude", "Longitude\tLatitude"),
        ("08:20", "08:21"),
        ("08:30", "08:20"),
        ("08:30", "07:00"),
        ("08:30", "08:30+01:00"),
        ("2025-07-30", "2025-06-30"),
        ("08:30", "25:00"),
        ("48.25", "nan"),
        ("48.25", "91"),
        ("-50.71", "-181"),
        ("-50.71", "0"),
        ("-50.71", "PRIVATE"),
        ("-50.71", ""),
        ("360.0", "400"),
        ("\t\t\n", "\t1\t\n"),
        ("\t\t\n", "\t\n"),
    ],
)
def test_reject_invalid_input(short_table: None, old: str, new: str) -> None:
    data = (_PREFIX + _ROWS).replace(old, new, 1).encode()
    with pytest.raises(ValueError) as exc:
        tracks.parse_track(data, _SOURCE)
    assert "PRIVATE" not in str(exc.value)


def test_reject_incomplete_and_wrong_source() -> None:
    with pytest.raises(ValueError, match="Incomplete"):
        tracks.parse_track((_PREFIX + _ROWS).encode(), _SOURCE)
    with pytest.raises(ValueError, match="DOI"):
        tracks.parse_track((_PREFIX + _ROWS).encode(), tracks.SOURCES["M213"])
    with pytest.raises(ValueError, match="UTF-8"):
        tracks.parse_track(b"\xff", _SOURCE)


def test_verified_html_only(short_table: None) -> None:
    rows = [
        "<tr>" + "".join(f"<td> {cell} </td>" for cell in row.split("\t")) + "</tr>"
        for row in _ROWS.splitlines()
    ]
    html = "<table><tr><th>Metadata</th></tr>" + "".join(rows) + "</table>"
    assert tracks.normalize_html(html.encode(), _SOURCE) == _ROWS.encode()
    for bad in (html.replace(rows[-1], ""), html.replace("48.25", "48.26"), ""):
        with pytest.raises(ValueError, match="SHA-256"):
            tracks.normalize_html(bad.encode(), _SOURCE)
