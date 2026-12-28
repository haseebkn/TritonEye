import math
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_shoreline as regional
from agents import navigation_water as water
from agents import phase8f_shore as s
from agents.azimuth_motion import ecef

Array = np.ndarray[Any, Any]


def square(lon: float, lat: float, w: float, h: float) -> tuple[Array, Array]:
    ring = np.array(
        [[lon, lat], [lon + w, lat], [lon + w, lat + h], [lon, lat + h], [lon, lat]]
    )
    return ring[:-1], ring[1:]


@pytest.mark.parametrize("lat", [47.0, 64.0, 78.0, 84.4])
def test_box_contains_every_point_within_the_cap(lat: float) -> None:
    dx, dy = s.box(lat)
    centre = ecef(10, lat)
    for x, y in [(dx, 0), (-dx, 0), (0, dy), (0, -dy)]:
        for t in np.linspace(-1, 1, 41):
            a, b = 10 + (x or t * dx), lat + (y or t * dy)
            assert np.linalg.norm(ecef(a, b) - centre) >= s.CAP_M


@pytest.mark.parametrize("lat", [47.0, 64.0, 78.0, 84.4])
def test_bound_never_exceeds_and_stays_close_to_the_true_distance(lat: float) -> None:
    rng = np.random.default_rng(1)
    for _ in range(40):
        angle, metres = rng.uniform(0, 2 * math.pi), rng.uniform(300, 15000)
        up = metres * math.cos(angle) / 111_300
        side = metres * math.sin(angle) / 111_300 / math.cos(math.radians(lat))
        a, b = square(-20 + side, lat + up, 1e-7, 1e-7)
        true = float(np.linalg.norm(ecef(-20 + side, lat + up) - ecef(-20, lat)))
        inside, bound = s.measure(-20, lat, a, b)
        assert not inside and 0.94 * true < bound <= true


def test_land_distance_and_cap() -> None:
    a, b = square(10, 80, 1, 0.2)
    assert s.measure(10.5, 80.1, a, b) == (True, 0.0)
    inside, bound = s.measure(10.5, 79.99, a, b)
    assert not inside and 1090 < bound < 1120
    assert s.measure(10.5, 79, a, b) == (False, s.CAP_M)


def test_polar_and_antimeridian_limits() -> None:
    for lat in (88.9, float("nan")):
        with pytest.raises(ValueError):
            s.box(lat)


@pytest.mark.skipif(not water._LAND.exists(), reason="local shoreline data")
def test_agrees_with_the_frozen_regional_check() -> None:
    points = [(-52.68, 47.56), (-52.60, 47.56), (-52.0, 47.5), (-55.6, 52.2)]
    land, metres = regional._mask(points)
    for (inside, bound), old, distance in zip(
        s.clearance(points, 500), land, metres, strict=True
    ):
        assert inside == bool(old)
        assert bound == pytest.approx(distance, abs=1)
    with pytest.raises(ValueError, match="antimeridian"):
        s.clearance([(179.9, 70)])
