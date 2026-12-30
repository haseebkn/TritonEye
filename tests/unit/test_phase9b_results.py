"""Phase 9B synthetic controls and public checks, without any measurement access."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import numpy as np
import pytest
from shapely import STRtree
from shapely.geometry import Point, box

from agents import phase8gb_screen as screen
from agents import phase9a
from agents import phase9b_acquire as reader
from agents import phase9b_counts as stats
from agents import phase9b_test as study
from agents import phase9b_windows as windows
from agents.artifacts import digest
from agents.navigation_measurements import Measurement


def _row(block: int, k: int | None = 0, area: float = 20) -> dict[str, Any]:
    totals = dict(water=k, land=0, water_within_500m=0)
    return dict(
        block=block,
        core_m2=area * 1e6,
        full_m2=area * 1.2e6,
        failure="invalid_sample" if k is None else None,
        counts={key: totals for key in stats.LISTS} if k is not None else None,
    )


@pytest.mark.parametrize(
    ("k", "outcome"),
    [
        (0, "conditional_screen_met"),
        (3, "conditional_screen_met"),
        (4, "observed_ceiling_only"),
        (10, "observed_ceiling_only"),
        (11, "unresolved_without_labels"),
    ],
)
def test_registered_limits(k: int, outcome: str) -> None:
    rows = [_row(0, k)] + [_row(i) for i in range(1, 5)]
    result = stats.summarize(rows)
    assert result["outcome"] == outcome
    assert result["strict_observed_ceiling"] == k / 100
    assert stats.limit(0, 100) == pytest.approx(math.log(60) / 100)
    assert stats.limit(3, 100) == pytest.approx(0.0934, abs=0.00005)
    assert stats.limit(4, 100) == pytest.approx(0.1085, abs=0.00005)
    if k == 0:
        assert result["bootstrap"]["interval"] is None
        assert result["sensitivity_flag"] is False
    if k == 10:
        assert result["leave_one_block_out_range"] == [0, 0.125]
        assert result["sensitivity_flag"] is True


def test_unequal_area_failures_and_coverage_boundary() -> None:
    rows = [_row(0, 1, 10)] + [_row(i) for i in range(1, 5)] + [_row(5, None, 10)]
    result = stats.summarize(rows)
    assert result["strict_observed_ceiling"] == 1 / 90
    assert result["processing_coverage"] == 0.9
    assert result["processed_blocks"] == 5
    assert result["strict_poisson_upper"] is not None
    assert result["blocks"][5]["counts"] is None
    rows[-1] = _row(5, None, 10.001)
    result = stats.summarize(rows)
    assert result["outcome"] == "insufficient_coverage"
    assert result["strict_observed_ceiling"] == 1 / 90
    assert result["strict_poisson_upper"] is None
    result = stats.summarize([_row(0, None)])
    assert result["counts"] is result["strict_observed_ceiling"] is None
    assert result["processing_coverage"] == 0


def test_shared_blocks_never_split() -> None:
    rows = [_row(i) for i in range(4)] + [_row(3, 2)]
    result = stats.summarize(rows)
    assert result["outcome"] == "insufficient_coverage"
    assert result["processed_blocks"] == result["bootstrap"]["blocks"] == 4
    assert result["blocks"][3]["per_water_km2"]["strict"] == 2 / 40


def test_paired_peak_mapping_and_exact_ties(monkeypatch: pytest.MonkeyPatch) -> None:
    image = np.full((2, 512, 512), -24, dtype=np.float32)
    for x in (30, 160, 300, 481):
        image[:, 30, x] += 22
    ranking = windows.rank(image)
    assert len(ranking["strict_xy"]) == 4
    locations = {30: 5, 160: 10, 300: 510, 481: 511}
    monkeypatch.setattr(windows, "locate", lambda xml, y, x: (locations[x], 5))
    monkeypatch.setattr(screen, "_point", Point)
    land = STRtree([box(0, 0, 10, 10)])
    counts = windows.count(ranking, b"", [0, 0, 512, 512], land, land)["counts"]
    for name in stats.LISTS:
        assert counts[name] == dict(land=1, water=3, water_within_500m=2)
    ranking["priority_xy"].pop()
    with pytest.raises(ValueError, match="subset"):
        windows.count(ranking, b"", [0, 0, 512, 512], land, land)


def test_attempt_precedes_read_and_cannot_be_retried(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(reader, "ROOT", tmp_path)
    request = ("prefix", Measurement("fake", 12, "abc"), 5, 3)
    monkeypatch.setattr(reader, "_requests", lambda _: {"token": request})
    entry = dict(
        token="test",
        product={"Id": "synthetic"},
        orbit="a",
        acquisition_group="b",
        centre_lon_lat=[0, 0],
        plan={"HH": {"bound_m": 1}},
    )

    def fail(*args: Any) -> bytes:
        assert json.loads(reader._marker(entry).read_bytes())["exposed"] is True
        raise OSError("synthetic interrupted transfer")

    monkeypatch.setattr(reader, "_range", fail)
    visit = reader._visit(entry)
    assert visit["failure"] == "transport" and not visit["tiles"]
    with pytest.raises(ValueError, match="Already exposed"):
        reader._visit(entry)
    empty = STRtree([])
    row = study._visit(entry, visit, empty, empty, None)
    assert row["counts"] is None and "ranking" not in row
    with pytest.raises(ValueError, match="original approval"):
        reader.acquire("wrong")


def test_saved_ranking_replay_never_reranks(monkeypatch: pytest.MonkeyPatch) -> None:
    image = np.full((2, 512, 512), -20, dtype=np.float32)
    prior = {"ranking": windows.rank(image)}
    monkeypatch.setattr(windows, "decode", lambda *_: (image, b"", {}))
    monkeypatch.setattr(phase9a, "rank", lambda *a, **kw: pytest.fail("second ranking"))
    entry = dict(token="a", window=[0, 0, 512, 512])
    empty = STRtree([])
    row = study._visit(entry, dict(failure=None), empty, empty, prior)
    assert row["counts"]["strict"]["water"] == 0


def test_public_results_are_bound_and_aggregate() -> None:
    report = study.verify()
    raw = study.PUBLIC.read_text(encoding="utf8")
    assert digest(report) == json.loads(raw)["report_sha256"]
    assert digest(report) == (
        "c274058a70806758b7ac68bb0771540995d30c62441c84e04d70b33ffff336f2"
    )
    assert report["grid_sha256"] == (
        "0b99125639c770faf54d6df89734cf31b2bb09a0baa0c711fadeb0edb0df14e4"
    )
    assert report["decoded_pairs"] == report["processed_windows"] == 24
    assert report["acquired_tiles"] == 118
    assert report["acquired_compressed_bytes"] == 114_735_351
    for key, strict, priority in (
        ("ice_context", 2, 327),
        ("coastal", 6, 69),
        ("offshore", 0, 145),
    ):
        group = report["strata"][key]
        assert group["processing_coverage"] == 1
        assert group["counts"]["strict"]["water"] == strict
        assert group["counts"]["priority"]["water"] == priority
        assert group["strict_poisson_upper"] == pytest.approx(
            stats.limit(strict, group["evaluated_water_km2"])
        )
        assert group["outcome"] == "conditional_screen_met"
    assert report["approved_plan_sha256"] == reader.APPROVED
    for key in ("centre_lon_lat", "product_id", "priority_xy", "strict_xy", ".SAFE"):
        assert key not in raw
    assert report["existing_test_access"] is False
    assert report["precision"] is report["recall"] is None
    assert report["false_alarms_per_water_km2"] is None
