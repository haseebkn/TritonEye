"""Synthetic and public controls for the offline HV margin comparison."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from agents import phase9a
from agents import phase9d1_margin as study
from agents import phase9d1_margin_run as run
from agents import phase9d1_support_run as support
from agents.artifacts import digest
from agents.phase9b_sample import STRATA

Row = dict[str, Any]


def ranking() -> Row:
    peaks: list[Row] = []
    refs: list[Row] = []
    for x, (reason, hh, hv, margin) in enumerate(
        [
            ("dual", 9, 3, -1),
            ("dual", 8, 7, 8),
            ("strong_hv", 3, 5, 4),
            ("supported_hv", 3, 5, 2),
            ("hh_only", 8, 2, -3),
            ("hh_only", 10, 1, -8),
            ("defer", 12, 10, -1),
        ],
        250,
    ):
        common = dict(xy=[x, 256], reason=reason)
        peaks.append(dict(common, hh_contrast_3_db=hh, strict=x == 250))
        refs.append(
            dict(
                common,
                contrast_3_db=hv,
                contrast_5_db=hv - 1,
                sector_spread_db=1,
                support=3,
                hv_margin_db=margin,
            )
        )
    return dict(
        rule=phase9a.RULE,
        hh_cutoff_db=phase9a.HH_CUTOFF_DB,
        rows=peaks,
        reference=dict(rows=refs),
        strict_xy=[[250, 256]],
        priority_xy=[p["xy"] for p in peaks[:-1]],
    )


def test_order_boundaries_and_preservation() -> None:
    data = ranking()
    original = deepcopy(data)
    base = [[250, 256], [255, 256]]
    assert len(set(study.GRID)) == 146
    assert study.select(data, study.GRID[0]) == base
    assert study.select(data, study.Rule("85", -3, 4)) == [
        [250, 256],
        [252, 256],
        [254, 256],
        [255, 256],
    ]
    assert study.select(data, study.Rule("71", "any", "any")) == base
    assert study.select(data, study.Rule("single", "off", 2)) == [
        [250, 256],
        [252, 256],
        [253, 256],
        [255, 256],
    ]
    for rule in study.GRID:
        points = study.select(data, rule)
        assert all(p in points for p in base)
        assert [251, 256] not in points
        assert points == [p for p in data["priority_xy"] if p in points]
    assert data == original


@pytest.mark.parametrize(
    "i,value", [(2, 3.99), (3, -0.01), (3, 4), (4, float("nan")), (5, float("inf"))]
)
def test_reject_bad_margin(i: int, value: float) -> None:
    data = ranking()
    data["reference"]["rows"][i]["hv_margin_db"] = value
    with pytest.raises(ValueError, match="margin"):
        study.ranked_peaks(data)


def peak(family: str, margin: float) -> study.Peak:
    return study.Peak(False, frozenset({"85"}), family, margin)


def test_joint_ceiling_ties_overlap_and_multiple_peaks() -> None:
    # A cutoff accepting the 1 dB target must also accept a coastal tie.
    missed = [
        study.Match("a", "5to14", [peak("hv", 1), peak("hv", 5), peak("hh", -1)]),
        study.Match("b", "15to24", [peak("hv", 1)]),
        study.Match("c", "15to24", [peak("hh", -2)]),
        study.Match("d", "5to14", [peak("hv", 3.5)]),
    ]
    water: study.Water = {s: [] for s in STRATA}
    water["coastal"] = [[peak("hv", 1)]]
    water["ice_context"] = [[peak("hh", -2), peak("hv", 3.5)], [peak("hv", 0)]]
    budget = dict.fromkeys(STRATA, 0)
    for k, want in enumerate([1, 2, 3]):
        budget["ice_context"] = k
        result = study.diagnostics("85", missed, water, budget)
        assert result["maximum_additional_matches"] == want
    hv = result["profiles"]["hv"]
    assert hv["missed"]["median_db"] == 3.5
    assert hv["missed"]["survivors"]["4"] == 1
    assert hv["winter_passes"]["any"] == 2
    assert hv["winter_passes"]["2"] == 1
    assert result["profiles"]["hh"]["missed"]["median_db"] is None


def test_headroom_and_disabled_families() -> None:
    area = dict.fromkeys(STRATA, 140.715)
    budget = study.headroom(dict.fromkeys(STRATA, 6), area)
    assert budget == dict.fromkeys(STRATA, 0)
    with pytest.raises(ValueError, match="budget"):
        study.headroom(dict.fromkeys(STRATA, 7), area)
    water: study.Water = {s: [] for s in STRATA}
    assert study.diagnostics("85", [], water, budget)["maximum_additional_matches"] == 0


def test_pass_reselection_excludes_all_peaks_from_a_pass() -> None:
    # Each family alone uses the last available water peak. Combined they fail.
    water: study.Water = {s: [] for s in STRATA}
    base = study.Peak(True, frozenset(), "dual", 0)
    water["coastal"] = [[base] * 5 + [peak("hv", 5), peak("hh", 2)]]
    cases = [
        study.Match("a", "5to14", [peak("hv", 5)]),
        study.Match("a", "15to24", [peak("hv", 5), peak("hv", 2)]),
        study.Match("b", "5to14", [peak("hh", 2)]),
        study.Match("c", "50plus", [peak("hh", 2)]),
        study.Match("d", "25to49", [peak("hh", 2)]),
    ]
    report = study.compare(cases, water, dict.fromkeys(STRATA, 140.715))
    assert study.GRID[report["best"]["all"]] == study.Rule("85", "off", "any")
    assert report["under25_retention"]["hits"] == 2
    assert report["pass_reselection"]["hits"] == 0
    assert report["additional_gains"] == dict(passes=1, largest=2)
    assert report["development_criteria_met"] is False


def test_public_evidence() -> None:
    report = run.verify()
    assert digest(report) == (
        "9b575ba9b192937f500f42f1870e2593a4f84a6456b05aed19a5a4431ea39f72"
    )
    assert report["binding"]["reference"] == "phase75"
    assert report["binding"]["independent_testing"] is False
    assert report["grid"][0]["under25"] == 24
    winner = report["best"]["all"]
    assert study.GRID[winner] == study.Rule("85", -3, 2)
    assert report["grid"][winner]["under25"] == 29
    assert report["pass_reselection"] == dict(
        hits=27, denominator=32, choices={"2": 1, "20": 6}
    )
    assert report["development_criteria_met"] is False
    report["diagnostics"]["85"]["profiles"]["hv"]["water"]["coastal"]["survivors"][
        "any"
    ] += 1
    with pytest.raises(ValueError, match="trigger counts"):
        run.validate(report, support.verify())
