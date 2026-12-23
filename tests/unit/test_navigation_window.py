"""Simulate one native geolocation grid. No measurement or network dependencies."""

import json
from datetime import datetime, timedelta
from typing import Any

import pytest

from agents import navigation_window as planner
from agents.artifacts import digest

_Row = dict[str, Any]
_Inputs = tuple[_Row, _Row, _Row, _Row]


def _scene() -> _Row:
    return {
        "product_name": (
            "S1A_IW_GRDH_1SDV_20200101T000000_20200101T000004_000001_000001_ABCD.SAFE"
        ),
        "polarization": "VV/VH",
        "start_utc": "2020-01-01T00:00:00Z",
        "end_utc": "2020-01-01T00:00:04Z",
        "lon": -55,
        "lat": 50,
        "catalogue_record": {
            "GeoFootprint": {
                "type": "Polygon",
                "coordinates": [
                    [[-56, 49], [-54, 49], [-54, 51], [-56, 51], [-56, 49]]
                ],
            }
        },
    }


def _annotation(scene: _Row) -> _Row:
    start = datetime(2020, 1, 1)
    return {
        "headers": [
            {
                "missionId": "S1A",
                "mode": "IW",
                "productType": "GRD",
                "absoluteOrbitNumber": "1",
                "missionDataTakeId": "1",
                "polarisation": pol,
                "startTime": scene["start_utc"],
                "stopTime": scene["end_utc"],
            }
            for pol in ("VV", "VH")
        ],
        "timing": {
            "productFirstLineUtcTime": scene["start_utc"],
            "productLastLineUtcTime": scene["end_utc"],
            "azimuthTimeInterval": "0.001",
            "numberOfLines": "4001",
            "numberOfSamples": "5000",
        },
        "points": [
            [
                str(line),
                str(pixel),
                str(50 + (line - 1792) * 0.00009),
                str(-55 + (pixel - 2816) * 0.00014),
                (start + timedelta(milliseconds=line)).isoformat(),
            ]
            for line in (0, 1024, 2048, 3072)
            for pixel in (1024, 2048, 3072, 4096)
        ],
    }


@pytest.fixture
def sample(monkeypatch: pytest.MonkeyPatch) -> _Inputs:
    candidate = _scene()
    annotation = _annotation(candidate)
    timing = {
        "status": "estimated_from_annotations",
        "extract_sha256": digest(annotation),
        "line": 1792.2,
        "pixel": 2815.6,
    }
    exposure = {
        "known_identity_match": False,
        "proposed_roi_conflict": False,
        "proposed_roi_inside_footprint": True,
        "proposed_roi_radius_m": 5000,
        "separation_guard_m": 10_000,
        "full_scene_intersects_held_out_scene": True,
        "proposed_roi_to_held_out_scene_km_floor": 50,
        "proposed_roi_to_prior_km_floor": {
            k: 60 for k in ("train", "validation", "test", "quarantine", "planned")
        },
    }
    monkeypatch.setattr(planner, "_SCENE", digest(candidate))
    monkeypatch.setattr(planner, "_TIMING", digest(timing))
    monkeypatch.setattr(planner, "EXTRACT", digest(annotation))
    monkeypatch.setattr(planner, "check_exposure", lambda _: exposure)
    return candidate, timing, annotation, exposure


def _plan(record: _Inputs, size: int = 512) -> _Row:
    return planner.plan_window(
        record[0], record[1], record[2], block_width=size, block_height=size
    )


def test_review_is_smaller_than_storage_and_private(sample: _Inputs) -> None:
    plan = _plan(sample)
    assert (plan["center_pixel"], plan["center_line"]) == (2816, 1792)
    assert plan["window"] == [2688, 1664, 256, 256]
    assert plan["read_window"] == [2560, 1536, 512, 512]
    assert plan["tile_indices"] == [[5, 3]]
    assert 1700 < plan["review_bound_m"] < 2000
    assert 3500 < plan["read_bound_m"] < 4000
    report = plan["public"]
    assert report["review_envelope_m"] == report["read_envelope_m"] == 5000
    assert report["minimum_separation_km_floor"] == 50
    assert report["full_scene_intersects_held_out_scene"] is True
    assert report["training_approved"] is False
    text = json.dumps(report)
    assert all(key not in text for key in ("window", "indices", "2816", "1792", "S1A"))


def test_exact_tile_edges_and_xy_order(sample: _Inputs) -> None:
    plan = _plan(sample, 256)
    assert plan["tile_indices"] == [[10, 6], [11, 6], [10, 7], [11, 7]]
    assert plan["public"]["tiles_per_band"] == 4
    assert plan["read_window"] == [2560, 1536, 512, 512]
    rectangular = planner.plan_window(
        sample[0], sample[1], sample[2], block_width=256, block_height=512
    )
    assert rectangular["tile_indices"] == [[10, 3], [11, 3]]


def test_expansion_preserves_crop_and_rechecks_guard(sample: _Inputs) -> None:
    plan = _plan(sample, 1024)
    assert plan["window"] == _plan(sample)["window"]
    assert plan["tile_indices"] == [[2, 1]]
    assert plan["public"]["read_envelope_m"] == 15_000
    assert plan["public"]["review_envelope_m"] == 5000
    assert plan["public"]["minimum_separation_km_floor"] == 40
    sample[3]["proposed_roi_to_held_out_scene_km_floor"] = 20
    assert _plan(sample)["public"]["minimum_separation_km_floor"] == 20
    with pytest.raises(ValueError, match="separation"):
        _plan(sample, 1024)


@pytest.mark.parametrize(
    "role", ["train", "test", "validation", "quarantine", "planned"]
)
def test_expansion_rechecks_every_prior(sample: _Inputs, role: str) -> None:
    sample[3]["proposed_roi_to_prior_km_floor"][role] = 19
    with pytest.raises(ValueError, match="separation"):
        _plan(sample, 1024)


@pytest.mark.parametrize("size", [0, True, 513, 64, 2048, 8192])
def test_rejects_bad_or_excessive_storage(sample: _Inputs, size: int) -> None:
    with pytest.raises(ValueError):
        _plan(sample, size)


@pytest.mark.parametrize("index", [0, 1, 2])
def test_rejects_mutated_record(sample: _Inputs, index: int) -> None:
    sample[index]["unexpected"] = "other"
    with pytest.raises(ValueError, match="Unrecognized"):
        _plan(sample)


@pytest.mark.parametrize("key", ["known_identity_match", "proposed_roi_conflict"])
def test_never_overrides_exposure_check(sample: _Inputs, key: str) -> None:
    sample[3][key] = True
    with pytest.raises(ValueError, match="exposure"):
        _plan(sample)


def test_rejects_changed_aoi(sample: _Inputs, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(planner, "_REGION", "changed")
    with pytest.raises(ValueError, match="Study polygon"):
        _plan(sample)


def test_expanded_read_must_fit_scene(
    sample: _Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    ring = sample[0]["catalogue_record"]["GeoFootprint"]["coordinates"][0]
    ring[1][0] = ring[2][0] = -54.85
    monkeypatch.setattr(planner, "_SCENE", digest(sample[0]))
    assert _plan(sample)["public"]["read_envelope_m"] == 5000
    with pytest.raises(ValueError, match="scene"):
        _plan(sample, 1024)


def test_bounding_uses_intermediate_cells_and_whole_pixels(sample: _Inputs) -> None:
    center = planner._xy(-55, 50)
    annotation = sample[2]
    # The first column centre is supported, its outer half pixel is not.
    with pytest.raises(ValueError, match="annotation grid"):
        planner._extent_m([1024, 100, 256, 256], annotation, center)
    # An internal grid point can be much farther away than all four corners.
    annotation["points"][5][2] = "53"
    assert planner._extent_m([1500, 500, 1024, 1024], annotation, center) > 300_000
