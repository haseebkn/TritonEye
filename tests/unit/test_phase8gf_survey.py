"""Synthetic visits and survey polygons only."""

from __future__ import annotations

import json
from typing import Any

import pytest
from shapely import STRtree
from shapely.geometry import box, mapping

from agents import phase8gb
from agents import phase8gf_survey as survey
from agents.artifacts import digest

Row = dict[str, Any]
SCENE = box(-55.1, 54, -55, 54.05)
LAND = box(-55.2, 53, -55.08, 55)
SEA = SCENE.difference(LAND)


@pytest.fixture
def windows(monkeypatch: pytest.MonkeyPatch) -> list[Row]:
    # Same geography, distinct independent visits. Only the first is observed.
    rows = [
        dict(
            id=f"product-{d}",
            group=f"acquisition-{d}",
            cohort="labrador",
            footprint=mapping(SCENE),
            first_row_utc=f"2026-02-0{d}T10:00:00Z",
            last_row_utc=f"2026-02-0{d}T10:00:00.766Z",
        )
        for d in range(1, 5)
    ]
    monkeypatch.setattr(survey, "WINDOWS", digest(rows))
    monkeypatch.setattr(survey, "WATER_KM2", round(phase8gb._area(SEA) * 4 / 1e6, 4))
    return rows


def _record(**kwargs: Any) -> Row:
    record: Row = dict(
        source="private-survey",
        source_sha256="f" * 64,
        licence="mock",
        permitted=True,
        independent=True,
        lineage=["private-aircraft-receipt"],
        independence_basis="separate synthetic observations",
        start_utc="2026-02-01T09:59:59.500Z",
        end_utc="2026-02-01T10:00:01.266Z",
        uncertainty_s=0.5,
        footprint=mapping(SCENE),
        visible=mapping(SCENE),
        visibility_limits="clear everywhere within the given mask",
    )
    record.update(kwargs)
    return record


def test_combined_visibility_and_fixed_denominator(windows: list[Row]) -> None:
    land = STRtree([LAND, LAND])
    other_cohort = [dict(cohort="transfer")]
    baseline = survey.screen(windows + other_cohort, [], land)
    assert baseline["windows"] == 4
    assert baseline["candidate_water_km2"] == 0
    left = _record(visible=mapping(box(-55.1, 54, -55.02, 54.05)))
    right = _record(
        source="second-survey",
        source_sha256="a" * 64,
        visible=mapping(box(-55.04, 54, -55, 54.05)),
    )
    partial = survey.screen(windows, [left, left], land)
    assert partial["candidate_fraction"] == pytest.approx(0.1875, abs=1e-5)
    full = survey.screen(windows, [left, right, left], land)
    assert full["water_km2"] == partial["water_km2"] == baseline["water_km2"]
    assert full["candidate_fraction"] == 0.25
    assert full["candidate_water_km2"] == round(phase8gb._area(SEA) / 1e6, 4)
    assert full["windows_with_candidate_water"] == 1
    assert full["independently_measured_water_km2"] == full["labels_admitted"] == 0
    assert not full["regional_scoring"]
    assert "private" not in json.dumps(full)
    assert "coordinates" not in json.dumps(full)


def test_visibility_holes_land_and_obscured_areas(windows: list[Row]) -> None:
    land_only = _record(visible=mapping(SCENE.intersection(LAND)))
    assert (
        survey.screen(windows, [land_only], STRtree([LAND]))["candidate_fraction"] == 0
    )
    gap = box(-55.07, 54.01, -55.01, 54.04)
    record = _record(visible=mapping(SCENE.difference(gap)))
    result = survey.screen(windows, [record], STRtree([LAND]))
    assert result["candidate_water_km2"] == round(
        phase8gb._area(SEA.difference(gap)) / 1e6, 4
    )


@pytest.mark.parametrize(
    "fields",
    [
        dict(start_utc="2026-02-01T09:59:59.500001Z"),
        dict(end_utc="2026-02-01T10:00:01.265999Z"),
        dict(uncertainty_s=0.5000001),
        dict(start_utc="2026-02-01T09:59:59"),
        dict(uncertainty_s=float("nan")),
        dict(uncertainty_s=-1),
        dict(uncertainty_s=False),
        dict(lineage=["embedded ACQUISITION-3 data"]),
        dict(source="PRODUCT1"),
        dict(source_sha256="incorrect"),
        dict(licence="unknown"),
        dict(permitted=1),
        dict(independent=False),
        dict(visibility_limits=" "),
        dict(lineage=[]),
        dict(footprint=mapping(SEA)),
        dict(visible=mapping(box(-55, 94, -54, 95))),
        dict(visible={"type": "Point", "coordinates": [-55, 54]}),
        dict(visible={"type": "Polygon", "coordinates": []}),
    ],
)
def test_missing_or_inadequate_evidence_cannot_raise_coverage(
    windows: list[Row], fields: Row
) -> None:
    r = survey.screen(windows, [_record(**fields)], STRtree([LAND]))
    assert r["candidate_fraction"] == 0
    assert r["windows_with_candidate_water"] == 0


def test_each_required_field_and_full_window(windows: list[Row]) -> None:
    records = [
        {k: v for k, v in _record().items() if k != removed}
        for removed in survey.public()["required_fields"]
    ]
    r = survey.screen(windows, records, STRtree([LAND]))
    assert r["usable_masks"] == 0
    assert r["candidate_water_km2"] == 0
    # Separate intervals cannot establish continuous visibility across all rows.
    before = _record(end_utc="2026-02-01T10:00:00.300Z", uncertainty_s=0)
    after = _record(start_utc="2026-02-01T10:00:00.400Z", uncertainty_s=0)
    assert (
        survey.screen(windows, [before, after], STRtree([LAND]))["candidate_fraction"]
        == 0
    )


def test_changed_roster_or_shoreline_is_rejected(windows: list[Row]) -> None:
    with pytest.raises(ValueError, match="denominator"):
        survey.screen(windows, [], STRtree([]))
    with pytest.raises(ValueError, match="observations"):
        survey.screen(windows[:-1] + windows[:1], [], STRtree([LAND]))
    windows[0]["first_row_utc"] = "2026-02-01T10:00:00.001Z"
    with pytest.raises(ValueError, match="observations"):
        survey.screen(windows, [], STRtree([LAND]))
