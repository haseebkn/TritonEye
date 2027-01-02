"""Synthetic controls and immutable evidence for the HH-only investigation."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import replace
from typing import Any

import pytest

from agents import phase9d1 as prior
from agents import phase9d1_hh as hh
from agents import phase9d1_hh_run as run
from agents import phase9d1_misses as missed
from agents.artifacts import digest

Row = dict[str, Any]
PEAK = missed.Peak(100, "hh_only", 7, 2, 3, 1, -3, -29)
CASE = hh.Observation(0, "pass-a", PEAK, 1, "A")
OTHER = replace(CASE, window=1, peak=replace(PEAK, distance=251), letter="")


def test_membership_respects_competing_peaks_and_annulus(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    kept = replace(PEAK, hh=10)
    peaks = [PEAK, replace(PEAK, distance=250), OTHER.peak, replace(PEAK, hv=-1)]
    rows = [
        missed.Forecast("pass-a", "5to14", 2, peaks),
        missed.Forecast("pass-b", "5to14", 2, [PEAK, kept]),
    ]
    monkeypatch.setattr(missed, "forecast", lambda e, s: rows[e["i"]])
    monkeypatch.setattr(prior, "priority", lambda r: [({}, {"contrast_5_db": 1})] * r)
    pairs: list[tuple[Row, Row]] = [
        (dict(size_bin="5to14", i=i), dict(ranking=len(r.peaks)))
        for i, r in enumerate(rows)
    ]
    found = hh.collect(pairs)
    assert found.cases == [CASE]
    assert found.distant == [replace(OTHER, window=0)]
    assert found.accounting()["retained"] == {"0": 1, "2": 1, "20": 1}


def test_pairwise_direction_ties_and_joint_pass_deletion() -> None:
    b = replace(OTHER, orbit="pass-b", peak=replace(OTHER.peak, spread=1.5))
    c = replace(CASE, orbit="pass-b", peak=replace(PEAK, spread=1.25))
    assert hh.ranks([CASE], [OTHER, b], "spread", same_pass=False)["share"] == 0.75
    result = hh.ranks([CASE, c], [OTHER, b], "spread", same_pass=True)
    assert result == dict(
        pairs=2, share=0.75, leave_one_pass_out=[0.5, 1.0], undefined_deletions=0
    )
    unavailable = hh.ranks([CASE], [b], "spread", same_pass=True)
    assert unavailable["pairs"] == 0 and unavailable["share"] is None
    assert unavailable["undefined_deletions"] == 2
    assert hh.distribution([], "hv") is None


def test_overlap_uses_union_and_same_case_for_all_five() -> None:
    # One candidate beats both. Another mixes their strengths but dominates neither.
    other_case = replace(CASE, window=2, orbit="pass-b", peak=replace(PEAK, hh=5, hv=4))
    strong = replace(OTHER, peak=replace(OTHER.peak, hv=5))
    mixed = replace(OTHER, window=0, peak=replace(OTHER.peak, hh=6, hv=3))
    rows = [CASE, other_case]
    assert hh.overlap(rows, [strong, mixed], "all") == dict(
        eligible=2, hh_at_least=2, all_five_at_least=1
    )
    assert hh.overlap(rows, [strong, mixed], "pass") == dict(
        eligible=2, hh_at_least=1, all_five_at_least=1
    )
    assert hh.overlap(rows, [strong, mixed], "window") == dict(
        eligible=1, hh_at_least=0, all_five_at_least=0
    )
    assert hh.overlap([CASE], [OTHER], "all")["all_five_at_least"] == 1
    assert (
        hh.overlap(
            [CASE], [replace(OTHER, peak=replace(OTHER.peak, spread=1.2))], "all"
        )["all_five_at_least"]
        == 0
    )


def test_original_extra_path_and_anonymous_sheet() -> None:
    better = replace(OTHER, peak=replace(OTHER.peak, hh=8))
    weak = replace(OTHER, peak=replace(OTHER.peak, support=2))
    group = hh.group([OTHER, better, weak])
    assert group["four_non_hh"] == 2 and group["full_row20"] == 1
    assert CASE.value("concentration") == 1
    text = hh.worksheet(hh.Sample([], [CASE], [OTHER, better, weak]))
    assert CASE.orbit not in text and "Distant 3" in text
    assert "| A | 3/3 | 2/3 |" in text


def test_public_report() -> None:
    data = run.verify()
    assert (
        digest(data)
        == "4845e13fe67cbb29696db228c5bc612782d26e258595e16dbf78b07a1e0de27f"
    )
    current = data["extension"]
    assert current["cases"]["peaks"] == 3 and current["distant"]["peaks"] == 38
    assert current["overlap"]["all"] == dict(
        eligible=38, hh_at_least=37, all_five_at_least=7
    )
    assert data["earlier"]["cases"]["peaks"] == 5
    expected = {"extension": {"cases": 3, "distant": 38}}
    for path in [
        ("cases", "peaks"),
        ("distant", "full_row20"),
        ("features", "hv", "pooled", "pairs"),
        ("overlap", "all", "all_five_at_least"),
    ]:
        altered = deepcopy(data)
        node = altered["extension"]
        for k in path[:-1]:
            node = node[k]
        node[path[-1]] = 999
        with pytest.raises(ValueError):
            run.validate(altered, expected)
