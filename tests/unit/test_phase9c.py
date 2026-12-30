"""Phase 9C synthetic safeguards. Never fetch or score a real crop here."""

from __future__ import annotations

import hashlib
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase9a
from agents import phase9c as study
from agents import phase9c_counts as stats
from agents import phase9c_native as native
from agents import phase9c_run as run
from agents.artifacts import digest
from agents.navigation_measurements import Measurement
from agents.navigation_timing import _time
from agents.phase9c_ais import GEOD, estimate
from agents.public_navigation import _json

Row = dict[str, Any]


def peak(x: int = 256, reason: str = "dual", hh: float = 10) -> Row:
    return dict(
        xy=[x, 256],
        reason=reason,
        hh_contrast_3_db=hh,
        strict=reason == "dual" and hh > phase9a.HH_CUTOFF_DB,
    )


def case(*peaks: Row) -> Row:
    return dict(
        group="gps",
        ship="private",
        voyage="trip",
        orbit="a",
        failure=None,
        result=stats.compare(list(peaks), (256, 256)),
    )


def test_one_per_forecast_boundaries_and_lost_peaks() -> None:
    ref = case(peak(266), peak(251), peak(270))
    low = case(peak(260, hh=phase9a.HH_CUTOFF_DB), peak(256, "hh_only"))
    single = case(peak(266, "supported_hv"), peak(267))
    raw = case(peak(256, "defer"))
    result = stats.summary([ref, low, single, raw], primary=True)
    r = result["by_radius_m"]["100"]
    assert (r["raw"], r["priority"], r["strict"]) == (4, 3, 1)
    assert r["ambiguous"] == dict(raw=2, priority=2, strict=1)
    assert result["by_radius_m"]["150"]["strict"] == 2
    assert result["losses"] == dict(contrast=1, dual_trigger=1)
    assert result["minimum_leave_one_ship_out"] is None
    assert result["decision"] == "inconclusive"


def test_missing_no_hit_and_separate_supplements() -> None:
    miss = case()
    fail = dict(miss, failure="transport", result=None)
    ais = dict(case(peak()), group="ais", size="under25", voyage=None)
    groups = stats.aggregate([miss, fail, ais])
    primary = groups["gps"]
    assert primary["by_radius_m"]["100"]["retention"] is None
    assert primary["scored"] == 1 and primary["planned"] == 2
    assert groups["ais_reported_length"]["under25"]["scored"] == 1
    assert "private" not in _json(groups).decode()


def test_minimum_reference_tracks_and_visits() -> None:
    hit = case(peak())
    assert stats.summary([hit] * 25, primary=True)["decision"] == "inconclusive"
    rows = [dict(hit, ship=str(i % 5)) for i in range(25)]
    assert stats.summary(rows[:-1], primary=True)["decision"] == "inconclusive"
    assert stats.summary(rows, primary=True)["decision"] == "met"


def test_strict_drift_and_duplicate_rejected() -> None:
    with pytest.raises(ValueError, match="drift"):
        case(dict(peak(reason="hh_only"), strict=True))
    with pytest.raises(ValueError, match="Invalid candidates"):
        case(peak(), peak())


@pytest.mark.parametrize(
    ("length", "expected"),
    [(5, "under25"), (24, "under25"), (25, "25to49"), (50, "50plus"), (401, None)],
)
def test_ais_bracket_and_velocity(length: int, expected: str | None) -> None:
    t = _time("2026-01-01T12:00:00Z")
    hit = dict(
        midpoint_utc=t.isoformat(),
        start_utc=(t - timedelta(seconds=15)).isoformat(),
        end_utc=(t + timedelta(seconds=15)).isoformat(),
        catalogue_record=dict(GeoFootprint=mapping(box(-72, 41, -69, 43))),
    )
    track = []
    for s in (-30, 30):
        x, y, _ = GEOD.fwd(-70.5, 42, 90, s * 5)
        ts = t + timedelta(seconds=s)
        track.append(
            dict(
                t=ts,
                xy=[x, y],
                vessel_name="example",
                transceiver="A",
                sog=str(5 * 3600 / 1852),
                cog="90",
                length=str(length),
                base_date_time=ts.isoformat(),
            )
        )
    result = estimate(track, hit)
    if expected is None:
        assert result is None
        return
    assert result and result["size"] == expected
    assert native._position(result, t) == pytest.approx((-70.5, 42))
    with pytest.raises(ValueError, match="extrapolation"):
        native._position(result, t + timedelta(seconds=31))
    assert estimate(track + track[-1:], hit) is None
    assert estimate([track[0], dict(track[1], cog="215")], hit) is None


def test_exposure_before_read_and_no_repeat(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "run"
    monkeypatch.setattr(run, "RUN", folder)
    monkeypatch.setattr(run, "MANIFEST", folder / "acquisition.json")
    one = dict(
        candidate=dict(product_id="id", acquisition_group="group"),
        token="first",
        lon=1,
        lat=2,
        orbit="a",
        plan=dict(HH=dict(bound_m=3000)),
    )
    monkeypatch.setattr(study, "roster", lambda _: [one, dict(one, token="second")])
    item = Measurement("measurement/iw-hh.tiff", 1000, "a" * 32)
    monkeypatch.setattr(
        study, "requests", lambda _: dict(example=("prefix", item, 100, 4))
    )

    def fake(*args: Any) -> bytes:
        assert len(study.load(folder / "exposed/id.json")["windows"]) == 2
        return b"test"

    monkeypatch.setattr(run, "_range", fake)
    run.acquire("plan")
    assert run.tile("example", 4, hashlib.sha256(b"test").hexdigest()) == b"test"
    with pytest.raises(ValueError, match="Changed tile"):
        run.tile("example", 4, "0" * 64)
    with pytest.raises(ValueError, match="Already opened"):
        run.acquire("plan")


def test_unplanned_request_integrity_error(monkeypatch: pytest.MonkeyPatch) -> None:
    req = ("prefix", Measurement("measurement/iw-hh.tiff", 1000, "a" * 32), 100, 4)

    def changed(*args: Any) -> bytes:
        raise ValueError("Changed or non-partial archive response")

    monkeypatch.setattr(run, "_range", changed)
    with pytest.raises(ValueError, match="Changed"):
        run.fetch("example", req)


def test_public_evidence_bound_and_private_data_absent() -> None:
    assert (
        study.verify()
        == "c0419bead8abe4b0ce4fac855395390e56aa802b08c16351dc4836e1350f5a91"
    )
    report = run.verify()
    assert (
        digest(report)
        == "d920cb268052233261fb44fc57e0e6ca1d7e875b80ddea36eee0aeda851aa377"
    )
    groups = report["groups"]
    assert groups["gps"]["decision"] == "inconclusive"
    assert groups["gps"]["unique_tracks"] == 1
    assert groups["ais_reported_length"]["under25"]["distinct_orbits"] == 1
    for name, planned, priority, strict in [
        ("gps", 4, 4, 4),
        ("near_prior", 12, 12, 12),
        ("ais", 26, 25, 23),
    ]:
        counts = groups[name]["by_radius_m"]["100"]
        assert groups[name]["scored"] == planned
        assert (counts["priority"], counts["strict"]) == (priority, strict)
    for path in (study.PUBLIC, study.REPORT):
        for key in (
            "lon",
            "lat",
            "token",
            "voyage",
            "ship",
            "orbit",
            "product_id",
            "xy",
        ):
            assert f'"{key}":' not in path.read_text(encoding="utf8")


def test_modified_summary_fails(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    changed = study.load(study.REPORT)
    changed["report"]["groups"]["gps"]["decision"] = "met"
    path = tmp_path / "report.json"
    path.write_bytes(_json(changed))
    monkeypatch.setattr(run, "REPORT", path)
    with pytest.raises(ValueError, match="Published scope"):
        run.verify()
