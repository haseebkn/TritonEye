"""Synthetic proposals and aggregate records only. No network or SAR data."""

import json
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_hh_inventory as inv
from agents.artifacts import digest

Row = dict[str, Any]
_GROUP = "S1A_012345_00ABCD"
_NAME = "S1A_IW_GRDH_1SDH_20220818T010125_20220818T010150_012345_00ABCD_A12F.SAFE"
_PRIOR = {"center": inv._xy(-58, 51), "radius": 15_000}


def _row(cog: bool = False) -> Row:
    key = "alternate" if cog else "primary"
    name = _NAME.replace("A12F.", "4321_COG.") if cog else _NAME
    return {
        "voyage": "M184",
        "source": "expansion",
        "reference_datatake": False,
        "coarse": {
            "acquisition_group": _GROUP,
            "product_name": name,
            "catalogue_record": {"Online": True},
            "lon": -52.101,
            "lat": 51.304,
            "polarization": "HH/HV",
            "start_utc": "2022-08-18T01:01:25Z",
            "product_id": key,
            "movement_buffer_m": 1500,
        },
        "refined": {"lon": -52.1, "lat": 51.3, "product_id": key},
        "exposure": {
            "proposed_roi_radius_m": 6000,
            "separation_guard_m": 10_000,
            "known_identity_match": False,
            "proposed_roi_conflict": False,
            "proposed_roi_inside_footprint": True,
        },
    }


def test_input_receipts_remain_bound() -> None:
    for stage, key in inv._RUNS.items():
        name = (
            "public_navigation_20261211.json"
            if stage == "phase2"
            else f"navigation_{stage}_20261212.json"
        )
        assert digest(json.loads((inv.EVIDENCE / name).read_bytes())) == key


@pytest.mark.parametrize("bad", ["receipt", "public_summary", "private"])
def test_release_checks_every_link(
    bad: str, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    private = {"x": 123}
    public = {"private_evidence_sha256": digest(private)}
    key = digest(public)
    monkeypatch.setitem(inv._RUNS, "expansion", key)
    monkeypatch.setattr(inv, "ROOT", tmp_path)
    monkeypatch.setattr(inv, "EVIDENCE", tmp_path)
    root = tmp_path / "expansion" / "runs" / key
    root.mkdir(parents=True)
    receipt = tmp_path / "navigation_expansion_20261212.json"
    receipt.write_bytes(inv._json(public))
    (root / "public_summary.json").write_bytes(inv._json(public))
    (root / "private.json").write_bytes(inv._json(private))
    assert inv._release("expansion") == (public, private)
    path = receipt if bad == "receipt" else root / f"{bad}.json"
    path.write_text("{}")
    with pytest.raises(ValueError, match="Unverified"):
        inv._release("expansion")


@pytest.mark.parametrize(
    "bad",
    [
        _NAME.replace("1SDH", "1SDV"),
        _NAME.replace("_IW_", "_EW_"),
        _NAME.replace("S1A", "S1C"),
        _NAME.replace(".SAFE", "_COG.SAFE"),
        _NAME.replace("20220818", "20229999"),
        "../" + _NAME,
    ],
)
def test_archive_route_never_uses_a_foreign_or_cog_identity(bad: str) -> None:
    with pytest.raises(ValueError):
        inv._archive_prefix({"product_name": bad, "acquisition_group": _GROUP})


def test_pair_and_actual_read_guards_exclude_both_boundaries() -> None:
    a = _row()
    x, y = inv._xy(a["coarse"]["lon"], a["coarse"]["lat"])
    prior = {"center": (x + 31_000, y), "radius": 15_000}
    held = inv._group([a], {_GROUP}, prior)
    assert held["hold_reasons"] == ["near_navigation_proposal", "near_previous_read"]
    assert held["archive_prefix"] is None
    assert not inv._group([a], set(), {**prior, "radius": 14_999})["hold_reasons"]


@pytest.mark.parametrize(
    "changed,reason",
    [
        ({"known_identity_match": True}, "prior_identity"),
        ({"proposed_roi_inside_footprint": False}, "outside_footprint"),
        ({"proposed_roi_conflict": True}, "prior_roi_conflict"),
    ],
)
def test_any_variant_can_block_an_entire_acquisition(changed: Row, reason: str) -> None:
    other = _row(True)
    other["exposure"].update(changed)
    result = inv._group([other, _row()], set(), _PRIOR)
    assert result["hold_reasons"] == [reason]
    assert result["archive_prefix"] is None


@pytest.mark.parametrize(
    "bad", ["vessel", "position", "radius", "product_id", "original"]
)
def test_rejects_ambiguous_navigation(bad: str) -> None:
    other = _row(True)
    if bad == "vessel":
        other["voyage"] = "MSM123"
    elif bad == "position":
        other["refined"]["lat"] += 1
    elif bad == "radius":
        other["exposure"]["proposed_roi_radius_m"] -= 1
    elif bad == "product_id":
        other["refined"]["product_id"] = "wrong"
    elif bad == "original":
        other = _row()
    with pytest.raises(ValueError):
        inv._group([other, _row()], set(), _PRIOR)


def test_aliases_and_private_output_are_not_counted_twice(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        inv, "_sources", lambda: ([_row(True), _row()], set(), _PRIOR, 1)
    )
    public, private = inv.assess()
    assert public["private_evidence_sha256"] == digest(private)
    assert public["excluded_edge_groups"] == 1
    assert public["by_year_platform"]["2022_S1A"] == public["totals"]
    assert (
        public["totals"]["groups"]
        == public["totals"]["isolated_metadata_proposals"]
        == 1
    )
    assert public["archives_probed"] == public["labels_admitted"] == 0
    assert not any(
        public[key]
        for key in (
            "water_verified",
            "imagery_cleared",
            "detector_run",
            "split_assigned",
            "identity_verified",
            "training_approved",
            "evaluation_approved",
        )
    )
    assert all(
        s not in json.dumps(public)
        for s in (
            _GROUP,
            _NAME,
            "2022-08-18",
            "https://",
            "-52.1",
            "51.3",
            "product_id",
        )
    )
    (item,) = private["groups"]
    assert item["candidate"]["product_name"] == _NAME
    assert len(item["retained_variant_ids"]) == 2
    assert item["vessel_group"] == "Meteor"
    assert item["archive_prefix"].endswith(f"/IW/DH/{_NAME.removesuffix('.SAFE')}/")
    assert public["by_vessel_group"]["Meteor"]["voyages"] == ["M184", "M212", "M213"]


def test_cli_is_offline_and_fails_on_private_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inv, "OUTPUT", tmp_path)
    monkeypatch.setattr(inv, "_sources", lambda: ([_row()], set(), _PRIOR, 0))
    assert inv.main([]) == inv.main([]) == 0
    (summary,) = tmp_path.glob("*/public_summary.json")
    assert inv.main(["--verify", str(summary)]) == 0
    local = summary.with_name("private.json")
    local.write_text("{}")
    assert inv.main(["--verify", str(summary)]) == 1
    assert inv.main([]) == 1 and local.read_bytes() == b"{}"
    with pytest.raises(SystemExit):
        inv.main(["--download"])
