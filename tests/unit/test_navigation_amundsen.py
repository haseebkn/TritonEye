"""Amundsen CSV checks run against synthetic data only."""

import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from agents import navigation_amundsen as nav
from agents.artifacts import digest

_START = datetime(2024, 6, 17, 12, tzinfo=UTC)
_DAY = "20240617"
_Row = dict[str, Any]
_HEADER = "time,latitude,longitude,Speed,GPS\nUTC,degrees_north,degrees_east,knots,1\n"


def _box(west: float = -55) -> _Row:
    ring = [[west, 48], [-53, 48], [-53, 51], [west, 51], [west, 48]]
    return {"type": "Polygon", "coordinates": [ring]}


def _record(idx: int = 1, west: float = -55) -> _Row:
    suffix = "ABCD" if idx == 1 else "BEEF_COG"
    return {
        "Id": str(UUID(int=idx)),
        "Name": (
            "S1A_IW_GRDH_1SDV_20240617T120002_20240617T120006_"
            f"003456_00ABCD_{suffix}.SAFE"
        ),
        "ContentDate": {
            "Start": "2024-06-17T12:00:02.500Z",
            "End": "2024-06-17T12:00:06.100Z",
        },
        "GeoFootprint": _box(west),
    }


def _csv(value: str = "49.5,-54.5,1,1.0", gap: bool = False) -> bytes:
    return (
        _HEADER
        + "".join(
            f"2024-06-17T12:00:{i:02d}Z,{value if i == 4 else '49.5,-54.5,1,1.0'}\n"
            for i in range(10)
            if not (gap and i == 5)
        )
    ).encode()


def _parse(data: bytes) -> tuple[nav.Samples, _Row]:
    return nav._navigation(data, _START, _START + 9 * nav.SECOND)


def test_buffer_rounds_outward_and_pins_fields() -> None:
    start, end, url = nav._query([_record()])
    assert start == _START and end == _START + 9 * nav.SECOND
    assert url == (
        "https://erddap.amundsenscience.com/erddap/tabledap/amundsen12447.csv?"
        "time,latitude,longitude,Speed,GPS&time%3E=2024-06-17T12:00:00Z"
        "&time%3C=2024-06-17T12:00:09Z"
    )


@pytest.mark.parametrize(
    "payload",
    [
        _HEADER.encode(),
        _csv().replace(b"knots", b"m/s"),
        _csv().replace(b"longitude", b"lon"),
        _csv().replace(b":04Z", b":03Z"),
        _csv().replace(b":04Z", b":04.001Z"),
        _csv().replace(b":09Z", b":10Z"),
        _csv().replace(b":04Z", b":04"),
        _csv("49.5,-54.5,1.0"),
        _csv("91,-54.5,1.0,1"),
        _csv("49.5,-181,1.0,1"),
        _csv("49.5,-54.5,32,0"),
        _csv("49.5,-54.5,1,2"),
        _csv("49.5,-54.5,1,invalid"),
        _csv("49.5,inf,1,1"),
    ],
)
def test_corruption_is_never_an_empty_result(payload: bytes) -> None:
    with pytest.raises(ValueError):
        _parse(payload)


@pytest.mark.parametrize(
    "payload,reason",
    [
        (_csv(gap=True), "navigation_gap"),
        (_csv("49.5,-54.5,NaN,1"), "navigation_gap"),
        (_csv("49.6,-54.5,1,1"), "speed"),
        (_csv().replace(b"-54.5", b"-57.2"), "outside_region"),
    ],
)
def test_missing_support_is_distinct_from_outside(payload: bytes, reason: str) -> None:
    fixes, counts = _parse(payload)
    assert (
        counts["position_fixes"] + counts["missing_seconds"] + counts["incomplete_rows"]
        == 10
    )
    assert nav._slice(_record(), fixes, _box()) == (reason, None)


def test_cnav_is_a_real_source_and_edge_is_inconclusive() -> None:
    fixes, counts = _parse(_csv().replace(b"1.0\n", b"0.0\n"))
    assert counts["cnav"] == len(fixes) == 10
    assert nav._slice(_record(), fixes, _box())[0] == "interior"
    assert nav._slice(_record(west=-54.5), fixes, _box())[0] == "edge"
    assert nav._slice(_record(west=-54), fixes, _box())[0] == "outside_footprint"


@pytest.fixture
def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    base = tmp_path / "expansion"
    base.mkdir()
    catalogue = base / "catalogue.json"
    catalogue.write_bytes(b"fixture")
    area = tmp_path / "area.json"
    area.write_bytes(nav._json({"features": [{"geometry": _box()}]}))
    local = {"catalogue_bundle_sha256": hashlib.sha256(b"fixture").hexdigest()}
    public = {"private_evidence_sha256": digest(local), "area_sha256": digest(_box())}
    release = digest(public)
    folder = base / "runs" / release
    folder.mkdir(parents=True)
    (folder / "private.json").write_bytes(nav._json(local))
    receipt = tmp_path / "receipt.json"
    receipt.write_bytes(nav._json(public))

    def pages(path: Path) -> tuple[_Row, str]:
        items = [_record(), _record(2)]
        return {"MSM129_2": {"page": {"value": items}}}, hashlib.sha256(
            path.read_bytes()
        ).hexdigest()

    monkeypatch.setattr(nav, "ROOT", tmp_path)
    monkeypatch.setattr(nav, "AREA", area)
    monkeypatch.setattr(nav, "OUTPUT", tmp_path / "amundsen")
    monkeypatch.setattr(nav, "EXPANSION", release)
    monkeypatch.setattr(nav, "RECEIPT", receipt)
    monkeypatch.setattr(nav, "DAYS", (_DAY,))
    monkeypatch.setattr(nav, "_pages", pages)
    nav.OUTPUT.mkdir()
    csv = nav.OUTPUT / f"{_DAY}.csv"
    csv.write_bytes(_csv())
    return csv


def test_aggregate_omits_identifiers_and_binds_raw_bytes(replay: Path) -> None:
    public, private = nav.assess()
    counts = public["totals"]
    assert counts["catalogue_records"] == 2
    assert counts["aliases_removed"] == counts["retained_slices"] == 1
    assert counts["candidate_datatakes"] == counts["datatakes"] == 1
    assert counts["fixes_in_region"] == 10
    assert private["queries"][_DAY]["csv_sha256"] == hashlib.sha256(_csv()).hexdigest()
    assert public["private_evidence_sha256"] == digest(private)
    assert not public["identity_verified"] and not public["training_approved"]
    assert not public["imagery_cleared"] and public["labels_admitted"] == 0
    for secret in (_DAY, _record()["Id"], "latitude", "49.5", "-54.5", "T12:00"):
        assert secret not in json.dumps(public)


@pytest.mark.parametrize(
    "payload,status",
    [
        (_csv().replace(b"1.0\n", b"NaN\n"), "interior_unknown_source"),
        (_csv("49.5,-54.5,1,0"), "source_change"),
    ],
)
def test_unknown_or_mixed_source_is_geometry_only(
    replay: Path, payload: bytes, status: str
) -> None:
    replay.write_bytes(payload)
    public, _ = nav.assess()
    assert public["totals"]["interior_geometry_datatakes"] == 1
    assert public["totals"]["candidate_datatakes"] == 0
    assert public["totals"]["unknown_gps_source"] == payload.count(b"NaN")
    assert public["slice_outcomes"] == {status: 1}


def test_variant_disagreement_does_not_admit_candidate(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rows = [_record(), _record(2, west=-54)]
    monkeypatch.setattr(nav, "_catalogue", lambda: (_box(), {_DAY: rows}))
    public, _ = nav.assess()
    assert public["totals"]["candidate_datatakes"] == 0
    assert public["totals"]["variant_disagreements"] == 1


def test_cli_queries_and_archive_validation(
    replay: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    replay.unlink()
    assert nav.main(["--queries"]) == 0
    assert capsys.readouterr().out.strip() == f"{_DAY}.csv {nav._query([_record()])[2]}"
    assert nav.main([]) == 1
    assert not (nav.OUTPUT / "runs").exists()
    (nav.ROOT / "expansion" / "catalogue.json").write_bytes(b"changed")
    assert nav.main(["--queries"]) == 1


def test_offline_replay_requires_matching_public_private_and_input(
    replay: Path,
) -> None:
    assert nav.main([]) == 0
    (summary,) = nav.OUTPUT.glob("runs/*/public_summary.json")
    assert nav.main(["--verify", str(summary)]) == 0
    replay.write_bytes(_csv().replace(b"1.0\n", b"0.0\n"))
    assert nav.main(["--verify", str(summary)]) == 1
    replay.write_bytes(_csv())
    summary.with_name("private.json").write_bytes(b"{}")
    assert nav.main(["--verify", str(summary)]) == 1
    assert nav.main([]) == 1
    with pytest.raises(SystemExit):
        nav.main(["--verify", str(summary), "--queries"])
