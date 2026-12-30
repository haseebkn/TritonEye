"""Phase 9D synthetic safeguards and Gate 1 preregistration checks.

No network access, private AIS files, or Sentinel-1 measurements required.
"""

from __future__ import annotations

import json
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase9d as study
from agents import phase9d_ais as ais
from agents import phase9d_sources as sources
from agents.artifacts import digest
from agents.navigation_timing import _time
from agents.phase9c_ais import GEOD

Row = dict[str, Any]


@pytest.mark.parametrize(
    ("length", "expected"),
    [
        (4.99, None),
        (5.0, "5to14"),
        (14.99, "5to14"),
        (15.0, "15to24"),
        (24.99, "15to24"),
        (25.0, "25to49"),
        (49.99, "25to49"),
        (50.0, "50plus"),
        (400.0, "50plus"),
        (400.01, None),
    ],
)
def test_reported_length_bins_and_bounds(length: float, expected: str | None) -> None:
    assert ais.size_bin(length) == expected


def test_permit_name_normalization_and_corroboration() -> None:
    assert ais.normalize_name("F/V Sea Star II") == "SEASTARII"
    assert ais.normalize_name("M/V  atlantic-1") == "ATLANTIC1"
    assert ais.normalize_name("S/V Blue Heron") == "BLUEHERON"
    fleet = {
        "SEASTARII": [18.0],
        "DUPLICATE": [12.0, 20.0],
        "LARGEBOAT": [30.0],
    }
    # 18 m -> tolerance max(2.0, 1.8) = 2.0 m
    assert ais.is_permit_corroborated("F/V Sea Star II", 20.0, fleet) is True
    assert ais.is_permit_corroborated("F/V Sea Star II", 20.01, fleet) is False
    # 30 m -> tolerance max(2.0, 3.0) = 3.0 m
    assert ais.is_permit_corroborated("Large Boat", 33.0, fleet) is True
    assert ais.is_permit_corroborated("Large Boat", 33.01, fleet) is False
    # Non-unique permit name must never corroborate.
    assert ais.is_permit_corroborated("Duplicate", 12.0, fleet) is False
    assert ais.is_permit_corroborated("Unknown", 12.0, fleet) is False


def test_season_and_subregion_classification() -> None:
    assert sources.season_of("2026-03-31") == "oct_mar"
    assert sources.season_of("2026-04-01") == "apr_sep"
    assert sources.season_of("2026-09-30") == "apr_sep"
    assert sources.season_of("2025-10-01") == "oct_mar"
    assert ais.subregion_of(-69.0, 43.0) == "gulf_of_maine"
    assert ais.subregion_of(-70.0, 40.5) == "south_of_new_england"
    assert ais.subregion_of(-70.5, 41.8) == "other_in_box"


def test_estimate_track_gates_and_reasons() -> None:
    t = _time("2026-07-15T10:00:00Z")
    hit = dict(
        midpoint_utc=t.isoformat(),
        start_utc=(t - timedelta(seconds=12)).isoformat(),
        end_utc=(t + timedelta(seconds=12)).isoformat(),
        catalogue_record=dict(GeoFootprint=mapping(box(-72.0, 40.0, -68.5, 43.5))),
    )
    track = []
    for sec in (-30, 30):
        lon, lat, _ = GEOD.fwd(-70.2, 41.5, 90.0, sec * 5.0)
        ts = t + timedelta(seconds=sec)
        track.append(
            dict(
                t=ts,
                xy=[lon, lat],
                vessel_name="F/V TEST",
                transceiver="B",
                sog=str(5.0 * 3600.0 / 1852.0),
                cog="90",
                length="14",
                base_date_time=ts.isoformat(),
            )
        )
    res, reason = ais.estimate_track(track, hit)
    assert reason == "" and res is not None
    assert res["size_bin"] == "5to14"
    assert res["transceiver"] == "B"
    # Duplicate timestamp rejected.
    bad, reason = ais.estimate_track(track + [track[-1]], hit)
    assert bad is None and reason == "duplicate_timestamp"
    # Excessive heading error rejected.
    bad, reason = ais.estimate_track([track[0], dict(track[1], cog="200")], hit)
    assert bad is None and reason == "velocity_error"
    # Out-of-range length rejected.
    bad, reason = ais.estimate_track([dict(r, length="4") for r in track], hit)
    assert bad is None and reason == "length_out_of_range"


def test_greedy_selection_transmitter_spacing_and_pass_cap() -> None:
    def cand(i: int, ship: str, orbit: str, lon: float, lat: float) -> Row:
        return dict(
            token=f"{i:04d}",
            ship=ship,
            orbit=orbit,
            lon=lon,
            lat=lat,
        )

    rows = [
        cand(1, "s1", "S1C_000001", -70.0, 41.0),
        # Same transmitter on a different orbit -> dropped across study.
        cand(2, "s1", "S1C_000002", -69.0, 42.0),
        # Within 8 km on same orbit -> dropped for spacing.
        cand(3, "s2", "S1C_000001", -70.01, 41.01),
        # Within 8 km on DIFFERENT orbit -> allowed!
        cand(4, "s2", "S1C_000002", -70.01, 41.01),
    ]
    # Add 35 spaced candidates on S1C_000003 to exercise the 30-window pass cap.
    for k in range(35):
        rows.append(
            cand(
                100 + k,
                f"cap_{k}",
                "S1C_000003",
                -72.0 + (k % 7) * 0.25,
                40.2 + (k // 7) * 0.25,
            )
        )
    accepted, dropped = ais.greedy_select(list(reversed(rows)))
    assert len(accepted) == 2 + ais.PER_PASS_CAP
    assert dropped == dict(pass_cap=5, same_transmitter=1, spacing=1)
    assert len({r["ship"] for r in accepted}) == len(accepted)


def test_check_staging_rejects_measurements_and_temp_zst(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(sources, "ROOT", tmp_path.resolve())
    ok = tmp_path / "archive/pass/prod/annotation/iw-hh.xml"
    ok.parent.mkdir(parents=True)
    ok.touch()
    ext = tmp_path / "noaa/extracts/2026-07-15.csv"
    ext.parent.mkdir(parents=True)
    ext.touch()
    sources.check_staging()

    zst = tmp_path / "noaa/ais-2026-07-15.csv.zst"
    zst.touch()
    with pytest.raises(ValueError, match="Unplanned file in Phase 9D noaa"):
        sources.check_staging()
    zst.unlink()

    meas = tmp_path / "archive/pass/prod/measurement/iw-hh.tiff"
    meas.parent.mkdir(parents=True)
    meas.touch()
    with pytest.raises(ValueError, match="Unplanned file in Phase 9D archive"):
        sources.check_staging()


def test_freeze_requires_identical_offline_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "PUBLIC", tmp_path / "pub.json")
    monkeypatch.setattr(study, "PRIVATE", tmp_path / "priv.json")
    monkeypatch.setattr(study, "RUN", tmp_path / "run")
    plan = dict(roster_sha256="abc")
    runs = iter([({"a": 1}, plan), ({"a": 2}, plan)])
    monkeypatch.setattr(study, "_build", lambda *, online: next(runs))
    with pytest.raises(ValueError, match="differ"):
        study.freeze()
    assert not study.PUBLIC.exists() and not study.PRIVATE.exists()
    study.PUBLIC.write_bytes(b"{}")
    with pytest.raises(ValueError, match="already frozen"):
        study.freeze()


def test_binding_matches_protocol_hash_and_rejects_tampered_plan(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    bound = study.binding()
    assert bound["protocol_sha256_lf"] == sources.PROTOCOL_SHA256_LF
    fake_plan = dict(
        schema="phase9d.preregistration.v1",
        binding=bound,
        imagery_authorized=True,
        measurements_opened=0,
        scored_windows=0,
        labels_admitted=0,
        automatic_promotion=False,
        recall=None,
        precision=None,
    )
    bad = tmp_path / "bad.json"
    bad.write_text(
        json.dumps(dict(plan=fake_plan, plan_sha256=digest(fake_plan))),
        encoding="utf-8",
    )
    monkeypatch.setattr(study, "PUBLIC", bad)
    with pytest.raises(ValueError, match="Changed Phase 9D preregistration"):
        study.verify()


def test_public_preregistration_is_bound_and_aggregate() -> None:
    raw = study.PUBLIC.read_text(encoding="utf-8")
    record = json.loads(raw)
    plan = record["plan"]
    expected = "d1b1e257b28efee5ba31833e338d122937657cf977097c5724fa2dc667da9df3"
    assert study.verify() == record["plan_sha256"] == digest(plan) == expected
    assert plan["imagery_authorized"] is False
    assert plan["measurements_opened"] == 0
    assert plan["scored_windows"] == 0
    assert plan["labels_admitted"] == 0
    assert plan["automatic_promotion"] is False
    assert plan["recall"] is None and plan["precision"] is None
    assert plan["clearance"]["cleared_orbits"] == 89
    assert plan["clearance"]["selected_orbits"] == 20
    assert plan["clearance"]["unopened_reserve_orbits"] == 69
    assert plan["clearance"]["inventory"]["remaining_access_gaps"] == 0
    assert plan["ais"]["download"]["acquired_days"] == 20
    assert plan["ais"]["download"]["failed_days"] == 0
    layout = plan["layout"]
    assert layout["windows"] == layout["distinct_transmitters"] == 88
    assert layout["distinct_orbits"] == 11
    assert layout["by_size_bin"] == {
        "5to14": 20,
        "15to24": 16,
        "25to49": 25,
        "50plus": 27,
    }
    assert layout["under25_rollup"] == {"windows": 36, "distinct_orbits": 7}
    assert layout["ranges"] == 372
    assert layout["compressed_bytes"] == 312_512_460
    assert layout["storage_radius_m_max"] <= 20_000
    for forbidden in (
        '"lon":',
        '"lat":',
        '"mmsi":',
        '"vessel_name":',
        '"product_id":',
        '"orbit":',
        '"token":',
        '"centre_lon_lat":',
        '"tile_xy_offset_length":',
        ".SAFE",
    ):
        assert forbidden not in raw
