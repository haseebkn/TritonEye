"""Regression tests for the grouped Phase 9D.1 development comparison."""

from collections import Counter
from dataclasses import replace

import pytest

from agents import phase9d1_joint as study
from agents import phase9d1_joint_run as run
from agents.artifacts import digest
from agents.phase9b_sample import STRATA
from agents.phase9d1_misses import Forecast, Peak

P = Peak(100, "hh_only", 8, 0, 3, 2, -3, -30)


def test_frozen_grid_and_same_peak_boundaries() -> None:
    assert len(study.GRID) == len(set(study.GRID)) == 49
    assert Counter(r.family for r in study.GRID) == dict(
        baseline=1, neither=3, margin=9, support=9, both=27
    )
    assert not study.GRID[0].adds(P)
    rule = study.GRID[43]
    assert rule == study.Rule(8, -3, 3)
    assert rule.adds(P) and rule.adds(replace(P, distance=500, background=-20))
    for other in (
        replace(P, hh=7.999),
        replace(P, hh=10),
        replace(P, hv=-0.001),
        replace(P, support=2),
        replace(P, margin=-3.001),
        replace(P, spread=2.001),
        replace(P, trigger="dual"),
        replace(P, trigger="supported_hv"),
    ):
        assert not rule.adds(other)


def test_counts_forecasts_once_but_reviews_every_added_peak() -> None:
    kept = replace(P, hh=10)
    rows = [
        Forecast("a", "5to14", 2, [P, P]),
        Forecast("a", "15to24", 2, [kept, P]),
        Forecast("b", "5to14", 0, [replace(P, distance=d) for d in (101, 250, 251)]),
        Forecast("d", "50plus", 1, [P]),
    ]
    result = study.evaluate(rows, study.GRID[43])
    assert result.hits == [True, True, False, True]
    assert result.added == 6 and sum(result.distant.values()) == 1
    data = result.summary(rows)
    assert data["under25"] == 2 and data["overall"] == 3 and data["gained"] == 1


def test_training_only_selection_and_ties() -> None:
    # The unmatched 'a' window must also be omitted from the tie-break.
    rows = [
        Forecast("a", "5to14", 1, [P]),
        Forecast("a", "5to14", 0, []),
        Forecast("b", "5to14", 1, [P]),
    ]
    grid = [dict(within_limits=True, water=dict(coastal=1)) for _ in range(7)]
    candidates = [study.Outcome([False] * 3, 0, Counter()) for _ in grid]
    candidates[2] = study.Outcome([True, False, True], 3, Counter(b=1))
    candidates[5] = study.Outcome([False, False, True], 4, Counter(a=3))
    candidates[6] = study.Outcome([True, False, True], 3, Counter(b=1))
    assert study.choose(grid, rows, candidates) == 2
    assert study.choose(grid, rows, candidates, omit="a") == 5
    assert study.choose(grid, rows, candidates, "neither") == 0
    grid[2]["within_limits"] = False
    assert study.choose(grid, rows, candidates) == 6
    grid[6]["water"] = dict(coastal=2)
    assert study.choose(grid, rows, candidates, omit="b") == 6
    assert study.choose(grid, rows, candidates, omit="a") == 5


def test_ceiling_unions_deduplicate_witnesses_and_respect_each_limit() -> None:
    # Two incomparable earlier peaks on ONE forecast. A distant peak
    # dominates both. The water peak dominates only the extension in 2D.
    a = replace(P, margin=-1, support=1)
    b = replace(P, margin=-5, support=5)
    far = replace(P, distance=251, margin=0, support=5)
    samples = dict(
        earlier=[Forecast("a", "5to14", 2, [a, b, far])],
        extension=[Forecast("b", "5to14", 1, [P, far])],
    )
    water: study.Water = {s: [] for s in STRATA}
    water["coastal"] = [replace(P, hh=7)]
    base = {s: 0 for s in STRATA}
    area = {s: 45.0 for s in STRATA}
    two = study.closure(samples, water, base, area, with_hh=False)
    assert two["subsets"] == 8
    assert two["gain_pairs"] == [[0, 0], [1, 0]]
    minimum = two["all_extension_minimum"]
    assert not minimum["within_limits"] and minimum["added_water"]["coastal"] == 1
    assert minimum["added_distant"] == dict(earlier=1, extension=1)
    three = study.closure(samples, water, base, area, with_hh=True)
    assert three["gain_pairs"] == [[0, 0], [0, 1], [1, 0], [1, 1]]
    assert three["all_extension_minimum"]["within_limits"]
    samples["extension"][0].peaks.append(P)
    with pytest.raises(ValueError, match="unique witnesses"):
        study.closure(samples, water, base, area, with_hh=True)


def test_screen_requires_available_uncertainty_and_repeated_gains() -> None:
    full: study.Row = dict(
        rate=0.85,
        denominator=20,
        bootstrap_lower_95=0.75,
        leave_one_pass_out=[0.75, 0.9],
    )
    stats = dict(gain_passes=3, largest_gain=2, gained=4)
    assert all(study.screens(full, 17, stats).values())
    full.update(bootstrap_lower_95=None, leave_one_pass_out=None)
    stats["largest_gain"] = 3
    result = study.screens(full, 16, stats)
    assert [k for k, v in result.items() if v] == ["point"]


def test_published_comparison() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "70cc8c7502f965879713ab135faf4db33aca54161a1e725e0adb372cabb2c717"
    )
    assert report["binding"]["reference"] == "phase75"
    assert report["binding"]["independent_testing"] is False
    assert report["headroom"] == dict(ice_context=2, coastal=0, offshore=11)
    assert sum(r["within_limits"] for r in report["grid"]) == 17
    assert report["both_targets"] == []
    assert report["transfer"]["index"] == 43
    assert report["transfer"]["under25"] == 21
    assert report["transfer"]["added"] == 4
    assert report["selection"]["extension"]["best"]["all"] == 0
    assert report["selection"]["earlier"]["held_hits"] == 27
    assert report["grid"][43]["earlier"]["gain_passes"] == 1
    assert report["ceilings"]["margin_support"]["gain_pairs"] == [[0, 0]]
    bound = report["ceilings"]["margin_support_hh"]
    assert bound["gain_pairs"] == [[i, 0] for i in range(4)]
    assert bound["all_extension_minimum"]["added_water"] == dict(
        ice_context=51, coastal=2, offshore=8
    )
