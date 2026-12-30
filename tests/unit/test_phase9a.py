"""Synthetic Phase 9A checks. No regional images or private caches required."""

from __future__ import annotations

import hashlib
import json
import math
from typing import Any

import numpy as np
import pytest

from agents import phase7, phase9a, phase75
from agents import phase9a_replay as replay
from agents.artifacts import REPO_ROOT

BANDS = ("HH", "HV")


def blank() -> np.ndarray[Any, Any]:
    return np.full((2, 512, 512), -24, dtype=np.float32)


def test_ordered_subset_preserves_full_reference_and_input() -> None:
    image = blank()
    image[:, 30, 481] += 19
    image[:, 481, 30] += 22
    image[:, 100, 90] += 10  # Dual, but too weak averaged over nine pixels.
    image[0, 200, 250] += 25  # Bright HH alone.
    image[1, 325, 400] += 15  # Strong HV alone.
    image[1, 400, 180] += 7  # Deferred.
    original = image.copy()
    reference = phase75.rank(image)
    result = phase9a.rank(image, polarizations=BANDS)
    assert np.array_equal(original, image)
    assert result["reference"] == reference
    assert result["priority_xy"] == [list(p) for p in phase75.points(reference, True)]
    assert len(result["priority_xy"]) == 5
    assert [r["reason"] for r in result["rows"]] == [
        "dual",
        "dual",
        "dual",
        "strong_hv",
        "hh_only",
        "defer",
    ]
    assert result["strict_xy"] == [[30, 481], [481, 30]]
    assert result["rows"][0]["hh_contrast_3_db"] == pytest.approx(
        10 * math.log10((10**2.2 + 8) / 9)
    )
    assert result["rows"][4]["hh_contrast_3_db"] > phase9a.HH_CUTOFF_DB
    assert not result["rows"][4]["strict"]


def test_hh_power_ring_guard_cap_and_channel() -> None:
    image = blank()
    image[1] = -10  # Must have no effect on the HH measurement.
    image[0, 99:102, 149:152] += 12
    image[0, 95, 145:156] += 34  # Inside the guard but outside the core.
    image[0, 70, 120] += 34  # Isolated ring outlier, capped at background.
    assert phase9a._hh_contrast(image, 150, 100) == pytest.approx(12)
    image[0, 70:95, 120:181] += 10
    # The outlier is capped at 10x and 25 complete rows are now 10x.
    mean = 1 + 9 * 25 * 61 / (61**2 - 11**2)
    assert phase9a._hh_contrast(image, 150, 100) == pytest.approx(
        12 - 10 * math.log10(mean)
    )


def test_strict_comparison_without_rounding(monkeypatch: pytest.MonkeyPatch) -> None:
    image = blank()
    image[:, 230, 331] += 20
    cutoff = phase9a.HH_CUTOFF_DB
    for value, passes in (
        (8.29, False),
        (cutoff, False),
        (math.nextafter(cutoff, math.inf), True),
    ):
        monkeypatch.setattr(phase9a, "_hh_contrast", lambda *_: value)
        result = phase9a.rank(image, polarizations=BANDS)
        assert result["priority_xy"] == [[331, 230]]
        assert result["strict_xy"] == ([[331, 230]] if passes else [])


def test_two_neighbouring_single_band_peaks_are_not_dual() -> None:
    image = blank()
    image[0, 100, 100] += 23
    image[1, 101, 100] += 19
    result = phase9a.rank(image, polarizations=BANDS)
    assert result["priority_xy"] == [[100, 100]]
    assert result["strict_xy"] == []


def test_empty_and_invalid_windows() -> None:
    image = blank()
    result = phase9a.rank(image, polarizations=BANDS)
    assert result["priority_xy"] == result["strict_xy"] == result["rows"] == []
    with pytest.raises(ValueError, match="HH then HV"):
        phase9a.rank(image, polarizations=("HV", "HH"))
    with pytest.raises(ValueError, match="support"):
        phase9a.rank(image[:, :511], polarizations=BANDS)
    for value in (-60.0, -np.inf, np.nan):
        image[1, 0, 0] = value
        with pytest.raises(ValueError, match="support"):
            phase9a.rank(image, polarizations=BANDS)


def test_surface_join_uses_xy_and_keeps_land() -> None:
    image = blank()
    image[:, 70, 180] += 23
    image[0, 200, 80] += 18
    result = phase9a.rank(image, polarizations=BANDS)
    source = dict(
        setting="mixed",
        raw=[[80, 200], [180, 70]],
        shore=[dict(physical_surface="water"), dict(physical_surface="land")],
    )
    window = replay._window(result, source)
    assert window["strict_xy"] == [[180, 70]]
    assert replay._summary([window])["mapped_water"] == dict(
        raw=1, priority=1, strict=0
    )
    with pytest.raises(ValueError, match="mismatch"):
        replay._window(result, source | {"raw": [[80, 200], [80, 200]]})
    with pytest.raises(ValueError, match="mismatch"):
        replay._window(result, source | {"raw": [[80, 200], [180, 71]]})


def test_published_rule_is_bound_to_code_and_reference() -> None:
    report = json.loads(replay.RECEIPT.read_bytes())
    reference = json.loads((replay.RECEIPT.parent / "phase75.json").read_bytes())
    assert report["phase75_results_sha256"] == reference["results_sha256"]
    assert report["phase7_analysis_sha256"] == reference["baseline_sha256"]
    assert report["detector_config_sha256"] == phase7.generator.CONFIG_SHA256
    assert report["rule"] == phase9a.RULE
    assert report["hh_cutoff_db"] == phase9a.HH_CUTOFF_DB
    assert report["false_alarms_per_water_km2"] is None
    for name, expected in report["code_sha256_lf"].items():
        source = (REPO_ROOT / "agents" / name).read_bytes().replace(b"\r\n", b"\n")
        assert hashlib.sha256(source).hexdigest() == expected
    for key, counts in report["by_setting"].items():
        prior = reference["by_setting"][key]
        assert counts["windows"] == prior["windows"]
        assert counts["raw"] == prior["baseline"]
        assert counts["priority"] == prior["priority"]
        assert counts["strict"] <= counts["dual"] <= counts["priority"]
