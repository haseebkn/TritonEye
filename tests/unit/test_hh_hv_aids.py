"""Charted aid screen with fixed public coordinates and synthetic boundaries."""

import json
import math

import pytest

from agents import hh_hv_aids as aids


def test_pinned_inventory_and_source_coverage() -> None:
    entries = json.loads(aids.CONFIG.read_bytes())
    assert {r["site"] for r in entries["aids"]} == set(entries["sources"])
    records = aids._inventory()
    assert len({a.id for a in records}) == len(records) == 59
    for aid in records:
        assert 46 <= aid.lat <= 54 and -60 <= aid.lon <= -53
        hit = aids.screen(aid.lon, aid.lat)
        assert hit["nearby"] and hit["id"] == aid.id
        assert hit["distance_m"] == 0.0


@pytest.mark.parametrize(
    ("lat", "lon", "name", "kind", "schedule"),
    [
        (52.3653254, -55.6846176, "NF3", "buoy", "seasonal"),
        (52.3603137, -55.6972766, "NF1", "buoy", "seasonal"),
        (52.3599167, -55.6948333, "NF2", "buoy", "seasonal"),
        (53.7020278, -57.0280833, "LL284.51", "fixed_light", "seasonal"),
        (47.0422778, -55.1586111, "PB10", "buoy", "year_round"),
        (47.5643333, -59.1375, "QG1", "buoy", "seasonal_in_place_year_round"),
        (47.2906667, -53.9847778, "A13", "buoy", "year_round"),
        (47.2978333, -53.9827222, "LL28.2", "fixed_light", "year_round"),
    ],
)
def test_public_markers(
    lat: float, lon: float, name: str, kind: str, schedule: str
) -> None:
    hit = aids.screen(lon, lat)
    assert hit["id"] == name and hit["nearby_ids"] == [name]
    assert hit["kind"] == kind and hit["schedule"] == schedule
    assert "label" not in hit and "keep" not in hit


def test_argentia_terminal_coverage() -> None:
    config = json.loads(aids.CONFIG.read_bytes())
    west, south, east, north = config["sources"]["argentia"]["selection_bbox_wsen"]
    selected = {x["id"] for x in config["aids"] if x["site"] == "argentia"}
    terminal_lon, terminal_lat = -53.9925, 47.2902778
    assert len(selected) == 18
    # +/- 0.037 degrees latitude and 0.054 degrees longitude both exceed
    # four kilometres at this latitude.
    assert west <= terminal_lon - 0.054 and east >= terminal_lon + 0.054
    assert south <= terminal_lat - 0.037 and north >= terminal_lat + 0.037
    markers = aids._inventory()
    assert {
        m.id for m in markers if west <= m.lon <= east and south <= m.lat <= north
    } == selected
    assert {
        m.id for m in markers if aids._distance(terminal_lon, terminal_lat, m) <= 4000
    } == {"A8", "A10", "A11", "A13", "LL28.2", "LL29", "LL30"}


def test_boundary_uses_unrounded_metres() -> None:
    lon = -(55 + 41 / 60 + 49.6 / 3600)
    lat = 52 + 21 / 60 + 37.2 / 3600
    inside = aids.screen(lon, lat + math.degrees(19.999 / 6_371_008.8))
    outside = aids.screen(lon, lat + math.degrees(20.001 / 6_371_008.8))
    assert inside["distance_m"] == 20 and inside["nearby"] is True
    assert outside["distance_m"] is outside["id"] is None
    assert outside["nearby"] is False and not outside["nearby_ids"]


def test_competing_markers_preserved() -> None:
    # Great Burin Harbour PU3 and PU4 are only about thirteen metres apart.
    hit = aids.screen(-(55 + 9 / 60 + 52.3 / 3600), 47 + 10.1 / 3600)
    assert hit["nearby_ids"] == ["PU3", "PU4"]


@pytest.mark.parametrize(
    ("lon", "lat"), [(math.nan, 52), (-55, math.inf), (181, 50), (-50, -94), (True, 50)]
)
def test_invalid_position(lon: float, lat: float) -> None:
    with pytest.raises(ValueError):
        aids.screen(lon, lat)


def test_unexpected_inventory_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(aids, "read_metadata", lambda path: b"{}")
    with pytest.raises(ValueError, match="inventory"):
        aids._inventory.__wrapped__()
