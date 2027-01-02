"""Order, framing and public evidence checks for the winter review."""

from typing import Any

import pytest

from agents import phase9d1_review as review
from agents.artifacts import digest

Row = dict[str, Any]


def test_native_frames_and_edges() -> None:
    assert review.frame([[30, 30]]) == [0, 0, 61]
    assert review.frame([[481, 481]]) == [451, 451, 61]
    assert review.frame([[481, 30], [30, 30]]) == [0, 0, 512]
    assert review.frame([[30, 360], [30, 480]]) == [0, 330, 181]
    with pytest.raises(ValueError, match="support"):
        review.frame([[29, 260]])


def entries() -> list[Row]:
    base = dict(baseline=True, water_priority=True, added=False)
    return [
        dict(rank=0, xy=[32, 32], component=0, size=3, **base),
        dict(rank=1, xy=[42, 38], baseline=False, water_priority=True, added=True),
        dict(rank=2, xy=[270, 290], component=1, size=1, **base),
        dict(rank=3, xy=[92, 32], component=0, size=3, **base),
        dict(rank=4, xy=[230, 430], baseline=False, water_priority=False, added=False),
        dict(rank=5, xy=[152, 32], component=0, size=3, **base),
    ]


def test_interleaving_and_no_context_collision_across_windows() -> None:
    original = entries()
    before = digest(original)
    contexts: list[Row] = []
    a = review.make_window(original, 0, contexts)
    b = review.make_window(original, 1, contexts)
    assert digest(original) == before
    assert [r["context"] for r in a] == [1, 0, 2, 1, 0, 1]
    assert [r["context"] for r in b] == [3, 0, 4, 3, 0, 3]
    assert [r["rank"] for r in a] == list(range(6))
    assert contexts[0]["ranks"] == [0, 3, 5] and contexts[0]["box"] == [2, 0, 181]
    stats = review.workload([dict(entries=a), dict(entries=b)])
    assert stats["responses"] == 8 and stats["distinct"] == 4
    assert stats["interleaved"] == 2 and stats["grouped_visits"] == 6
    assert stats["grouped_switches"] == 5 and stats["revisits"] == 2
    assert stats["hypothetical_positions_changed"] == 6
    assert stats["hypothetical_inversions"] == 4


def test_corrupt_group_or_ranking_fails() -> None:
    points = entries()
    points[0]["component"] = 1
    with pytest.raises(ValueError, match="component"):
        review.make_window(points, 0, [])
    points = entries()
    points[1]["rank"] = 5
    with pytest.raises(ValueError, match="Rank"):
        review.make_window(points, 0, [])


def test_missing_and_reordered_entries_cannot_pass() -> None:
    contexts: list[Row] = []
    original = entries()
    rendered = review.make_window(original, 0, contexts)
    archive = dict(windows=[dict(entries=original, block=1)])
    page = dict(windows=[dict(entries=rendered)], contexts=contexts)
    result = review.audit(page, archive)
    assert result["frames"]["diameter_over_radius"] == 1
    rendered[0], rendered[1] = rendered[1], rendered[0]
    with pytest.raises(ValueError, match="ordered"):
        review.audit(page, archive)
    rendered.pop()
    with pytest.raises(ValueError, match="ordered"):
        review.audit(page, archive)


def test_full_only_window_and_repeated_visits() -> None:
    empty = dict(entries=[dict(baseline=False)])
    assert review.workload([empty])["grouped_switches"] == 0
    run = dict(entries=[dict(baseline=True, context=c) for c in (1, 1, 2, 1, 2, 1)])
    stats = review.workload([empty, run])
    assert stats["responses"] == 6 and stats["most_visits"] == 3
    assert stats["revisits"] == 3 and stats["adjacent_stays"] == 1


def test_public_counts_and_separation_from_reader_data() -> None:
    r = review.verify()
    assert (
        digest(r) == "a05c282b842e74d850964af4b36582d1d871c8a2051ffbd260c3d1147bc17a0f"
    )
    s = r["workload"]["all"]
    assert s["responses"] == 115 and s["grouped_visits"] == 87
    assert r["workload"]["busiest"]["adjacent_stays"] == 26
    assert r["workload"]["rest"]["adjacent_stays"] == 2
    assert r["workload"]["frames"]["markers_with_overlap"] == 17
    assert r["human_runs"] == 0 and r["active_seconds"] is None
    s["grouped_visits"] = 46
    with pytest.raises(ValueError, match="visit"):
        review.validate(r)
    s["grouped_visits"] = 87
    r["active_seconds"] = 0
    with pytest.raises(ValueError, match="human"):
        review.validate(r)
