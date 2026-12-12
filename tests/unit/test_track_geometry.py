"""Offline checks for metadata screening on the NL study area."""

import copy
import json
import math
from pathlib import Path
from typing import Any

import pytest

from agents.track_geometry import (
    boundary_distance_m,
    covers,
    distance_m,
    validate_geometry,
)

SHELL = [[-54, 47], [-52, 47], [-52, 49], [-54, 49], [-54, 47]]
HOLE = [[-53, 48], [-52.5, 48], [-52.5, 48.5], [-53, 48.5], [-53, 48]]
WEST = [[-56, 47], [-55, 47], [-55, 48], [-56, 47]]


def polygon(*rings: Any) -> dict[str, Any]:
    return {"type": "Polygon", "coordinates": list(rings)}


def multi(*parts: Any) -> dict[str, Any]:
    return {"type": "MultiPolygon", "coordinates": list(parts)}


def test_nl_study_area_edges_and_concavity() -> None:
    path = Path(__file__).parents[2] / "configs/aois/newfoundland_labrador.geojson"
    geometry = json.loads(path.read_text())["features"][0]["geometry"]
    validate_geometry(geometry)
    assert covers(geometry, -52.7, 47.56)
    assert covers(geometry, -60, 56)
    assert covers(geometry, -49, 55.75)  # sloping eastern edge
    assert not covers(geometry, -48.99, 55.75)
    assert covers(geometry, -59.5, 50)
    assert not covers(geometry, -60, 49.99)
    assert not covers(geometry, -63, 55)


@pytest.mark.parametrize("reverse", [False, True])
def test_components_hole_and_boundaries(reverse: bool) -> None:
    step = -1 if reverse else 1
    geom = multi([SHELL[::step], HOLE[::step]], [WEST[::step]])
    original = copy.deepcopy(geom)
    assert covers(geom, -55.25, 47.5)
    assert covers(geom, -54, 47)
    assert covers(geom, -53.5, 48)
    assert covers(geom, -53, 48.25)
    assert covers(geom, -52.5, 48.5)
    assert not covers(geom, -52.75, 48.25)
    assert not covers(geom, -54.5, 47)
    assert geom == original


def test_altitude_does_not_change_horizontal_screening_or_bypass_closure() -> None:
    ring = [[x, y, 0] for x, y in SHELL]
    assert covers(polygon(ring), -52.5, 48)
    ring[-1][-1] = 5
    with pytest.raises(ValueError):
        validate_geometry(polygon(ring))


def test_screening_distances_on_a_sphere() -> None:
    assert distance_m(-52, 48, -52, 48) == 0
    assert distance_m(179.999, 0, -179.999, 0) == pytest.approx(222.39, abs=0.01)
    assert distance_m(0, 0, 180, 0) == pytest.approx(20_015_114, abs=1)
    geom = multi([SHELL, HOLE], [WEST])
    assert boundary_distance_m(geom, -53.5, 47) == pytest.approx(0)
    assert boundary_distance_m(geom, -53.5, 46.999) == pytest.approx(111.2, abs=0.01)
    for lon in (-53.001, -52.999):
        assert boundary_distance_m(geom, lon, 48.25) == pytest.approx(
            distance_m(lon, 48.25, -53, 48.25), abs=0.01
        )
    # Clamp projection to the nearest vertex outside both incident segments.
    assert boundary_distance_m(geom, -56.001, 46.999) == pytest.approx(
        distance_m(-56.001, 46.999, -56, 47), abs=0.01
    )


@pytest.mark.parametrize(
    "geometry",
    [
        None,
        {},
        {"type": "LineString", "coordinates": SHELL},
        polygon(),
        polygon([]),
        multi([]),
        polygon(SHELL[:-1]),
        polygon([*SHELL[:1], [-52, 47, 0], *SHELL[2:]]),
        polygon([[0, 0], [10**500, 0], [0, 2], [0, 0]]),
        polygon([[0, 0], [1, 1], [2, 2], [0, 0]]),
        polygon([[0, 0], [2, 2], [0, 2], [2, 0], [0, 0]]),
        polygon([[0, 0], [2, 0], [1, 0], [1, 1], [0, 0]]),
        polygon([[179, 1], [-179, 1], [-179, 2], [179, 1]]),
        polygon(SHELL, WEST),
        polygon(SHELL, [[-55, 48], [-53, 48], [-53, 47.5], [-55, 48]]),
        polygon(
            SHELL, HOLE, [[-52.9, 48.1], [-52.6, 48.1], [-52.8, 48.3], [-52.9, 48.1]]
        ),
        multi([SHELL], [HOLE]),
        multi([SHELL], [[[-53, 48], [-51, 48], [-51, 49], [-53, 48]]]),
    ],
)
def test_rejects_bad_topology_or_structure(geometry: Any) -> None:
    with pytest.raises(ValueError):
        validate_geometry(geometry)
    with pytest.raises(ValueError):
        covers(geometry, -53, 48)
    with pytest.raises(ValueError):
        boundary_distance_m(geometry, -53, 48)


@pytest.mark.parametrize("bad", [True, "48", None, math.nan, math.inf, -91, 181])
def test_rejects_invalid_points_before_or_after_valid_query(bad: Any) -> None:
    geometry = polygon(copy.deepcopy(SHELL))
    assert covers(geometry, -53.5, 48)
    with pytest.raises(ValueError):
        covers(geometry, -53.5, bad)
    with pytest.raises(ValueError):
        distance_m(-53, 48, -53.5, bad)
    geometry["coordinates"][0][1][1] = bad
    with pytest.raises(ValueError):
        validate_geometry(geometry)
