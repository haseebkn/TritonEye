"""Synthetic tests of the exploratory queue. No Drive or live review needed."""

from copy import deepcopy
from typing import Any

import pytest

from agents import phase8c as c

Row = dict[str, Any]


def row(
    x: int,
    reason: str = "defer",
    score: float = 4,
    signals: tuple[float, float, float] = (3, 3, 3),
) -> Row:
    return dict(
        xy=[x, 100],
        reason=reason,
        score=score,
        priority=reason != "defer",
        scales=[dict(size=k, joint=v) for k, v in zip((1, 3, 5), signals, strict=True)],
    )


def chosen(rows: list[Row]) -> set[int]:
    before = deepcopy(rows)
    updated = c.guarded(rows)
    assert rows == before
    assert len([r for r in updated if r["priority"]]) == sum(
        r["reason"] != "defer" for r in rows
    )
    return {r["xy"][0] for r in updated if r["priority"]}


@pytest.mark.parametrize("anchor", ["dual", "hh_only", "strong_hv"])
@pytest.mark.parametrize("distance", [5, 10, 15, 20, 21])
def test_guard_boundary_and_fixed_budget(anchor: str, distance: int) -> None:
    rows = [row(100, anchor), row(300, "supported_hv", 1), row(100 + distance)]
    assert chosen(rows) == {100, 300 if distance <= 20 else 100 + distance}


def test_isolated_multiscale_promotion_and_order() -> None:
    rows = [
        row(200, "supported_hv", 1),
        row(300, "supported_hv", 2),
        row(80),
        row(90),
        row(150, signals=(2, 2, -1)),
    ]
    assert chosen(rows) == chosen(rows[::-1]) == {80, 150}


def test_no_new_slots_and_no_single_scale_spike() -> None:
    assert chosen([]) == set()
    assert chosen([row(100)]) == set()
    assert chosen(
        [row(100, "supported_hv", 4), row(200), row(300, score=8, signals=(9, 1, 1))]
    ) == {100}


def test_invalid_inputs() -> None:
    for bad in (
        row(100, score=float("nan")),
        row(29),
        row(200, signals=(1, 2, float("inf"))),
    ):
        with pytest.raises(ValueError):
            c.guarded([bad])
    with pytest.raises(ValueError):
        c.guarded([row(100), row(100)])


def test_real_close_pair_can_be_deferred() -> None:
    # Known cost of the guard. Both peaks remain in the generator output.
    rows = [row(100, "dual"), row(200, "supported_hv", 1), row(115, score=10)]
    cts, _ = c.scoring.compare_window(
        c.guarded(rows),
        dict(
            coverage="full",
            verified_empty=None,
            objects=[
                dict(
                    in_support=True,
                    classification="Probable vessel",
                    object_id=str(x),
                    center_xy=[x, 100],
                )
                for x in [100, 115]
            ],
        ),
    )
    assert cts["baseline/Probable vessel"] == 2
    assert cts["priority/Probable vessel"] == 1
    assert cts["previous/Probable vessel"] == 1
