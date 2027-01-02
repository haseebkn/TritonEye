"""Tests for the read-only spatial diagnostic on winter ranks."""

from typing import Any

import numpy as np
import pytest

from agents import phase9d1_clusters as study
from agents import phase9d1_clusters_run as run
from agents.artifacts import digest

Row = dict[str, Any]


def test_exact_distance_chain_and_isolate() -> None:
    labels, edges = study.graph([(0, 0), (36, 48), (96, 48), (156, 49)])
    assert labels == [0, 0, 0, 3]
    assert [e["indices"] for e in edges] == [[0, 1], [1, 2]]
    assert all(e["tree"] for e in edges)
    assert study.graph([]) == ([], [])
    with pytest.raises(ValueError, match="Duplicate"):
        study.graph([(0, 0), (0, 0)])


def test_cycles_kept_and_tree_ties_in_priority_order() -> None:
    labels, edges = study.graph([(1, 1), (1, 21), (21, 21), (21, 1)])
    assert labels == [0] * 4 and len(edges) == 6
    assert [e["indices"] for e in edges if e["tree"]] == [[0, 1], [0, 3], [1, 2]]


def test_curved_diagonal_route_wins() -> None:
    a = np.array(
        [
            [-5.0, -20.0, -20.0, -20.0, -6.0],
            [-20.0, -8.0, -20.0, -9.0, -20.0],
            [-20.0, -20.0, -7.0, -20.0, -20.0],
        ]
    )
    assert study.joining_level(a, (0, 0), (4, 0)) == -9
    assert study.joining_level(a, (4, 0), (0, 0)) == -9
    with pytest.raises(ValueError, match="outside"):
        study.joining_level(a, (-1, 0), (0, 0))
    a[0, 2] = np.nan
    with pytest.raises(ValueError, match="Invalid"):
        study.joining_level(a, (0, 0), (4, 0))


def test_flood_matches_independent_threshold_reachability() -> None:
    rng = np.random.default_rng(20261231)
    for _ in range(25):
        a = rng.integers(-8, 3, (7, 9))
        level = study.joining_level(a, (0, 0), (8, 6))
        for cutoff, expected in [(level, True), (level + 1, False)]:
            mask = a >= cutoff
            active = np.zeros_like(mask)
            active[0, 0] = mask[0, 0]
            for _ in range(mask.size):
                expanded = (
                    np.lib.stride_tricks.sliding_window_view(
                        np.pad(active, 1), (3, 3)
                    ).any(axis=(-2, -1))
                    & mask
                )
                if np.array_equal(active, expanded):
                    break
                active = expanded
            assert bool(active[6, 8]) is expected


def test_require_strict_comparison_and_check_both_endpoints() -> None:
    a = np.full((64, 64), -10.0)
    p: Row = dict(xy=[20, 30], tail_hh=-11.0, background_hh=-16.0)
    q: Row = dict(xy=[40, 30], tail_hh=-10.0, background_hh=-13.0)
    a[30, 20] = a[30, 40] = -5.0
    assert study.levels(a, p, q, "hh") == dict(
        drop=5.0, above_background=True, above_tail=False, eligible=True
    )
    a[30, 40] = -10.0
    result = study.levels(a, p, q, "hh")
    assert result["drop"] == 0 and not result["eligible"]
    q["xy"] = [54, 30]
    with pytest.raises(ValueError, match="Incomplete"):
        study.levels(a, p, q, "hh")


def test_sidecar_preserves_full_order_including_deferred_and_land() -> None:
    original = [
        dict(xy=[i, 50], reason=r)
        for i, r in enumerate(["dual", "hh_only", "strong_hv", "defer"])
    ]
    rank = dict(reference=dict(rows=original))
    saved = dict(
        peaks=[
            dict(reason="dual", surface="land"),
            dict(reason="hh_only", surface="near", baseline=False, added=True),
            dict(reason="strong_hv", surface="far", baseline=True, added=False),
        ]
    )
    water = dict(
        peaks=[
            dict(**original[1], near=True, baseline=False, added=True),
            dict(**original[2], near=False, baseline=True, added=False),
        ]
    )
    before = digest(rank)
    entries, active = study.annotate(rank, water, saved)
    assert digest(rank) == before
    assert [p["rank"] for p in entries] == list(range(4))
    assert [p["water_priority"] for p in entries] == [False, True, True, False]
    assert entries[1]["added"] and active[0]["rank"] == 2 and len(active) == 1
    water["peaks"].reverse()
    with pytest.raises(ValueError, match="order"):
        study.annotate(rank, water, saved)


def test_companion_neighbours_are_distinct_from_other_detections() -> None:
    rows = [
        dict(
            peaks=[dict(size=1, component=0, water_neighbour=True, any_neighbour=True)],
            edges=[],
            block=1,
        )
    ]
    result = run.geometry(rows)
    assert result["isolated_with_priority"] == result["isolated"] == 1
    assert result["linked"] == 0
    assert run.paths([])["hh"]["median_drop"] is None


def test_grouped_evidence_and_detection_conservation() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "a63a86da665353be4340fb35ebfb485a40a12fe9e697ed22ce6efc4bcd1dd7c4"
    )
    assert (
        report["annotations_sha256"]
        == "77ce0034f4692ed736e748e9eb2f71ab5dc0455265c338629a20f4ff6fc99227"
    )
    g = report["geometry"]
    assert g["rest"]["sizes"] == {"2": 5}
    assert g["all"]["isolated_with_priority"] == 33
    assert g["all"]["groups"] == 13 and g["all"]["links"] == 114
    assert (
        report["paths"]["all"]["links"] == 69
        and report["paths"]["all"]["both"]["above_tail"] == 0
    )
    report["preserved"]["raw"] -= 1
    with pytest.raises(ValueError, match="Incomplete ranking"):
        run.validate(report)
