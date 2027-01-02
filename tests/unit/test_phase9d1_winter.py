"""Regression checks for the frozen winter workload diagnosis."""

from typing import Any

import numpy as np
import pytest

from agents import phase9d1_structure as study
from agents import phase9d1_winter as winter
from agents import phase9d1_winter_run as run
from agents.artifacts import digest

Row = dict[str, Any]


def test_guard_and_block_correlation() -> None:
    power = np.random.default_rng(49).lognormal(size=(61, 61))
    patch = np.stack([power, power * 0.01])
    result = winter.context(patch)
    assert result["background_hh"] - result["background_hv"] == pytest.approx(20)
    assert result["correlation"] == pytest.approx(1)
    assert (result["fine_hh"], result["coarse_hh"]) == pytest.approx(
        study.structure(power)[2:]
    )
    patch[:, 25:36, 25:36] *= 1000
    assert winter.context(patch) == result
    with pytest.raises(ValueError, match="Invalid"):
        winter.context(patch[:, :-1])
    with pytest.raises(ValueError, match="Undefined"):
        winter.context(np.ones_like(patch))


def point(
    x: int, level: int, *, base: bool = True, near: bool = False, added: bool = False
) -> Row:
    return dict(
        xy=[x, 42],
        baseline=base,
        near=near,
        added=added,
        **dict.fromkeys((*winter.CONTEXT, *winter.CORE), level),
    )


def window(block: int, points: list[Row], level: int = 0) -> Row:
    return dict(
        block=block,
        area=2.0,
        peaks=points,
        grid=dict(median=dict.fromkeys(winter.CONTEXT, level)),
    )


def test_only_other_existing_peaks_in_same_window_count_as_neighbours() -> None:
    pair = window(
        1,
        [
            point(30, 1),
            point(90, 1),
            point(151, 1),
            point(153, 1, base=False, added=True),
        ],
    )
    assert run.share([pair, window(1, [point(152, 1)])])["with_neighbour"] == 2
    with pytest.raises(ValueError, match="Duplicate"):
        run.share([window(1, [point(51, 1), point(51, 1)])])


def test_control_membership_and_sensitivity() -> None:
    rows = [
        window(
            1,
            [
                point(40, 3, near=True),
                point(70, 5),
                point(80, 2, base=False),
                point(100, 500, base=False, added=True),
            ],
            1,
        ),
        window(2, [point(50, 11)], 2),
        window(3, [], 12),
    ]
    water = run.contrasts(rows, True)
    key = winter.CONTEXT[0]
    assert water["medians"][key] == 4
    assert water["equal_pass"][key] == 6
    assert water["far"]["medians"][key] == 6.5
    assert water["without_busiest"]["medians"][key] == 9
    priority = run.contrasts(rows, False)
    assert priority["peaks"] == 2 and priority["missing"] == 1
    assert priority["medians"][key] == 2
    assert priority["without_busiest"] == {"peaks": 0, "medians": {}}


def test_density_uses_area_and_empty_windows() -> None:
    rows = [
        window(1, [point(45, 1)], 1),
        window(2, [point(47, 2)], 2),
        window(3, [], 0),
    ]
    rows[0]["area"] = 10.0
    d = run.density_context(rows, winter.CONTEXT[0])
    assert d["empty"] == 0 and d["occupied"] == 1.5
    assert d["rho"] == pytest.approx(1) and d["omissions"] == 3
    rows[1]["area"] = 10.0
    assert run.density_context(rows, winter.CONTEXT[0])["omissions"] == 2


def test_grouped_results_and_counts() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "f36c4fc60b057e891217af2bc280f94f59a9672577f0e9969d06310636baea4d"
    )
    assert (
        report["measurements_sha256"]
        == "2b3bb2e7b10dd763df7df200782ab90081bae1081ac85f25f836573fbc22e7f4"
    )
    w = report["workload"]
    assert w["by_reason"] == {"dual": 82, "hh_only": 26, "supported_hv": 7}
    assert w["with_peaks"] == 14 and w["leading_three"]["existing"] == 86
    assert w["busiest_pass"]["with_neighbour"] == 72
    assert w["other_passes"]["with_neighbour"] == 10
    assert report["vs_priority"]["missing"] == 0
    report["vs_grid"]["far"]["peaks"] += 1
    with pytest.raises(ValueError, match="paired counts"):
        run.validate(report)
