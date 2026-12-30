"""Synthetic decisions and aggregate-only evidence checks for the seven losses."""

from __future__ import annotations

import math
from copy import deepcopy
from dataclasses import replace

import pytest

from agents import phase9a, phase9d
from agents import phase9d1_extension_run as extension
from agents import phase9d1_misses as study
from agents import phase9d1_misses_run as run
from agents.artifacts import digest

HV = study.Peak(100, "supported_hv", 3, 5, 3, 1, 2, -25)
HH = replace(HV, trigger="hh_only", hh=10, hv=0, spread=2, support=0, margin=-9)
MISS = replace(HV, hh=2)
BAND = study.SMALL[0]


def test_frozen_boundaries_and_separate_paths() -> None:
    dual = replace(HV, trigger="dual", hh=phase9a.HH_CUTOFF_DB)
    assert dual.failures() == {"hh": 0}
    assert dual.kept() == (False, False, False)
    assert replace(dual, hh=math.nextafter(dual.hh, math.inf)).kept() == (
        True,
        True,
        True,
    )
    assert HH.kept() == (True, True, True)
    assert HV.kept() == (False, True, True)
    extra = replace(HH, hh=8, hv=2, support=3, margin=-3, spread=1)
    assert extra.kept() == (False, False, True)
    assert extra.failures() == {"hh": 2}
    assert extra.failures(extra=True) == {}
    assert replace(extra, margin=-4, support=2).failures(extra=True) == {
        "support": 1,
        "margin": 1,
    }
    with pytest.raises(ValueError, match="trigger"):
        replace(HV, trigger="defer").kept()


def test_deficits_are_joint_on_one_peak() -> None:
    weak = replace(MISS, hv=4, spread=1.5, support=2, margin=1)
    assert weak.failures() == {
        "hh": 1,
        "hv": 1,
        "spread": 0.5,
        "support": 1,
        "margin": 1,
    }
    # Neither peak passes. Combining the strongest channel of each would pass.
    peaks = [MISS, replace(HV, hv=4, background=-21)]
    lost = study.Forecast("test", BAND, 2, peaks)
    kept = study.Forecast("test", BAND, 3, [*peaks, HV])
    report = study.summary([lost, kept])
    assert report["lost"]["matches"] == report["retained"]["matches"] == 1
    assert report["lost"]["multiple_peaks"] == 1
    assert report["lost"]["median_background_db"] == -25
    assert report["one_gate_forecasts"] == 1 and report["lost_peaks"] == 2


def test_radius_sensitivity_and_unmatched_forecasts() -> None:
    rows = [
        study.Forecast("a", BAND, 1, [MISS, replace(HV, distance=150)]),
        study.Forecast("b", BAND, 0, []),
        study.Forecast("b", BAND, 1, []),
    ]
    counts = study.summary(rows)
    assert counts["no_raw"] == counts["deferred_only"] == 1
    assert counts["lost"]["row2_by_radius_m"] == {"50": 0, "100": 0, "150": 1, "250": 1}
    assert counts["retained"]["median_background_db"] is None


def test_distant_pattern_match_requires_exact_trigger_and_conditions() -> None:
    away = replace(MISS, distance=251)
    row = study.Forecast(
        "one",
        BAND,
        1,
        [
            MISS,
            replace(MISS, distance=250),
            away,
            replace(away, trigger="strong_hv"),
            replace(away, hv=4),
            replace(HV, distance=251),
        ],
    )
    second = study.Forecast("one", BAND, 0, [away, away])
    assert study.workload([row, second]) == dict(
        priority_peaks=6,
        excluded_by_row2=5,
        same_pattern=3,
        windows=2,
        passes=1,
        patterns={"supported_hv/hh": 3},
    )
    assert study.workload([second])["same_pattern"] == 0


def test_worksheet_anonymous_and_in_band_order() -> None:
    text = study.worksheet(
        [
            study.Forecast("hidden", study.SMALL[1], 1, [MISS]),
            study.Forecast("private", BAND, 1, [replace(HH, hh=7)]),
        ]
    )
    assert "hidden" not in text and "private" not in text
    assert text.index("hh_only") < text.index("supported_hv")
    assert text.count("| A |") == text.count("| B |") == 1


def test_public_evidence_and_tampering() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "b545ee8434c20b10c2d854cdd4993cf44a2eee97bb03e5fe787a74dfd1fc181b"
    )
    assert report["under25"]["lost"]["matches"] == 7
    assert report["under25"]["no_raw"] == 3
    assert report["workload"]["same_pattern"] == 192
    previous = phase9d._load(extension.PUBLIC)["report"]
    for path in (
        ("under25", "retained", "matches"),
        ("by_size_bin", "5to14", "lost", "passes"),
        ("under25", "lost", "row2_by_radius_m", "150"),
        ("workload", "same_pattern"),
        ("under25", "failed_gates", "hh"),
        ("binding", "measurements_opened"),
    ):
        altered = deepcopy(report)
        node = altered
        for key in path[:-1]:
            node = node[key]
        node[path[-1]] += 1
        with pytest.raises(ValueError):
            run.validate(altered, previous)
