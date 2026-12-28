"""Phase 8E metadata screening uses no radar, private data or network."""

from pathlib import Path
from typing import Any
from zipfile import ZipFile

import pytest

from agents import expansion_tracks, mastertrack_source
from agents import phase8e_screen as s
from agents import public_navigation as nav
from agents.public_tracks import Fix

AREA = {
    "type": "Polygon",
    "coordinates": [[[-51, 49], [-49, 49], [-49, 51], [-51, 51], [-51, 49]]],
}
ITEM = {
    "Name": "S1A_IW_GRDH_1SDH_20160101T001500_20160101T001525_012345_123ABC_1234.SAFE",
    "Online": True,
    "ContentDate": {
        "Start": "2016-01-01T00:15:00.123Z",
        "End": "2016-01-01T00:15:25.123Z",
    },
    "GeoFootprint": AREA,
}


def _track(lat: float) -> s.Positions:
    return {t: Fix(t, -50.0, lat) for t in s._span(ITEM)}


def test_pair_needs_distinct_hulls_and_counts_each_orbit_once() -> None:
    passes = [ITEM, dict(ITEM, Name=str(ITEM["Name"]).replace("123ABC", "456ABC"))]
    tracks = {"MSM111": _track(50), "M212": _track(50.001)}
    result = s._scan(passes, tracks, AREA, {}, set())
    assert result["direct_physical_passes"] == 1
    assert result["direct_pass_voyage_intersections"] == 2
    assert result["new_close_pair_lead_passes"] == 1
    tracks["M212"] = _track(50.002)
    result = s._scan(passes, tracks, AREA, {}, set())
    assert result["new_simultaneous_distinct_hull_passes"] == 1
    assert result["new_close_pair_lead_passes"] == 0
    del tracks["M212"]
    tracks["MSM120"] = _track(50.001)
    assert not s._scan(passes, tracks, AREA, {}, set())[
        "new_simultaneous_distinct_hull_passes"
    ]


def test_hold_and_exposed_orbit_precede_voyage() -> None:
    tracks = {"MSM111": _track(50), "M212": _track(50.001)}
    blocked = {"S1A_012345": "existing_hold"}
    result = s._scan([ITEM], tracks, AREA, blocked, {"M212"})
    assert result["outcomes"] == {"existing_hold": 2}
    assert result["new_track_passes"] == 0
    result = s._scan([ITEM], tracks, AREA, {}, {"M212"})
    assert result["outcomes"] == {
        "previous_voyage": 1,
        "pending_full_exposure_check": 1,
    }
    assert result["new_track_passes"] == 1
    assert not result["new_close_pair_lead_passes"]


def test_legacy_lead_is_never_silently_treated_as_new(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(s, "_inventory", lambda ids: ([], [], set(), {}))
    excluded, voyages = s._excluded()
    prior = s._receipt("phase8e_prior")["groups"]
    assert len(prior) == 34
    assert all(s._orbit(g) in excluded for g in prior)
    assert excluded["S1C_003929"] == "prior_staging"
    assert excluded["S1A_054478"] == "v7_pass"
    assert excluded["S1A_017803"] == "v8_pass"
    assert {"M184", "M213", "Amundsen-2017"}.issubset(voyages)


def test_no_support_from_discontinuous_or_incomplete_fixes() -> None:
    times = s._span(ITEM)
    assert len(times) == 47
    fixes = _track(50)
    assert s._inside(times, fixes, AREA, AREA)
    assert not s._inside(times, _track(48), AREA, AREA)
    for at in (times[0], times[14], times[-1]):
        changed = fixes.copy()
        del changed[at]
        assert not s._inside(times, changed, AREA, AREA)
        changed[at] = Fix(at, -50, 50.001)
        assert not s._inside(times, changed, AREA, AREA)


def test_discard_offline_and_cog_variants() -> None:
    products = [
        dict(ITEM, Online=False),
        dict(ITEM, Name=str(ITEM["Name"]).replace(".SAFE", "_COG.SAFE")),
    ]
    result = s._scan(products, {"M212": _track(50)}, AREA, {}, set())
    assert result["direct_physical_passes"] == 0


def test_unqualified_sources_do_not_supply_track_seconds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "test.zip"
    stamps = [t.replace(tzinfo=None).isoformat().encode() for t in s._span(ITEM)]
    with ZipFile(path, "w") as archive:
        archive.writestr(
            "M184_mastertrack.txt",
            expansion_tracks._HEADER
            + b"\n"
            + b"".join(
                stamp + b"\t50\t-50\t" + flag + b"\n"
                for stamp, flag in zip(stamps, (b"2", b"INTERP", b"1"))
            ),
        )

    def offline_track(name: str, *, offline: bool) -> Path:
        assert offline
        return path

    monkeypatch.setattr(expansion_tracks, "ensure_track", offline_track)
    fixes = s._track("M184", set(stamps))
    assert list(fixes) == [s._span(ITEM)[2]]


def test_missing_high_rate_inputs_cannot_trigger_download(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def denied(*args: object, **kwargs: object) -> None:
        pytest.fail("Unexpected navigation download")

    monkeypatch.setattr(nav, "ROOT", tmp_path)
    monkeypatch.setattr(expansion_tracks, "ROOT", tmp_path)
    for module in (mastertrack_source, expansion_tracks):
        monkeypatch.setattr(module, "_download", denied)
    for voyage in ("M212", "M184"):
        with pytest.raises(ValueError, match="Missing offline"):
            s._track(voyage, set())


def test_summary_verifier_detects_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    path = tmp_path / "aggregate.json"
    result: dict[str, Any] = {"verified": False}
    monkeypatch.setattr(s, "OUTPUT", path)
    monkeypatch.setattr(s, "report", lambda: result)
    monkeypatch.setattr("sys.argv", ["screen", "--publish"])
    s.main()
    monkeypatch.setattr("sys.argv", ["screen", "--verify"])
    s.main()
    result["verified"] = True
    with pytest.raises(ValueError, match="receipt changed"):
        s.main()
