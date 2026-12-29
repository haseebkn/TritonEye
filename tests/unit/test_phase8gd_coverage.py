"""Synthetic native grids and shorelines for the fixed water denominator."""

from __future__ import annotations

import json
from typing import Any

import numpy as np
import pytest
from shapely import STRtree
from shapely.geometry import box

from agents import phase8gb
from agents import phase8gd_coverage as study
from agents.phase8gc_halo import supported


def _grid() -> bytes:
    points = "".join(
        f"<geolocationGridPoint><line>{y}</line><pixel>{x}</pixel>"
        f"<longitude>{-55+x/10000}</longitude><latitude>{50+y/10000}</latitude>"
        "</geolocationGridPoint>"
        for y in (0, 999)
        for x in (0, 999)
    )
    return (
        "<product><imageAnnotation><imageInformation>"
        "<numberOfLines>1000</numberOfLines><numberOfSamples>1000</numberOfSamples>"
        "</imageInformation></imageAnnotation><geolocationGrid>"
        f'<geolocationGridPointList count="4">{points}</geolocationGridPointList>'
        "</geolocationGrid></product>"
    ).encode()


def _row(group: str = "private-pass") -> dict[str, Any]:
    return dict(
        region="Labrador",
        regime="coastal",
        epoch="winter",
        acquisition_group=group,
        xml=_grid(),
        window=[100, 200, 512, 512],
        valid=np.ones((2, 572, 572), dtype=np.bool_),
    )


def test_matches_original_coastal_water_without_shrinking_denominator() -> None:
    row = _row()
    outer, core = (
        phase8gb._grid_polygon(row["xml"], row["window"], inset) for inset in (0, 30)
    )
    beach = box(-56, 49, -54.97, 51)
    land = STRtree([beach, beach])
    water, old = phase8gb._water(outer, core, land)
    result = study.measure([row], land)
    stats = result["estimated_water"]["overall"]
    assert stats["water_km2"] == round(water / 1e6, 4)
    assert stats["original_supported_water_km2"] == round(old / 1e6, 4)
    assert stats["original_fraction"] == round(old / water, 6)
    assert stats["fraction"] == 1.0
    assert result["original_supported_pixels"] == 452**2
    assert result["supported_pixels"] == result["evaluation_pixels"] == 512**2
    assert result["valid_context_pixels"] == 572**2
    assert result["all_strata_meet_processing_target"]
    assert not result["regional_scoring"]
    assert not result["independently_measured_water_km2"]
    assert "private-pass" not in json.dumps(result)

    row["valid"][0] = False
    row["valid"][0, 30:-30, 30:-30] = True
    no_border = study.measure([row], land)
    current = no_border["estimated_water"]["overall"]
    assert current["water_km2"] == stats["water_km2"]
    assert current["fraction"] == stats["original_fraction"]
    assert no_border["supported_pixels"] == 452**2
    assert not no_border["all_strata_meet_processing_target"]


def test_water_support_excludes_invalid_band_and_retains_guard_hole() -> None:
    row = _row()
    row["valid"][1, 230, 230] = False
    result = study.measure([row], STRtree([]))
    assert result["valid_dual_band_pixels"] == 512**2 - 1
    lost = 61**2 - 11**2 + 1
    assert result["supported_pixels"] == 512**2 - lost
    assert result["original_supported_pixels"] == 452**2 - lost
    stats = result["estimated_water"]["overall"]
    assert stats["fraction"] == pytest.approx(1 - lost / 512**2, abs=0.00001)
    # Put the entire missing component over mapped land. Pixel support stays
    # unchanged, but supported water is once again the full mapped area.
    land = STRtree([box(-54.976, 50.03, -54.962, 50.05)])
    over_land = study.measure([row], land)
    assert over_land["supported_pixels"] == result["supported_pixels"]
    assert over_land["estimated_water"]["overall"]["fraction"] == 1.0


def test_outer_corner_loss_and_no_available_support() -> None:
    row = _row()
    row["valid"][0, 0, 0] = False
    result = study.measure([row], STRtree([]))
    assert result["supported_pixels"] == 512**2 - 1
    assert result["valid_dual_band_pixels"] == 512**2
    assert result["estimated_water"]["overall"]["fraction"] < 1
    row["valid"][:] = False
    none = study.measure([row], STRtree([]))
    assert not none["supported_pixels"]
    assert none["estimated_water"]["overall"]["fraction"] == 0
    assert none["estimated_water"]["overall"]["water_km2"] > 0


def test_overall_pass_cannot_hide_missing_stratum() -> None:
    rows = [_row(str(i)) for i in range(4)]
    row = rows[-1]
    row.update(region="Newfoundland", regime="offshore", epoch="summer")
    row["valid"][:, :30, :] = False
    row["valid"][:, -30:, :] = False
    result = study.measure(rows, STRtree([]))
    assert result["acquisitions"] == 4
    assert result["estimated_water"]["overall"]["meets_processing_target"]
    assert not result["all_strata_meet_processing_target"]
    stats = result["estimated_water"]["Newfoundland summer offshore"]
    assert not stats["meets_processing_target"]
    assert stats["fraction"] == pytest.approx(452 / 512, abs=1e-5)
    assert result["supported_pixels"] == 3 * 512**2 + supported(row["valid"]).sum()


def test_threshold_before_rounding_and_invalid_inputs() -> None:
    assert not study._summary([(1, 0.8, 0.8999999)])["meets_processing_target"]
    assert study._summary([(1, 0.8, 0.9)])["meets_processing_target"]
    row = _row()
    for bad in (
        [],
        [row, row],
        [dict(row, window=[100, 200, 452, 452])],
        [dict(row, valid=row["valid"][:1])],
        [dict(row, region="overall")],
    ):
        with pytest.raises(ValueError):
            study.measure(bad, STRtree([]))
    with pytest.raises(ValueError, match="No mapped water"):
        study.measure([row], STRtree([box(-60, 49, -52, 53)]))
