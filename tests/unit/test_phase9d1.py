"""Synthetic development controls and aggregate evidence checks."""

from __future__ import annotations

from typing import Any

import pytest

from agents import phase9a
from agents import phase9d1 as dev
from agents import phase9d1_run as run
from agents.phase9b_sample import STRATA

Row = dict[str, Any]


def ranked() -> Row:
    features = [
        ("dual", 9, -1),
        ("dual", 8, 10),
        ("strong_hv", 3, 5),
        ("supported_hv", 2, 6),
        ("hh_only", 8, 2),
        ("hh_only", 10, 1),
        ("defer", 20, 20),
    ]
    peaks = []
    refs = []
    for x, (reason, hh, hv) in enumerate(features, 250):
        common = dict(reason=reason, xy=[x, 256])
        peaks.append(dict(common, hh_contrast_3_db=hh, strict=x == 250))
        refs.append(dict(common, contrast_3_db=hv))
    return dict(
        rule=phase9a.RULE,
        hh_cutoff_db=phase9a.HH_CUTOFF_DB,
        rows=peaks,
        reference=dict(rows=refs),
        priority_xy=[r["xy"] for r in peaks[:-1]],
        strict_xy=[[250, 256]],
    )


def test_contrasts_are_inclusive_and_nested() -> None:
    data = ranked()
    assert len(set(dev.GRID)) == 100
    assert dev.select(data, dev.GRID[0]) == data["strict_xy"]
    assert dev.select(data, dev.Rule((8, 2), (3, 5))) == [
        [250, 256],
        [252, 256],
        [254, 256],
    ]
    for rule in dev.GRID:
        result = dev.select(data, rule)
        assert result == [p for p in data["priority_xy"] if p in result]
        assert result[0] == [250, 256] and [251, 256] not in result


def test_match_boundary_and_multiple_peaks() -> None:
    data = ranked()
    entry: Row = dict(
        orbit="a", size_bin="5to14", window=[10, 20], forecast=dict(target=[275, 276])
    )
    # Only the last priority peak is exactly 100 m away. Deferred is closer.
    case = dev.match(entry, data)
    assert case is not None and 0 not in case.retained
    assert len(dev.GRID) in case.retained
    entry["forecast"]["target"][0] += 0.01
    assert dev.match(entry, data) is None
    entry["forecast"]["target"][0] = 265
    case = dev.match(entry, data)
    assert case is not None and len(case.retained) == 103


@pytest.mark.parametrize("change", ["strict", "contrast", "order", "trigger"])
def test_reject_drift(change: str) -> None:
    data = ranked()
    if change == "strict":
        data["rows"][0]["hh_contrast_3_db"] = phase9a.HH_CUTOFF_DB
    elif change == "contrast":
        data["reference"]["rows"][1]["contrast_3_db"] = float("nan")
    elif change == "order":
        data["priority_xy"].reverse()
    else:
        data["reference"]["rows"][2]["reason"] = "hh_only"
    with pytest.raises(ValueError):
        dev.select(data, dev.Rule())


def test_choose_rejects_one_excess_stratum_and_excludes_controls() -> None:
    # Row 2 misses the coastal screen by one peak, despite retaining both.
    water = [dict.fromkeys(STRATA, 0) for _ in range(103)]
    water[2]["coastal"] = 7
    water[1]["coastal"] = 6
    matches = [
        dev.Match("a", "5to14", {1, 2, 100}),
        dev.Match("b", "15to24", {2, 100}),
    ]
    result = dev.compare(matches, water, dict.fromkeys(STRATA, 140.715))
    assert result["chosen_index"] == 1
    assert result["grid"][2]["within_limits"] is False
    assert result["next_step"] == "continue_development"


def test_reselect_excludes_entire_pass_and_large_vessels() -> None:
    # The other pass favors the opposite option in each fold.
    matches = [
        dev.Match("a", "5to14", {1}),
        dev.Match("a", "15to24", {1}),
        dev.Match("b", "5to14", {2}),
        dev.Match("c", "50plus", {2}),
        dev.Match("c", "25to49", {2}),
    ]
    water = [dict.fromkeys(STRATA, 0) for _ in range(103)]
    result = dev.compare(matches, water, dict.fromkeys(STRATA, 100.0))
    assert result["chosen_index"] == 1
    assert result["pass_reselection"] == dict(
        hits=0, denominator=3, choices={"1": 1, "2": 1}
    )


def test_missing_lower_bound_blocks_progress() -> None:
    retention: Row = dict(
        hits=17, denominator=20, bootstrap_lower_95=0.75, leave_one_pass_out=[0.75, 1.0]
    )
    assert dev.next_step(retention, 17) == "independent_protocol"
    assert dev.next_step(retention, 16) == "continue_development"
    retention["bootstrap_lower_95"] = None
    assert dev.next_step(retention, 20) == "continue_development"


def test_public_replay_and_drift() -> None:
    report = run.verify()
    assert report["grid"][0]["under25"] == 17
    assert report["chosen_index"] == 0
    assert report["next_step"] == "continue_development"
    report["next_step"] = "independent_protocol"
    with pytest.raises(ValueError, match="Invalid selection"):
        run.validate(report, *run.sources_checked())
