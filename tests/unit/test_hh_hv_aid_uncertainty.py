"""Offline uncertainty checks for charted HH/HV markers."""

from __future__ import annotations

import copy
import math

import pytest

from agents import hh_hv_aid_uncertainty as advisory
from agents import hh_hv_aids as aids


def _north(name: str, metres: float) -> tuple[float, float]:
    marker = next(a for a in aids._inventory() if a.id == name)
    return marker.lon, marker.lat + math.degrees(metres / 6_371_008.8)


def test_all_charted_entries_preserve_frozen_screen() -> None:
    markers = aids._inventory()
    assert len(markers) == 59
    for marker in markers:
        original = aids.screen(marker.lon, marker.lat)
        result = advisory.screen(marker.lon, marker.lat)
        assert result["nearby"] is True and result["advisory"] is False
        assert result["status"] == "within_20m"
        for field in ("id", "kind", "schedule", "distance_m"):
            assert result[field] == original[field]
        assert [m["id"] for m in result["matches"] if m["within_20m"]] == original[
            "nearby_ids"
        ]


def test_a10_at_31m_is_advisory_without_identity_or_route_change() -> None:
    point = _north("A10", 31.0)
    assert not aids.screen(*point)["nearby"]
    result = advisory.screen(*point)
    assert result["status"] == "advisory" and result["advisory"] is True
    assert result["nearby"] is False
    assert result["id"] == "A10" and result["distance_m"] == 31.0
    assert result["schedule"] == "year_round" and result["kind"] == "buoy"
    assert result["matches"][0]["minimum_distance_m"] == 1.0
    assert not {"label", "keep", "route", "operational_alert"}.intersection(result)
    assert not advisory.policy()["historical_position_verified"]
    assert advisory.policy()["advisory_only"]
    assert advisory.screen(*point, buoy_swing_m=0)["status"] == "none"


@pytest.mark.parametrize(
    ("name", "radius"), [("LL28.2", 30.0), ("A10", 50.0), ("NF2", 50.0)]
)
def test_outer_radii_use_unrounded_distances(name: str, radius: float) -> None:
    inside = advisory.screen(*_north(name, radius - 0.001))
    outside = advisory.screen(*_north(name, radius + 0.001))
    assert inside["distance_m"] == radius and inside["status"] == "advisory"
    assert inside["matches"][0]["radius_m"] == radius
    assert outside["status"] == "none" and outside["id"] is None
    assert outside["distance_m"] is None and outside["matches"] == []


def test_geolocation_and_mooring_offsets_are_separate() -> None:
    buoy, light = _north("NF1", 26), _north("LL28.2", 26)
    for point in (buoy, light):
        assert not advisory.screen(*point, geolocation_m=0, buoy_swing_m=0)["advisory"]
        assert advisory.screen(*point, geolocation_m=7, buoy_swing_m=0)["advisory"]
    assert advisory.screen(*buoy, geolocation_m=0)["schedule"] == "seasonal"
    assert not advisory.screen(*light, geolocation_m=0, buoy_swing_m=200)["advisory"]


def test_competing_markers_do_not_override_a_frozen_hit() -> None:
    result = advisory.screen(*_north("PU3", 14))
    assert result["status"] == "within_20m"
    assert [(m["id"], m["within_20m"]) for m in result["matches"]] == [
        ("PU3", True),
        ("PU4", False),
    ]


@pytest.mark.parametrize("value", [True, -0.001, math.nan, math.inf])
def test_invalid_uncertainties_rejected_even_for_empty_windows(value: float) -> None:
    with pytest.raises(ValueError, match="uncertainty"):
        advisory.assess([], [], geolocation_m=value)
    with pytest.raises(ValueError, match="uncertainty"):
        advisory.screen(-53, 47, buoy_swing_m=value)


@pytest.mark.parametrize("point", [(180.1, 47), (-53, math.nan), (-53, False)])
def test_invalid_point_rejected(point: tuple[float, float]) -> None:
    with pytest.raises(ValueError):
        advisory.screen(*point)


def test_sidecar_is_lossless_and_includes_withheld_and_fixed_rows() -> None:
    points = [
        _north("A10", 31),
        _north("LL28.2", 28),
        _north("NF3", 8),
        _north("PU3", 14),
        (-53, 47),
    ]
    routes = [
        "open_review",
        "withheld",
        "navigation_aid",
        "fixed_infrastructure",
        "harbour_review",
    ]
    peaks = [
        {"route": route, "aid": aids.screen(*point)}
        for point, route in zip(points, routes, strict=True)
    ]
    original = copy.deepcopy(peaks)
    result = advisory.assess(peaks, iter(points))
    assert peaks == original
    assert result["advisory_indices"] == [0, 1]
    assert [r["route"] for r in result["checks"]] == routes
    assert [r["source_index"] for r in result["checks"]] == list(range(5))
    assert result["summary"] == {
        "candidates": 5,
        "within_20m": 2,
        "advisory": 2,
        "advisory_by_route": {"open_review": 1, "withheld": 1},
        "advisory_by_kind": {"buoy": 1, "fixed_light": 1},
        "multiple_markers": 1,
        "no_match": 1,
    }


def test_changed_provenance_or_misaligned_lengths_are_rejected() -> None:
    point = _north("A10", 0)
    peak = {"route": "navigation_aid", "aid": aids.screen(*point)}
    with pytest.raises(ValueError, match="frozen"):
        advisory.assess([peak], [_north("A10", 2)])
    with pytest.raises(ValueError, match="route"):
        advisory.assess([{**peak, "route": "harbour_review"}], [point])
    with pytest.raises(ValueError):
        advisory.assess([peak], [])
    with pytest.raises(ValueError):
        advisory.assess([], [point])


def test_window_uses_native_unshifted_column_and_row(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    point = _north("A10", 31)

    def locate(xml: bytes, row: int, col: int) -> tuple[float, float]:
        assert (xml, row, col) == (b"annotation", 2114, 1124)
        return point

    monkeypatch.setattr(advisory.coast, "locate", locate)
    peak = {
        "peak_pixel_xy": [124, 114],
        "route": "open_review",
        "aid": aids.screen(*point),
    }
    result = advisory.for_window([peak], b"annotation", 1000, 2000)
    assert result == advisory.assess([peak], [point])
    with pytest.raises(ValueError, match="origin"):
        advisory.for_window([peak], b"annotation", -1, 1)
    with pytest.raises(ValueError, match="support"):
        advisory.for_window([{**peak, "peak_pixel_xy": [29, 114]}], b"", 0, 0)
