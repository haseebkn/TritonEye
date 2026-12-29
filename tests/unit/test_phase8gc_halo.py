"""Context geometry, missing dual-band support and strip storage budgets."""

from types import SimpleNamespace
from typing import cast

import numpy as np
import pytest
from shapely.geometry import box, mapping

from agents import phase8gb
from agents import phase8gc_halo as halo
from agents.calibration import Calibrator
from agents.hh_hv_native import Band


def _band(pol: str, grid: str = "same", last: int = 999) -> Band:
    calibration = cast(
        Calibrator, SimpleNamespace(lut_pixels=[0, last], lut_lines=[0, 999])
    )
    return Band(pol, grid, 1000, 1000, calibration)


def test_expansion_preserves_origin_registration_and_lut() -> None:
    hh, hv = _band("HH"), _band("HV")
    assert halo._extent((hh, hv), [80, 123, 512, 512]) == [50, 93, 572, 572]
    assert halo._extent((hh, hv), [458, 30, 512, 512]) == [428, 0, 572, 572]
    for x, y in [(29, 30), (459, 30), (30, 29), (30, 459)]:
        with pytest.raises(ValueError, match="Context"):
            halo._extent((hh, hv), [x, y, 512, 512])
    with pytest.raises(ValueError, match="Context"):
        halo._extent((hh, _band("HV", last=570)), [30, 30, 512, 512])
    with pytest.raises(ValueError, match="registered"):
        halo._extent((hh, _band("HV", grid="different")), [30, 30, 512, 512])


def test_outer_context_must_fit_reserved_footprint(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locate(xml: bytes, row: int, col: int) -> tuple[float, float]:
        return col / 1000, row / 1000

    monkeypatch.setattr(phase8gb, "locate", locate)
    extent = [100, 100, 572, 572]
    halo._inside(b"", extent, mapping(box(0.09, 0.09, 0.68, 0.68)))
    with pytest.raises(ValueError, match="envelope"):
        halo._inside(b"", extent, mapping(box(0.11, 0.11, 0.65, 0.65)))


def test_no_measurement_padding_or_denominator_change() -> None:
    available = np.zeros((2, 572, 572), dtype=np.bool_)
    available[:, 30:-30, 30:-30] = True
    expected = np.zeros((512, 512), dtype=np.bool_)
    expected[30:-30, 30:-30] = True
    np.testing.assert_array_equal(halo.supported(available), expected)
    available[:] = True
    complete = halo.supported(available)
    assert complete.shape == (512, 512) and complete.all()
    available[1, 0, 0] = False
    support = halo.supported(available)
    assert not support[0, 0] and support.sum() == 512**2 - 1
    with pytest.raises(ValueError, match="validity"):
        halo.supported(available[:1])


def test_ring_requires_a_valid_centre_but_excludes_inner_guard() -> None:
    available = np.ones((2, 572, 572), dtype=np.bool_)
    available[0, 130, 130] = False
    support = halo.supported(available)
    assert not support[100, 100]
    assert support[100, 105] and not support[100, 106]
    assert not support[130, 130] and support[131, 131]


def test_coalescing_disjoint_and_overlapping_rows() -> None:
    assert halo._rows([[0, 100, 572, 572], [800, 135, 572, 572]]) == 607
    assert halo._rows([[0, 800, 572, 572], [0, 100, 572, 572]]) == 1144
    width = 1000
    receipts = [
        dict(length=2 * width * 512, offset=100 + 2 * width * y) for y in (200, 300)
    ]
    band = dict(range_receipts=receipts, measurement_bytes=2000000)
    record = dict(
        rois=[dict(window=[x, y, 512, 512]) for x, y in [(50, 200), (200, 300)]],
        native_bands=[band, band],
    )
    extents = [[20, 170, 572, 572], [170, 270, 572, 572]]
    assert halo._estimates(record, width, extents) == (1144 * 4000, 672 * 4000)
    receipts[1]["offset"] += 100
    with pytest.raises(ValueError, match="offsets"):
        halo._estimates(record, width, extents)
