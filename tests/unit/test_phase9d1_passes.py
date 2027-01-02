"""Synthetic and public controls for the pass consistency analysis."""

from __future__ import annotations

import math
from copy import deepcopy
from typing import Any

import numpy as np
import pytest

from agents import phase9d1 as prior
from agents import phase9d1_margin as margin
from agents import phase9d1_margin_run as margin_run
from agents import phase9d1_passes as study
from agents import phase9d1_passes_run as run
from agents import phase9d1_run as source
from agents.artifacts import digest
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_counts import metric

Row = dict[str, Any]


def peak(family: str, value: float, *, starts: str = "85") -> margin.Peak:
    return margin.Peak(False, frozenset({starts, "single"}), family, value)


BASE = margin.Peak(True, frozenset({"single"}), "dual", 0)


def test_exact_tests_against_hand_counts() -> None:
    # Allocations of two hits to two pairs are 2-0, 1-1 and 0-2 with weights 1, 4, 1.
    assert study.common_rate_p([(2, 2), (0, 2)]) == pytest.approx(2 / 6)
    assert study.common_rate_p([(1, 2), (1, 2)]) == 1
    assert study.common_rate_p([(3, 3), (2, 2)]) == 1
    # Hits and misses are symmetric.
    assert study.common_rate_p([(5, 6), (1, 3)]) == study.common_rate_p(
        [(1, 6), (2, 3)]
    )
    assert study.exposure_p([2, 0], [1.0, 1.0]) == pytest.approx(0.5)
    assert study.exposure_p([1, 1], [1.0, 1.0]) == pytest.approx(1)
    assert study.exposure_p([0, 1], [3.0, 1.0]) == pytest.approx(0.25)
    assert study.exposure_p([0, 0], [1.0, 1.0]) is None


def test_exact_common_rate_matches_random_shuffles() -> None:
    pairs = [(9, 10), (1, 4), (2, 3), (1, 1)]
    sizes = [n for _, n in pairs]
    labels = np.repeat(np.arange(len(sizes)), sizes)
    flags = np.zeros(sum(sizes), dtype=int)
    flags[: sum(h for h, _ in pairs)] = 1
    rng = np.random.default_rng(1)

    def spread(hits: Any) -> float:
        return float(sum(h * h / n for h, n in zip(hits, sizes, strict=True)))

    observed = spread([h for h, _ in pairs]) - 1e-9
    share = np.mean(
        [
            spread(np.bincount(labels, rng.permutation(flags), len(sizes))) >= observed
            for _ in range(20000)
        ]
    )
    assert study.common_rate_p(pairs) == pytest.approx(share, abs=0.012)


@pytest.mark.parametrize("passes", [5, 7, 12])
def test_fast_criteria_match_registered_functions(passes: int) -> None:
    rng = np.random.default_rng(passes)
    sizes = rng.integers(1, 9, (60, passes))
    hits = rng.binomial(sizes, rng.uniform(0.78, 1, (60, 1)))
    hits[0] = sizes[0]
    ok, unavailable = study.criteria(hits, sizes, study.resample_weights(passes))
    for i in range(len(hits)):
        rows = [
            dict(orbit=str(j), result=dict(priority={"100": 1}, strict={"100": k < h}))
            for j, (h, n) in enumerate(zip(hits[i], sizes[i], strict=True))
            for k in range(n)
        ]
        result = metric(rows, "retention")
        ready = prior.next_step(result, result["hits"]) == "independent_protocol"
        assert ok[i] == (ready and result["denominator"] >= 20)
    assert unavailable[0] and not ok[0]
    assert 0 < ok.sum() < len(ok)


def test_path_verdicts_and_margins() -> None:
    hv = [margin.Match(o, "5to14", [peak("hv", 2), peak("hv", 9)]) for o in "abc"]
    hh = [margin.Match("a", "15to24", [peak("hh", -3)]) for _ in range(2)]
    lost = [margin.Match(o, "5to14", [peak("hh", -4)]) for o in "bc"]
    kept = margin.Match("d", "5to14", [BASE, peak("hv", 9)])
    other = margin.Match("e", "5to14", [peak("hh", 1, starts="71")])
    small = [*hv, *hh, *lost, kept, other]
    result = study.path(small, "hv")
    assert result["gains"] == dict(forecasts=3, passes=3, largest=1)
    assert result["verdict"] == "repeats"
    result = study.path(small, "hh")
    assert result["any_single_band"] == dict(forecasts=5, passes=4, largest=2)
    assert result["support_row_85"] == dict(forecasts=4, passes=3, largest=2)
    assert result["gains"] == dict(forecasts=2, passes=1, largest=2)
    assert result["verdict"] == "did_not_repeat"
    assert study.path([*hv, *hh], "hh")["verdict"] == "untested"
    assert (
        study.verdict(
            dict(forecasts=5, passes=3, largest=3), dict(forecasts=9, passes=5)
        )
        == "did_not_repeat"
    )


def test_subsets_include_leave_one_out() -> None:
    water: margin.Water = {s: [] for s in STRATA}
    water["coastal"] = [[BASE] * 5 + [peak("hv", 5), peak("hh", 2)]]
    small = [
        margin.Match("a", "5to14", [peak("hv", 5)]),
        margin.Match("a", "15to24", [peak("hv", 5), peak("hv", 2)]),
        margin.Match("b", "5to14", [peak("hh", 2)]),
        margin.Match("c", "5to14", [BASE]),
    ]
    report = margin.compare(small, water, dict.fromkeys(STRATA, 140.715))
    result = study.stability(small, report["grid"])
    assert [r["splits"] for r in result.values()] == [3, 3]
    last = result["2"]
    assert last["hits"] == report["pass_reselection"]["hits"] == 1
    assert last["choices"] == report["pass_reselection"]["choices"]
    assert last["denominator"] == 4
    assert last["fixed_hits"] == {"0": 1, "2": 3, "20": 4}


def test_workload_separates_lost_area() -> None:
    result = study.workload([3, 3] + [0] * 6, [17.589375] * 8)
    assert result["limit_per_km2"] == limit(6, 140.715) <= TARGET
    # Deleting an empty pass keeps all six candidates on less water.
    assert result["limits_above_after_removing_empty_pass"] == 6
    assert result["limits_above_target"] == 6
    assert result["passes_with_candidates"] == 2
    assert result["deletion_density"] == pytest.approx([3 / 123.125625, 6 / 123.125625])
    assert not study.workload([9] + [0] * 5, [12.0] * 6)["consistent"]
    even = study.dispersion([10, 10], [1.0, 1.0])
    assert even["dispersion"] == 0 and even["tail"] == 1
    assert study.dispersion([20, 0], [1.0, 1.0])["dispersion"] == pytest.approx(20)


def test_conditions_and_exact_correlation() -> None:
    x = np.arange(1.0, 8)
    rho, p = study.spearman(x, x)
    assert rho == pytest.approx(1) and p == pytest.approx(2 / 5040)
    assert study.spearman(x, np.ones(7)) == (None, None)
    cases = [
        study.Case(margin.Match("a", "5to14", [BASE]), -20, -30),
        study.Case(margin.Match("b", "5to14", [peak("hh", 0)]), -10, -31),
        study.Case(margin.Match("b", "5to14", [BASE]), -12, -31),
        study.Case(margin.Match("c", "5to14", [BASE]), -15, -29),
    ]
    result = study.conditions(cases)
    assert result["hh_db"]["range_db"] == [-20, -11]
    assert result["hh_db"]["hh_gain_ranks"] == [3]
    assert result["hv_db"]["hh_gain_ranks"] == [1]
    assert result["hh_db"]["spearman"] < 0 < result["hv_db"]["spearman"]


def test_density_design_and_settled_sizes() -> None:
    assert study.cap(140.715) == 6 and study.cap(1) == -1
    result = study.density_design(6, 8, 140.715)["variation"]
    poisson = math.fsum(math.exp(-6) * 6**k / math.factorial(k) for k in range(7))
    assert result["0.0"]["at_current_size"] == pytest.approx(poisson)
    assert result["0.0"]["windows"] <= result["0.5"]["windows"]
    # A later dip below the target power resets the answer.
    assert study.settled([5, 6, 7, 8], [0.9, 0.7, 0.8, 0.9]) == 7
    assert study.settled([5, 6], [0.9, 0.7]) is None


@pytest.mark.parametrize("hh,hv,row", [(0, 0, 0), (0, 1, 2), (1, 0, 18), (1, 1, 20)])
def test_decision_never_opens_a_test(hh: int, hv: int, row: int) -> None:
    names = ("did_not_repeat", "repeats")
    paths = dict(hh=dict(verdict=names[hh]), hv=dict(verdict=names[hv]))
    load = {s: {str(i): dict(consistent=True) for i in study.ROWS} for s in STRATA}
    for needed, enough in ((20, True), (25, False), (None, False)):
        design = dict(model={"0.90": {"0.1": dict(passes=needed)}})
        result = study.decide(paths, load, design)
        assert result["development_row"] == row
        assert result["reserve_sufficient"] is enough
        assert result["opens_independent_test"] is False
    assert study.decide(paths, load, dict(model={"0.90": {"0.1": dict(passes=20)}}))[
        "passes_to_draw"
    ] == math.ceil(20 * 16 / 7)


def test_public_evidence() -> None:
    report = run.verify()
    assert digest(report) == (
        "79de2467f054f6baa86f62f22b728a0b4889cb5ce2a6a50edd19fd6e76f3d7cf"
    )
    assert report["binding"]["reference"] == "phase75"
    decision = report["decision"]
    assert decision["carried"] == ["hv"] and decision["held"] == ["hh"]
    assert decision["development_row"] == 2
    assert decision["opens_independent_test"] is False
    # Outside the largest pass the HH-only path adds nothing.
    small = report["retention"]["under25"]
    assert small["2"]["others"] == small["20"]["others"]
    assert small["0"]["others"] == small["18"]["others"]
    # Row 2 as observed never reaches the target power at any tabulated size.
    assert report["design"]["retention"]["observed_passes"]["2"]["passes"] is None

    previous, nl = margin_run.verify(), source.sources_checked()[0]
    for keys in (
        ("paths", "hh", "gains", "forecasts"),
        ("stability", "6", "hits"),
        ("workload", "coastal", "20", "count"),
        ("decision", "development_row"),
    ):
        changed = deepcopy(report)
        node = changed
        for key in keys[:-1]:
            node = node[key]
        node[keys[-1]] += 1
        with pytest.raises(ValueError):
            run.validate(changed, previous, nl)
