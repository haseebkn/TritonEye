"""Synthetic checks for provisional comparisons and photometry."""

from typing import Any

import numpy as np
import pytest

from agents import phase7_v4 as v4


def test_compare_drops_border_and_pairs_a_peak_once() -> None:
    row = {"raw": [[30, 80], [250, 300]], "retained": [[250, 300]]}
    objects = [
        dict(center_xy=[29, 80], in_support=False, classification="Possible vessel"),
        dict(center_xy=[40, 80], in_support=True, classification="Uncertain"),
        dict(center_xy=[41, 80], in_support=True, classification="Possible vessel"),
        dict(center_xy=[250, 300], in_support=True, classification="Possible vessel"),
        dict(center_xy=[251, 300], in_support=True, classification="Uncertain"),
    ]
    raw = v4.compare_all(row, objects, "raw")
    assert raw == dict(
        candidates=2,
        without_annotation=0,
        exact_pixel=1,
        Uncertain=1,
        **{"Possible vessel": 1},
    )
    retained = v4.compare_all(row, objects, "retained")
    assert retained["Uncertain"] == 0
    assert retained["Possible vessel"] == 1
    assert v4.compare_all(row, [], "raw")["without_annotation"] == 2


@pytest.mark.parametrize("x,y,n", [(100, 90, 9), (0, 90, 6), (511, 511, 4)])
def test_linear_core_clipped_at_edges(x: int, y: int, n: int) -> None:
    image = np.full((2, 512, 512), -20.0)
    image[0, y, x] = -10
    values = v4.measurements(image, (x, y))
    assert values[0] == pytest.approx([-10, -20, 10 * np.log10((n + 9) / n)])
    assert values[1] == pytest.approx([-20, -20, 0])


def test_v4_prose_order_and_rounding() -> None:
    image = np.full((2, 512, 512), -23.0)
    image[1] = -17
    obj: dict[str, Any] = dict(
        center_xy=[36, 30],
        evidence="HV " + ", ".join(f"= {v:.1f} dB" for v in [-17, -17, 0, -23, -23, 0]),
    )
    assert v4.check_values(image, obj)[0, 0] == -23
    obj["evidence"] = obj["evidence"].replace("-17.0", "-17.1")
    with pytest.raises(ValueError, match="measurement"):
        v4.check_values(image, obj)


def test_tail_count_keeps_border_out_of_support() -> None:
    image = np.random.default_rng(43).normal(-20, 1, (512, 512))
    image[10, 100] = image[200, 200] = 0
    total, inside, maximum = v4.context(image)
    assert (total, inside) == (2, 1)
    assert maximum > 9
