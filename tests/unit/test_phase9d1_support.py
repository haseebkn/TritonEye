"""Phase 9D.1 feature, selection and public evidence checks."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

import pytest

from agents import phase9a
from agents import phase9d1 as prior
from agents import phase9d1_run as source
from agents import phase9d1_support as study
from agents import phase9d1_support_run as run
from agents.artifacts import digest
from agents.phase9b_sample import STRATA

Row = dict[str, Any]


def ranking() -> Row:
    peaks: list[Row] = []
    refs: list[Row] = []
    for x, (trigger, hh, hv) in enumerate(
        [
            ("dual", 10, 0),
            ("dual", 8, 2),
            ("strong_hv", 3, 5),
            ("supported_hv", 3, 5),
            ("hh_only", 10, 4),
            ("hh_only", 6, 2),
            ("defer", 10, 10),
        ],
        250,
    ):
        common = dict(xy=[x, 256], reason=trigger)
        peaks.append(dict(common, hh_contrast_3_db=hh, strict=x == 250))
        refs.append(
            dict(
                common,
                contrast_3_db=hv,
                contrast_5_db=hv - 1,
                support=0 if x == 250 else 3,
                sector_spread_db=1.0,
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


def test_frozen_lists_and_anchors() -> None:
    data = ranking()
    original = deepcopy(data)
    assert len(set(study.GRID)) == 129
    for rule in study.GRID:
        selected = study.select(data, rule)
        anchor = prior.select(data, prior.GRID[rule.anchor])
        assert selected == [xy for xy in anchor if xy in selected]
        assert selected[0] == [250, 256]
        if not rule.active():
            assert selected == anchor
    assert data == original


def test_boundaries_and_trigger_families() -> None:
    data = ranking()
    assert study.select(data, study.Rule(55, 3, 1, 1)) == [
        [250, 256],
        [252, 256],
        [253, 256],
        [254, 256],
    ]
    refs = data["reference"]["rows"]
    refs[2]["support"] = 2
    refs[3]["sector_spread_db"] = 1.01
    refs[4]["contrast_5_db"] = 3.01
    assert study.select(data, study.Rule(55, 3, 1, 1)) == data["strict_xy"]


@pytest.mark.parametrize(
    "field,value",
    [
        ("support", -1),
        ("support", 10),
        ("support", True),
        ("support", 1.0),
        ("sector_spread_db", -0.1),
        ("sector_spread_db", float("inf")),
        ("contrast_5_db", float("nan")),
    ],
)
def test_bad_features(field: str, value: object) -> None:
    data = ranking()
    data["reference"]["rows"][2][field] = value
    with pytest.raises(ValueError, match="HV structure"):
        study.select(data, study.Rule(55))


def test_inclusive_gate_and_one_hit_per_forecast() -> None:
    entry: Row = dict(
        window=[10, 20], forecast=dict(target=[275, 276]), orbit="a", size_bin="5to14"
    )
    hit = study.match(entry, ranking())
    assert hit is not None and len(hit.peaks) == 1
    entry["forecast"]["target"][0] += 0.01
    assert study.match(entry, ranking()) is None
    entry["forecast"]["target"][0] = 265
    many = study.match(entry, ranking())
    assert many is not None and len(many.peaks) == 6
    water: dict[str, list[study.Peak]] = {k: [] for k in STRATA}
    report = study.compare(
        [many, study.Match("b", "5to14", hit.peaks)],
        water,
        dict.fromkeys(STRATA, 110.0),
    )
    assert report["priority"]["5to14"] == 2
    assert report["grid"][0]["under25"] == 1
    assert report["under25_retention"]["hits"] == 2


def test_coastal_bound_counts_forecasts_and_respects_family() -> None:
    equal = study.Peak(False, "hh_only", frozenset({55}), 4, 1, 2)
    smooth = study.Peak(False, "hh_only", frozenset({55}), 3, 0.5, 1)
    hv = study.Peak(False, "hv", frozenset({55}), 2, 1, 1)
    strict = study.Peak(True, "dual", frozenset(), 1, 3, 0)
    group = [
        study.Match("a", "5to14", [equal]),
        study.Match("b", "5to14", [smooth, smooth]),
        study.Match("a", "15to24", [hv]),
        study.Match("c", "15to24", [strict, hv]),
    ]
    water = {s: ([equal] if s == "coastal" else []) for s in STRATA}
    d = study.diagnostic(55, group, water)
    assert d["missed_forecasts_with_addition"] == 3
    assert d["coastal_ceiling"] == dict(
        support=2, spread=3, concentration=2, spatial=2, all=3
    )
    assert d["in_gate"]["hv"]["medians"] is None
    assert d["in_gate"]["hh_only"]["medians"]["support"] == 3


def test_whole_pass_exclusion_and_workload_limit() -> None:
    # One coastal addition rules out either unfiltered anchor.
    strict = study.Peak(True, "dual", frozenset(), 0, 0, 0)
    coast = study.Peak(False, "hh_only", frozenset({55, 25}), 0, 4, 0)
    only_support = study.Peak(False, "hh_only", frozenset({55, 25}), 4, 4, 0)
    only_spread = study.Peak(False, "hh_only", frozenset({55, 25}), 0, 1, 0)
    group = [
        study.Match("a", "5to14", [only_support]),
        study.Match("a", "15to24", [only_support]),
        study.Match("b", "5to14", [only_spread]),
        study.Match("c", "50plus", [only_spread]),
    ]
    water = {s: ([strict] * 6 + [coast] if s == "coastal" else []) for s in STRATA}
    q = study.compare(group, water, dict.fromkeys(STRATA, 140.715))
    best = q["best_by_features"]
    assert study.GRID[best["all"]] == study.Rule(55, 1)
    assert best["support"] == best["all"]
    assert study.GRID[best["spread"]] == study.Rule(55, 0, 2)
    assert q["under25_retention"]["hits"] == 2
    assert q["pass_reselection"]["hits"] == 0
    assert q["development_criteria_met"] is False


def test_public_evidence() -> None:
    report = run.verify()
    assert digest(report) == (
        "397f35c0ff1e96182cafe4647095ca4abcad414f72ddb9f8871b0fd5aaef7c8f"
    )
    assert report["binding"]["reference"] == "phase75"
    assert report["binding"]["independent_testing"] is False
    assert report["grid"][0]["under25"] == 17
    i = report["best_by_features"]["all"]
    assert study.GRID[i] == study.Rule(70, max_spread=2)
    assert report["grid"][i]["water"] == report["grid"][0]["water"]
    assert report["pass_reselection"] == dict(
        hits=24, denominator=32, choices={str(i): 7}
    )
    assert report["development_criteria_met"] is False
    report["grid"][1]["hits"]["5to14"] += 1
    with pytest.raises(ValueError, match="anchor"):
        run.validate(report, source.verify())
