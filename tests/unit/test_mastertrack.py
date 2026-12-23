"""Synthetic one-second master tracks. No archived positions or network I/O."""

from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

import pytest

from agents import mastertrack as mt
from agents.ais_validation import utc_string
from agents.track_geometry import distance_m

HEADER = b"Date/Time (UTC)\tLatitude\tLongitude\tFlag for data source\n"
T0 = datetime(2025, 1, 1, 23, 59, 58, tzinfo=UTC)
VOYAGE = "TEST"
NAME = "TEST_mastertrack.txt"
FLAGS = ("1", "2", "3", "INTERP", "GAP")
REGION = {
    "type": "Polygon",
    "coordinates": [[[-54, 47], [-52, 47], [-52, 49], [-54, 49], [-54, 47]]],
}


def at(seconds: float) -> datetime:
    return T0 + timedelta(seconds=seconds)


def row(i: int, flag: str = "1", lat: str = "48") -> bytes:
    fields = "\t" if flag == "GAP" else f"{lat}\t{-53 + i * 0.0001:.4f}"
    return f"{at(i):%Y-%m-%dT%H:%M:%S}\t{fields}\t{flag}\n".encode()


def archive(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: tuple[str, ...] = FLAGS,
    *,
    rows: list[bytes] | None = None,
    header: bytes = HEADER,
    name: str = NAME,
    compression: int = ZIP_STORED,
    extra: bool = False,
) -> Path:
    expected = tuple(flags.count(key) for key in FLAGS)
    monkeypatch.setitem(
        mt.PROFILES, VOYAGE, (T0.strftime("%Y-%m-%dT%H:%M:%S"), expected)
    )
    if rows is None:
        rows = [row(i, flag) for i, flag in enumerate(flags)]
    path = tmp_path / "synthetic.zip"
    with ZipFile(path, "w", compression=compression) as z:
        z.writestr(name, header + b"".join(rows))
        if extra:
            z.writestr("extra", b"x")
    return path


def candidate(start: float = 0.25, end: float = 2.75) -> dict[str, Any]:
    return {
        "start_utc": utc_string(at(start)),
        "midpoint_utc": utc_string(at((start + end) / 2)),
        "end_utc": utc_string(at(end)),
        "product_id": "synthetic",
        "polarization": "VV/VH",
        "lon": -53.0,
        "lat": 48.0,
        "movement_buffer_m": 100,
        "catalogue_record": {"GeoFootprint": REGION},
    }


def test_profile_counts_overlapping_requests_and_gap_fields(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = archive(tmp_path, monkeypatch)
    values = mt.read_seconds(path, VOYAGE, [[at(1), at(2)], [at(2), at(3), at(4)]])
    assert list(values) == [at(i) for i in range(1, 5)]
    assert values[at(1)] == {"flag": "2", "lon": -52.9999, "lat": 48.0}
    assert values[at(2)]["flag"] == "3"
    assert values[at(3)]["flag"] == "INTERP"
    assert values[at(4)] == {"flag": "GAP"}
    assert list(tmp_path.iterdir()) == [path]


@pytest.mark.parametrize(
    "options,reason",
    [
        ({"name": "other.txt"}, "layout"),
        ({"compression": ZIP_DEFLATED}, "layout"),
        ({"extra": True}, "layout"),
        ({"header": b"Date\tLatitude\tLongitude\tFlag\n"}, "header"),
        ({"rows": [b"broken\n"]}, "Malformed"),
        ({"rows": [row(1)]}, "Missing or repeated"),
        ({"rows": [row(0), row(2)]}, "Missing or repeated"),
        ({"rows": [row(0), row(0)]}, "Missing or repeated"),
        ({"rows": [row(0), row(1, "4")]}, "quality flag"),
        ({"rows": [row(0).replace(b"\t1\n", b"\tGAP\n")]}, "quality flag"),
        ({"rows": [row(0, lat="nan")]}, "coordinate"),
        ({"rows": [row(0, lat="91")]}, "coordinate"),
        ({"rows": [row(0)]}, "quality counts"),
        ({"rows": [row(i) for i in range(5)]}, "quality counts"),
    ],
)
def test_rejects_corrupt_archives_even_beyond_requested_window(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    options: dict[str, Any],
    reason: str,
) -> None:
    path = archive(tmp_path, monkeypatch, **options)
    with pytest.raises(ValueError, match=reason):
        mt.read_seconds(path, VOYAGE, [[at(0)]])


def test_requires_complete_requested_window(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = archive(tmp_path, monkeypatch)
    with pytest.raises(ValueError, match="No navigation windows"):
        mt.read_seconds(path, VOYAGE, [])
    with pytest.raises(ValueError, match="coverage incomplete"):
        mt.read_seconds(path, VOYAGE, [[at(0), at(5)]])


def test_fractional_interval_and_midnight_midpoint_use_only_direct_fixes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = candidate()
    times = mt.bracket(scene)
    assert times == [at(i) for i in range(4)]
    path = archive(tmp_path, monkeypatch, ("1", "2", "3", "1"))
    fixes = mt.read_seconds(path, VOYAGE, [times])
    result = mt.refine(scene, fixes, REGION)
    assert result["status"] == "direct_navigation"
    assert result["sample_count"] == 4
    assert result["flag_counts"] == {"1": 2, "2": 1, "3": 1}
    assert result["lon"] == pytest.approx(-52.99985, abs=1e-10)
    assert result["lat"] == 48
    assert result["midpoint_shift_m"] == pytest.approx(
        distance_m(-53, 48, -52.99985, 48)
    )
    assert result["displacement_m"] == pytest.approx(
        distance_m(-52.999975, 48, -52.999725, 48)
    )
    assert [f["time"] for f in result["fixes"]] == list(map(utc_string, times))


def test_exact_endpoint_does_not_need_an_extra_fix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    scene = candidate(0, 2)
    times = mt.bracket(scene)
    assert times == [at(0), at(1), at(2)]
    fixes = mt.read_seconds(archive(tmp_path, monkeypatch), VOYAGE, [times])
    assert mt.position(fixes, at(2)) == (-52.9998, 48)
    assert mt.refine(scene, fixes, REGION)["status"] == "direct_navigation"
    with pytest.raises(ValueError, match="direct"):
        mt.position(fixes, at(2.000001))
    with pytest.raises(ValueError, match="UTC-aware"):
        mt.position(fixes, at(1).replace(tzinfo=None))


@pytest.mark.parametrize(
    "patch",
    [
        {"midpoint_utc": utc_string(at(1))},
        {"start_utc": "2025-01-01T23:59:58"},
        {"end_utc": utc_string(at(0))},
        {"end_utc": utc_string(at(121)), "midpoint_utc": utc_string(at(60.625))},
    ],
)
def test_invalid_brackets_rejected(patch: dict[str, str]) -> None:
    with pytest.raises(ValueError, match="slice times"):
        mt.bracket({**candidate(), **patch})


@pytest.mark.parametrize(
    "flags,status",
    [
        (("1", "1", "1", "GAP"), "gap"),
        (("1", "1", "1", "INTERP"), "publisher_interpolation"),
        (("1", "INTERP", "1", "GAP"), "gap"),
    ],
)
def test_endpoint_quality_blocks_whole_slice_and_fractional_interpolation(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    flags: tuple[str, ...],
    status: str,
) -> None:
    scene = candidate()
    fixes = mt.read_seconds(
        archive(tmp_path, monkeypatch, flags), VOYAGE, [mt.bracket(scene)]
    )
    for instant in (at(2.5), at(3)):
        with pytest.raises(ValueError, match="direct"):
            mt.position(fixes, instant)
    result = mt.refine(scene, fixes, REGION)
    assert result["status"] == status
    assert {"lon", "lat", "fixes"}.isdisjoint(result)


@pytest.mark.parametrize(
    "case,status",
    [
        ("speed", "speed"),
        ("motion", "outside_motion_allowance"),
        ("area", "outside"),
        ("footprint", "outside"),
        ("edge", "direct_navigation"),
    ],
)
def test_last_second_must_pass_speed_motion_and_spatial_checks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, case: str, status: str
) -> None:
    scene = candidate()
    path = archive(tmp_path, monkeypatch, ("1",) * 4)
    fixes = mt.read_seconds(path, VOYAGE, [mt.bracket(scene)])
    region = REGION
    east = -52.9997 if case == "edge" else -52.99975
    narrow: dict[str, Any] = {
        "type": "Polygon",
        "coordinates": [[[-54, 47], [east, 47], [east, 49], [-54, 49], [-54, 47]]],
    }
    if case == "speed":
        fixes[at(3)]["lon"] = -52.9995
    elif case == "motion":
        scene["movement_buffer_m"] = 20
    elif case == "area":
        region = narrow
    else:
        scene["catalogue_record"]["GeoFootprint"] = narrow
    result = mt.refine(scene, fixes, region)
    assert result["status"] == status
    assert ("lon" in result) == (case == "edge")
