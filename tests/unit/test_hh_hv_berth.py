"""Temporal review uses only calibrated coastal pairs and never raises alerts."""

from typing import Any

import numpy as np
import pytest

from agents import hh_hv_berth as berth

Row = dict[str, Any]
Array = np.ndarray[Any, Any]


def pair() -> tuple[Array, Array]:
    rng = np.random.default_rng(33)
    a = rng.uniform(-25, -10, (2, 512, 512)).astype("<f4")
    b = np.roll(a, (11, -7), axis=(1, 2))
    return a, b


def peak() -> Row:
    return {
        "peak_pixel_xy": [240, 240],
        "route": "withheld",
        "water_probes": 1,
        "probe_radius_px": 20,
        "aid": {"nearby": False},
        "shoreline": {"infrastructure_proximity": False},
    }


def test_registration_change_and_exclusions() -> None:
    a, b = pair()
    a[:, 238:243, 238:243] = 5
    p = peak()
    result = berth.screen(
        a,
        b,
        [
            p,
            {**p, "water_probes": 0},
            {**p, "aid": {"nearby": True}},
            {**p, "shoreline": {"infrastructure_proximity": True}},
            {**p, "route": "likely_clutter"},
            {**p, "probe_radius_px": 10},
        ],
    )
    assert result["shift_xy"] == [-7, 11]
    (item,) = result["checks"]
    assert item["seasonal_review"] and item["operational_alert"] is False
    assert p == peak()


def test_stationary_and_single_band_changes() -> None:
    a, b = pair()
    a[:, 238:243, 238:243] = 3
    # The brightest patch is two pixels from the registered point in one band.
    b[0, 249:254, 233:238] = 3
    assert not berth.screen(a, b, [peak()])["checks"][0]["seasonal_review"]
    b[1, 249:254, 233:238] = 3
    assert berth._change(a, b, 240, 240, -7, 11) == [0.0, 0.0]


def test_unreliable_pairs_abstain() -> None:
    a, b = pair()
    assert berth.screen(a, np.full_like(a, -10), [peak()])["status"] == "unregistered"
    assert berth.screen(a, b[:, :, ::-1], [peak()])["status"] == "unregistered"
    assert berth._offset(a, np.roll(a, 24, axis=2)) is None
    a[0, 0, 0] = -60
    with pytest.raises(ValueError, match="complete"):
        berth.screen(a, b, [peak()])
    with pytest.raises(ValueError, match="Incomplete"):
        berth._change(a, b, 30, 30, -28, 0)
