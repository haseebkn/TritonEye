"""Checks for the offline frozen rule 50 workload extension."""

from itertools import combinations
from typing import Any

import pytest

from agents import phase9d1_extra as plan
from agents import phase9d1_extra_run as run
from agents import phase9d1_rule50 as rule
from agents.artifacts import digest

Row = dict[str, Any]


def test_lattice_excludes_entire_previous_context() -> None:
    original = [255, 255, 572, 572]
    windows = plan.lattice([0, 0, 2048, 1024], original)
    assert len(windows) == 4
    assert not any(plan.overlap(w, original) for w in windows)
    assert not any(plan.overlap(x, y) for x, y in combinations(windows, 2))
    assert plan.lattice([0, 0, 1024, 1024], original) == []
    assert [512, 0, 512, 512] in plan.lattice([0, 0, 1024, 1024], [0, 0, 512, 512])


def test_transitive_orbit_and_location_links() -> None:
    rows: list[Row] = [
        dict(parent=i, xy=[x, 50.0])
        for i, x in [(0, -55.0), (0, -54.0), (1, -54.0), (2, -53.9), (3, -50.0)]
    ]
    plan.blocks(rows)
    assert len({r["block"] for r in rows[:4]}) == 1
    assert rows[0]["block"] != rows[-1]["block"]


def test_water_only_with_no_shore_exemption() -> None:
    points = [
        dict(surface="near", baseline=False, added=True, eligible=True, fine=2.0),
        dict(surface="land", baseline=False, added=True, eligible=True, fine=2.0),
        dict(surface="far", baseline=True, added=False, eligible=False, fine=rule.CUT),
    ]
    counts = dict(
        priority=dict(water=2, land=1, water_within_500m=1), raw=dict(water=4, land=3)
    )
    m = dict(peaks=points, counts=counts)
    c = run.count(m)
    assert c["priority"] == 2 and c["raw"] == 4
    assert c["added"] == c["near_added"] == c["land_added"] == 1
    assert c["smooth_baseline"] == 0 and c["baseline"] == 1
    counts["priority"]["land"] = 0
    with pytest.raises(ValueError, match="Surface"):
        run.count(m)


def example(block: int, area: float = 20.0) -> Row:
    r: Row = dict.fromkeys(run.KEYS, 0)
    r.update(
        block=block, parent=block, area=area, smooth_area=area / 2, core_m2=area * 1e6
    )
    return r


def test_area_blocks_and_uncertainty_are_separate() -> None:
    rows = [example(i) for i in range(5)]
    r = run.group(rows)
    assert r["both_met"] and r["full"]["bootstrap"]["interval"] is None
    assert not r["smooth"]["deletion_robust"]
    rows[0].update(added=1, eligible=1, priority=1, smooth_priority=1)
    r = run.group(rows)
    assert r["full"]["status"] == "conditional_screen_met"
    assert r["smooth"]["status"] == "observed_only"
    assert r["smooth"]["rate"] == 1 / 50
    assert r["smooth"]["leave_block_rate"] == [0, 1 / 40]
    assert r["passes_adding"] == 1 and not r["both_met"]
    rows[0]["block"] = 1
    assert run.group(rows)["full"]["status"] == "insufficient_coverage"


def test_zero_exposure_and_failed_visits_cannot_pass() -> None:
    rows = [example(i) for i in range(5)]
    for r in rows:
        r["smooth_area"] = 0.0
    failure = dict(failure="invalid_sample", core_m2=20e6)
    result = run.group([*rows, failure])
    assert result["coverage"] == 5 / 6
    assert result["full"]["status"] == "insufficient_coverage"
    assert result["smooth"]["upper"] is None
    assert result["processed"] == 5
    assert not result["both_met"]
    rows.append(example(5))
    rows[0]["added"] = 1
    assert (
        run.group([*rows, *[example(i) for i in range(6, 11)]])["smooth"]["status"]
        == "grid_missed_exposure"
    )


def test_frozen_roster_and_threshold() -> None:
    record = run.frozen()
    assert record["binding"]["cutoff_hex"] == rule.CUT.hex()
    assert record["binding"]["independent_testing"] is False
    assert (
        record["roster_sha256"]
        == "fb5df6c1c6708cee65623829951fefefa8096cf3b7350614bdee46211aeb97c6"
    )
    assert [record["groups"][g]["windows"] for g in plan.GROUPS] == [26, 64, 4]


def test_public_results() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "ef9b2b81956f5e08b104b4eb51d1a491f4af92b10a19c36be2ef9a259f2b7d65"
    )
    groups = report["groups"]
    for name, n, baseline, added, met in (
        ("winter", 26, 115, 1, False),
        ("offshore", 64, 0, 1, True),
        ("winter_centres", 4, 36, 0, False),
    ):
        group = groups[name]
        assert group["processed"] == group["planned"] == n
        assert group["full"]["baseline"] == baseline
        assert group["full"]["added"] == group["smooth"]["peaks"] == added
        assert group["both_met"] is met
    assert groups["winter"]["full"]["status"] == "above_target"
    assert groups["winter"]["smooth"]["status"] == "insufficient_area"
    assert groups["winter"]["full"]["leave_block_upper"][0] > 0.1
    assert groups["offshore"]["smooth"]["blocks"] == 7
    assert all(groups["offshore"][d]["deletion_robust"] for d in ("full", "smooth"))
    assert groups["winter_centres"]["full"]["status"] == "insufficient_coverage"
    groups["winter"]["smooth"]["peaks"] += 1
    with pytest.raises(ValueError, match="Incorrect density"):
        run.validate(report, run.frozen())
