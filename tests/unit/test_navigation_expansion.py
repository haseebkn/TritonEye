"""Expansion replay with synthetic catalogues, minute fixes and native seconds."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from agents import navigation_expansion as nav
from agents.artifacts import digest
from agents.public_tracks import Fix

_START = datetime(2024, 6, 12, tzinfo=UTC)
_GROUP = "S1A_003456_00ABCD"
_VOYAGE = "MSM129_2"
_Row = dict[str, Any]


def test_combined_inventory_uses_groups_and_keeps_ids_private() -> None:
    evidence = Path(__file__).resolve().parents[2] / "docs" / "evidence"
    original = json.loads(
        (evidence / "navigation_refinement_20261212.json").read_bytes()
    )
    extra = json.loads((evidence / "navigation_expansion_20261212.json").read_bytes())
    totals = extra["totals"]
    assert extra["phase2_run"] == original["phase2_run"] == nav.PHASE2_RUN
    assert not totals["phase2_candidate_datatake_overlap"]
    assert totals["archive_rows"] + original["archive_rows"] == 19_762_699
    assert totals["new_robust_datatakes"] + original["totals"]["candidates"] == 15
    assert extra["by_polarization"]["HH/HV"]["new_robust_datatakes"] == 6
    assert extra["navigation_separation"] == {
        "guard_m": 10_000,
        "new_vs_original": {"pairs": 54, "within_guard": 0},
        "within_new": {"pairs": 15, "within_guard": 1},
    }
    assert not extra["training_approved"] and not extra["labels_admitted"]
    for key in ("lat", "lon", "product_id", "acquisition_group", "GeoFootprint"):
        assert f'"{key}":' not in json.dumps(extra)


def _box(west: float = -55.5, east: float = -53.5) -> _Row:
    ring = [[west, 48], [east, 48], [east, 51], [west, 51], [west, 48]]
    return {"type": "Polygon", "coordinates": [ring]}


_AREA = _box(-57, -50)


def _scene(
    idx: int = 1,
    *,
    pol: str = "DV",
    geometry: _Row | None = None,
) -> _Row:
    suffix = "BEEF_COG" if idx > 1 else "ABCD"
    return {
        "Id": str(UUID(int=idx)),
        "Name": (
            f"S1A_IW_GRDH_1S{pol}_20240612T000005_20240612T000030_"
            f"003456_00ABCD_{suffix}.SAFE"
        ),
        "ContentDate": {"Start": "2024-06-12T00:00:05Z", "End": "2024-06-12T00:00:30Z"},
        "GeoFootprint": geometry or _box(),
    }


def _bundle(rows: list[_Row]) -> None:
    (nav.OUTPUT / "catalogue.json").write_text(json.dumps(rows), encoding="utf-8")


def _page(*items: _Row, name: str = _VOYAGE) -> _Row:
    return {
        "voyage": name,
        "url": nav.voyage_url([_START.date()], _AREA),
        "page": {"@odata.count": len(items), "value": list(items)},
    }


@pytest.fixture
def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Row:
    state: _Row = {"old": set(), "gap": -1, "checked": [], "conflict": False}

    def track(name: str, intervals: Any = None) -> tuple[list[Fix], _Row]:
        seconds = [0, 60] if intervals is None else range(61)
        fixes = [
            Fix(_START + timedelta(seconds=i), -54.5, 49.5)
            for i in seconds
            if i != state["gap"]
        ]
        return fixes, {"rows": 61, "flag_counts": {"1": 61}}

    def check(hit: _Row, *, polarization: str) -> _Row:
        assert hit["catalogue_record"]["GeoFootprint"]["type"] == "Polygon"
        assert hit["bracket_seconds"] == 60
        state["checked"].append(polarization)
        return {
            "known_identity_match": False,
            "proposed_roi_conflict": state["conflict"],
            "full_scene_intersects_held_out_scene": True,
        }

    monkeypatch.setattr(nav, "OUTPUT", tmp_path)
    monkeypatch.setattr(nav, "TRACKS", {_VOYAGE: nav.TRACKS[_VOYAGE]})

    def baseline() -> tuple[_Row, set[str], list[_Row]]:
        coarse = [
            {
                "acquisition_group": group,
                "lon": -54,
                "lat": 49,
                "movement_buffer_m": 1500,
            }
            for group in state["old"]
        ]
        return _AREA, state["old"], coarse

    monkeypatch.setattr(nav, "_baseline", baseline)
    monkeypatch.setattr(nav, "read_track", track)
    monkeypatch.setattr(nav, "check_exposure", check)
    monkeypatch.setattr(nav, "ensure_track", lambda *_a, **_k: pytest.fail("download"))
    monkeypatch.setattr(nav.PublicCache, "_download", lambda *_: pytest.fail("network"))
    _bundle([_page(_scene(), _scene(2))])
    return state


def test_separation_counts_each_native_pair_once_and_keeps_all_variants() -> None:
    def proposal(group: str, lon: float) -> _Row:
        return dict(acquisition_group=group, lat=49, lon=lon, movement_buffer_m=1000)

    original = [proposal("original", -54)]
    new = [proposal("a", -54), proposal("b", -51), proposal("b", -53.99)]
    public, local = nav._separation(original, new)
    assert public["new_vs_original"] == {"pairs": 2, "within_guard": 2}
    assert public["within_new"] == {"pairs": 1, "within_guard": 1}
    assert local["within_new"] == [["a", "b"]]
    assert nav._separation(original, new[:2])[0]["within_new"]["within_guard"] == 0
    with pytest.raises(ValueError, match="Repeated"):
        nav._separation(original, original)


def test_aliases_rechecked_once_without_sharing_scene_details(replay: _Row) -> None:
    public, private = nav.assess()
    assert public["private_evidence_sha256"] == digest(private)
    totals = public["totals"]
    assert totals["catalogue_records"] == 2
    assert (
        totals["aliases_removed"] == totals["slices"] == totals["candidate_slices"] == 1
    )
    assert totals["new_robust_datatakes"] == totals["exposure_checks"] == 1
    assert totals["full_scene_overlaps"] == 1
    assert totals["new_robust_datatakes_without_roi_conflict"] == 1
    assert replay["checked"] == ["VV/VH"]
    row = private["voyages"][_VOYAGE]["candidates"][0]
    assert row["refined"]["bracket_seconds"] == 1
    assert row["refined"]["movement_buffer_m"] < row["coarse"]["movement_buffer_m"]
    assert not public["imagery_cleared"] and not public["training_approved"]
    assert public["labels_admitted"] == 0
    text = json.dumps(public)
    assert all(
        s not in text for s in (_GROUP, _scene()["Id"], "-54.5", "49.5", "2024-06")
    )


def test_variant_consensus_preserves_original_multi_geometry(replay: _Row) -> None:
    wrapped = {"type": "MultiPolygon", "coordinates": [_box()["coordinates"]]}
    _bundle([_page(_scene(), _scene(2, geometry=wrapped))])
    public, private = nav.assess()
    counts = public["totals"]
    assert counts["candidate_slices"] == counts["exposure_checks"] == 2
    assert counts["variant_stems"] == counts["candidate_variant_stems"] == 1
    assert counts["variant_disagreement_stems"] == 0
    assert counts["new_robust_stems"] == counts["new_robust_datatakes"] == 1
    assert "MultiPolygon" in json.dumps(private)


@pytest.mark.parametrize("west", [-54.5, -53])
def test_variant_disagreement_never_counts_as_robust(replay: _Row, west: float) -> None:
    _bundle([_page(_scene(), _scene(2, geometry=_box(west, -52)))])
    counts = nav.assess()[0]["totals"]
    assert counts["variant_disagreement_stems"] == 1
    assert counts["direct_interior_slices"] == 1
    assert counts["new_robust_datatakes"] == 0
    assert counts["new_robust_datatakes_without_roi_conflict"] == 0


def test_all_edges_and_gaps_retained_without_exposure(replay: _Row) -> None:
    replay["gap"] = 11
    public, _ = nav.assess()
    assert public["totals"]["recheck_outcomes"] == {"no_direct_support": 1}
    replay["gap"] = -1
    _bundle([_page(_scene(geometry=_box(-54.5)))])
    assert nav.assess()[0]["totals"]["recheck_outcomes"] == {"edge": 1}
    assert not replay["checked"]


def test_original_candidate_and_roi_conflicts(replay: _Row) -> None:
    _bundle([_page(_scene(pol="DH"))])
    replay["old"].add(_GROUP)
    public, _ = nav.assess()
    assert public["totals"]["phase2_catalogue_datatake_overlap"] == 1
    assert public["totals"]["phase2_candidate_datatake_overlap"] == 1
    assert public["totals"]["new_robust_datatakes"] == 0
    assert not replay["checked"]
    replay["old"].clear()
    replay["conflict"] = True
    counts = nav.assess()[0]["by_polarization"]["HH/HV"]
    assert replay["checked"] == ["HH/HV"]
    assert counts["prior_roi_conflicts"] == 1
    assert counts["new_robust_datatakes_without_roi_conflict"] == 0


def test_same_acquisition_across_voyages_is_never_counted_twice(
    replay: _Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setitem(nav.TRACKS, "MSM120", nav.TRACKS[_VOYAGE])
    _bundle([_page(_scene()), _page(_scene(), _scene(2), name="MSM120")])
    public, _ = nav.assess()
    counts = public["totals"]
    assert counts["candidate_observations"] == 2
    assert counts["repeated_records"] == counts["aliases_removed"] == 1
    assert counts["slices"] == counts["candidate_slices"] == counts["datatakes"] == 1
    assert counts["new_robust_datatakes"] == 1
    assert len(public["by_vessel_group"]) == 1
    _bundle([_page(_scene()), _page(_scene(geometry=_box(-54)), name="MSM120")])
    with pytest.raises(ValueError, match="UUID differs"):
        nav.assess()


def test_no_records_is_valid_but_incomplete_or_mismatched_pages_are_not(
    replay: _Row,
) -> None:
    _bundle([_page()])
    assert nav.assess()[0]["totals"]["candidate_slices"] == 0
    for bad in (
        [],
        [_page(), _page()],
        [{**_page(), "url": "wrong"}],
        [_page(name="unknown")],
    ):
        _bundle(bad)
        with pytest.raises(ValueError):
            nav.assess()


def test_cli_requires_exact_private_replay(replay: _Row) -> None:
    assert nav.main([]) == 0
    summary = next(nav.OUTPUT.glob("runs/*/public_summary.json"))
    assert nav.main(["--verify", str(summary)]) == 0
    copy = nav.OUTPUT / "aggregate.json"
    copy.write_bytes(summary.read_bytes())
    summary.write_bytes(b"{}")
    assert nav.main(["--verify", str(copy)]) == 1
    summary.write_bytes(copy.read_bytes())
    local = summary.with_name("private.json")
    local.write_bytes(b"{}")
    assert nav.main(["--verify", str(summary)]) == 1
    assert local.read_bytes() == b"{}"


def test_download_uses_approved_catalogue_cache_for_offline_replay(
    replay: _Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def ensure(name: str, *, offline: bool) -> None:
        calls.append((name, offline))

    def download(cache: nav.PublicCache, url: str) -> bytes:
        assert url == _page()["url"]
        return json.dumps(_page(_scene())["page"]).encode()

    monkeypatch.setattr(nav, "ensure_track", ensure)
    monkeypatch.setattr(nav.PublicCache, "_download", download)
    assert nav.main(["--download"]) == 0
    summary = next(nav.OUTPUT.glob("runs/*/public_summary.json"))
    assert json.loads(summary.read_bytes())["catalogue_source"] == "cache"
    monkeypatch.setattr(nav.PublicCache, "_download", lambda *_: pytest.fail("network"))
    assert nav.main(["--verify", str(summary)]) == 0
    assert calls == [(_VOYAGE, False)]
