"""Rule 50 freeze, companion membership, and Phase 7 workload accounting."""

import math
from dataclasses import replace

import numpy as np
import pytest

from agents import phase9d1_rule50 as rule
from agents import phase9d1_rule50_run as run
from agents import phase9d1_structure_check as check
from agents.artifacts import digest
from agents.phase9b_counts import ALPHA, TARGET
from agents.phase9d1_misses import Peak

P = Peak(0, "hh_only", 7, 0, 1, 2, -6, -30)


def test_published_freeze_and_exclusive_binary_cut() -> None:
    receipt = rule.verify()
    assert digest(receipt) == run.FREEZE
    assert (
        receipt["cutoff_db"]
        == float.fromhex(receipt["cutoff_hex"])
        == 2.1912355422973633
    )
    assert rule.keep(P, math.nextafter(rule.CUT, 0))
    assert not rule.keep(P, rule.CUT)
    assert not rule.keep(P, math.nextafter(rule.CUT, math.inf))
    for value in (-1, math.inf, math.nan):
        with pytest.raises(ValueError, match="Invalid HH texture"):
            rule.smooth(value)


def test_gate_cannot_drop_existing_or_relax_other_checks() -> None:
    for kept in (
        replace(P, hh=10),
        replace(P, trigger="dual", hh=9),
        replace(P, trigger="strong_hv", hv=5, support=3, spread=1, margin=4),
    ):
        assert rule.keep(kept, 10)
        assert not rule.START.adds(kept)
    for failed in (
        replace(P, margin=-6.00001),
        replace(P, hv=-0.00001),
        replace(P, spread=2.00001),
        replace(P, support=0),
        replace(P, trigger="dual"),
        replace(P, trigger="supported_hv"),
    ):
        assert not rule.keep(failed, 0)
    assert rule.keep(replace(P, distance=900, background=-19), 2)


def test_texture_uses_full_ring_and_ignores_guard() -> None:
    power = np.ones((512, 512))
    power[0:25, :61] = 10
    power[25:36, 25:36] = 100
    assert rule.texture(power, 30, 30) == 5
    assert rule.texture(power, 481, 481) == 0
    power[25:36, 25:36] = 1
    assert rule.texture(power, 30, 30) == 5
    with pytest.raises(ValueError, match="support"):
        rule.texture(power, 482, 481)


def test_area_ratios_and_separate_smooth_counts() -> None:
    a = dict(
        area=12.0,
        smooth_area=3.0,
        water_points=4,
        smooth_points=1,
        raw=6,
        priority=5,
        baseline=2,
        smooth_priority=3,
        smooth_baseline=1,
        eligible=2,
        added=1,
    )
    b = dict(a, area=4.0, smooth_area=3.0, smooth_points=3)
    out = run.summary([a, b])
    assert out["share_smooth"] == 6 / 16
    assert out["full"]["peaks"] == 6 and out["smooth"]["peaks"] == 4
    assert out["smooth"]["per_km2"] == 4 / 6
    assert run.summary([])["smooth"]["upper_per_km2"] is None
    assert not run.summary([])["full"]["within_limit"]
    assert math.isclose(check.MINIMUM_KM2, -math.log(ALPHA) / TARGET)
    assert not run.rates(0, 40)["within_limit"] and run.rates(0, 41)["within_limit"]
    assert not run.rates(1, 41)["within_limit"]


def test_changed_rule_is_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(rule, "CUT", 2.191)
    with pytest.raises(ValueError, match="freeze changed"):
        rule.verify()


def test_grouped_replay() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "21ebbd578413e107011d980ac589c9e0e7f527d7a78e470e777941a6d06cc6af"
    )
    assert report["binding"]["independent_testing"] is False
    assert report["total"]["windows"] == 117
    assert report["total"]["priority"] == 564
    assert report["total"]["baseline"] == 0
    assert report["total"]["eligible"] == 19
    assert report["total"]["smooth"]["peaks"] == report["total"]["added"] == 4
    assert report["sites_adding"] == 3
    assert report["zones"]["offshore"]["windows"] == 117
    assert report["groups"]["avalon_winter"]["eligible"] == 0
    assert len(report["sites"]) == 9 and report["blocks"] == 2
    assert "labrador_winter" not in report["groups"]
    assert report["previous_smooth_water"]["ice_context"]["gap_km2"] > 27
    assert report["previous_smooth_water"]["offshore"]["gap_km2"] > 17
    report["total"]["added"] += 1
    with pytest.raises(ValueError, match="counts differ"):
        run.validate(report)
