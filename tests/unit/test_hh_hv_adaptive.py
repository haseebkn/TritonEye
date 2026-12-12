"""Synthetic HH/HV rings independent of project imagery or review outcomes."""

from typing import Any

import numpy as np
import pytest

from agents import hh_hv_adaptive as adaptive
from agents import hh_hv_candidates as fixed


def reference(image: Any) -> Any:
    return fixed.generate(
        image, polarizations=("HH", "HV"), settings=fixed.frozen_settings()[0]
    )


def test_homogeneous_preserves_frozen_output_and_input() -> None:
    image = np.random.default_rng(183).normal(-22, 1, (2, 96, 113)).astype("f4")
    image[1, 55, 60] = -10
    image[0, 56, 61] = -11
    image[0, 30, 30] = -8
    original = image.copy()
    computed = adaptive.generate(image)
    assert computed == reference(image)
    assert computed[1]["evaluated_pixels"] == 36 * 53
    assert computed[1]["components"] == 2
    assert computed[0][1]["component_pixels"] == 2
    np.testing.assert_array_equal(image, original)


@pytest.mark.parametrize("band,signal", [(0, 8.0), (1, 6.0)])
def test_mixed_ring_exact_threshold_in_each_band(band: int, signal: float) -> None:
    image = np.full((2, 61, 61), -24, dtype="f4")
    image[:, :10, :] += 18
    image[band, 30, 30] += signal
    image[1 - band, 30, 30] -= 1
    assert not reference(image)[0]
    rows, support = adaptive.generate(image)
    assert support["evaluated_pixels"] == 1
    (row,) = rows
    assert row["contrast_db_hh_hv"][band] == signal
    assert row["contrast_db_hh_hv"][1 - band] == -1
    assert row["triggered_polarizations"] == [("HH", "HV")[band]]
    assert row["threshold_margin_db"] == 0
    assert row["operational_alert"] is False


def test_guard_and_valid_mask_are_preserved() -> None:
    image = np.full((2, 61, 61), -20.0)
    image[:, :15, :] = 0
    image[0, 30, 30] = -9
    image[1, 26, 26] = np.nan
    rows, support = adaptive.generate(image)
    assert rows[0]["peak_pixel_xy"] == [30, 30]
    assert support["valid_pixels"] == 61**2 - 1
    assert support["evaluated_pixels"] == 1
    image[0, 24, 30] = -60
    assert adaptive.generate(image) == reference(image)
    assert adaptive.generate(image)[1]["evaluated_pixels"] == 0


def test_pruning_and_grouping_match_exhaustive_ring_estimate() -> None:
    """Naive full scan at every valid centre, without the fast pruning step."""
    rng = np.random.default_rng(374)
    image = rng.normal(-20, 2, (2, 81, 83))
    image[0, :25, :] += 21
    image[1, :, :26] += 19
    image[:, 30:51:4, 30:53:5] += 11
    settings, _ = fixed.frozen_settings()
    mask = np.ones((61, 61), dtype=bool)
    mask[25:36, 25:36] = False
    contrast = np.full_like(image, -np.inf)
    valid = np.ones(image.shape[1:], dtype=bool)
    support = np.zeros_like(valid)
    support[30:-30, 30:-30] = True
    for y, x in zip(*np.nonzero(support), strict=True):
        samples = image[:, y - 30 : y + 31, x - 30 : x + 31][:, mask]
        power_db = 10 * np.log10((10 ** (samples / 10)).mean(axis=1))
        mixed = power_db - samples.mean(axis=1) >= adaptive.GAP_DB
        assert mixed.all()
        contrast[:, y, x] = image[:, y, x] - np.median(samples, axis=1)
    expected = fixed._components(contrast, valid, support, ("HH", "HV"), settings)
    assert expected[1]["candidate_count"] > 5
    assert adaptive.generate(image) == expected


@pytest.mark.parametrize("shape", [(1, 61, 61), (2, 60, 61), (2, 512, 512, 1)])
def test_reject_invalid_input_shape(shape: tuple[int, ...]) -> None:
    with pytest.raises(ValueError, match="HH then HV"):
        adaptive.generate(np.zeros(shape))


def test_reject_dn_and_unrepresentable_power() -> None:
    with pytest.raises(ValueError, match="floating-point"):
        adaptive.generate(np.ones((2, 61, 61), dtype=np.uint16))
    with pytest.raises(ValueError, match="Nonfinite"):
        adaptive.generate(np.full((2, 61, 61), 5000.0))
