"""Synthetic triage cases only. No reviewed imagery or detector labels."""

import json
from typing import Any

import numpy as np
import pytest

from agents.hh_hv_candidates import frozen_settings, generate
from agents.hh_hv_clutter import classify


def _ocean() -> np.ndarray[Any, Any]:
    a = np.full((2, 512, 512), -20.0, dtype=np.float32)
    a[1] -= 6
    return a


def _peak() -> dict[str, Any]:
    return dict(
        peak_pixel_xy=[40, 70],
        triggered_polarizations=["HH"],
        component_pixels=1,
        threshold_margin_db=0.5,
    )


def test_weak_isolated_singleton_and_offset_support() -> None:
    a = _ocean()
    a[0, 70, 40] += 8.5
    frozen, _ = frozen_settings()
    peaks, _ = generate(a, polarizations=("HH", "HV"), settings=frozen)
    assert len(peaks) == 1
    p = peaks[0]
    saved = json.dumps(p)
    result = classify(a, p)
    assert result["tier"] == "likely_clutter"
    assert result["reason"] == "isolated_weak_spike"
    assert result["ring_pixels"] == 840
    # Subthreshold cross-pol evidence on one adjacent native pixel.
    a[1, 71, 39] += 4.0
    assert classify(a, p)["reason"] == "cross_band_support"
    a[1, 71, 39] += 1.0
    result = classify(a, p)
    assert result["tier"] == "priority"
    assert result["core_support_px_hh_hv"] == [1, 1]
    json.dumps(result, allow_nan=False)
    assert json.dumps(p) == saved


@pytest.mark.parametrize("band", [0, 1])
def test_single_band_strength_and_shoulders_protect_singletons(band: int) -> None:
    a = _ocean()
    a[band, 70, 40] += 9 if band == 0 else 7
    p = _peak()
    p["triggered_polarizations"] = [("HH", "HV")[band]]
    a[band, 70, 39:42:2] += 4
    assert classify(a, p)["reason"] == "spatial_support"
    a = _ocean()
    a[band, 70, 40] += 11
    p["threshold_margin_db"] = 3.0
    assert classify(a, p)["tier"] == "review"
    assert classify(a, p)["reason"] == "strong_single_band"


def test_like_bright_sea_returns_and_guard() -> None:
    a = _ocean()
    a[0, 70, 40] += 8.5
    a[0, 63, 30:41] += 8
    a[0, 66, 36:45] += 12
    p = _peak()
    result = classify(a, p)
    assert result["comparable_ring_px"] == 11
    assert result["tier"] == "likely_clutter"
    assert result["reason"] == "repeated_weak_spikes"
    # Two bright bands at the same pixel must not be demoted as a sea spike.
    a[1, 70, 40] += 7
    p["triggered_polarizations"] = ["HH", "HV"]
    assert classify(a, p)["tier"] != "likely_clutter"


def test_mixed_sea_or_land_context_abstains() -> None:
    a = _ocean()
    a[0, 70, 40] += 8.5
    a[0, :, :35] += 12
    result = classify(a, _peak())
    assert result["tier"] == "review"
    assert result["reason"] == "heterogeneous_background"


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -60.0])
def test_invalid_support_cannot_demote(value: float) -> None:
    a = _ocean()
    a[1, 68, 40] = value
    assert classify(a, _peak()) == {"tier": "review", "reason": "invalid_context"}
    p = _peak()
    p["peak_pixel_xy"] = [0, 511]
    assert classify(a, p) == {"tier": "review", "reason": "incomplete_context"}


def test_expected_native_shape_and_component() -> None:
    p = _peak()
    with pytest.raises(ValueError):
        classify(_ocean()[:1], p)
    for kwargs in (
        dict(peak_pixel_xy=[True, 70]),
        dict(triggered_polarizations=["VV"]),
        dict(component_pixels=0),
        dict(threshold_margin_db=float("nan")),
    ):
        with pytest.raises(ValueError):
            classify(_ocean(), {**p, **kwargs})
