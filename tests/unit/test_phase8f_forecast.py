import hashlib
import math
import struct
from pathlib import Path

import numpy as np
import pytest

from agents import phase8f_forecast as f
from agents import phase8f_geoid as geoid
from agents.azimuth_motion import ecef
from agents.m184_motion import _document
from agents.navigation_timing import _inverse
from tests.unit.phase8f_data import DT, Row, Scene


def _run(scene: Scene, fixes: list[Row], sea_level: float = 0.0) -> Row:
    hh, hv = (scene.xml(b)[0].encode() for b in f.BANDS)
    return f.forecast(scene.hit(), fixes, (hh, hv), sea_level)


@pytest.mark.parametrize("lat", [64.0, 75.0, 84.0])
@pytest.mark.parametrize("heading,name", [(200, "Descending"), (-20, "Ascending")])
def test_stationary_ship_is_placed_within_two_metres(
    lat: float, heading: float, name: str
) -> None:
    scene = Scene(-20, lat, heading, 12001, 2000)
    line, pixel = 5140.0, 6890.0
    p = scene.ground(line, pixel)
    result = _run(scene, scene.fixes(p, np.zeros(3), line * DT))
    assert result["pass"] == name
    assert math.dist(result["target"], (pixel, line)) < 0.2
    assert result["speed_m_s"] < 1e-3


@pytest.mark.parametrize("heading", [200, -20])
@pytest.mark.parametrize("course", [0, 90, 215])
def test_moving_ship_matches_independent_zero_doppler(
    heading: float, course: float
) -> None:
    scene = Scene(12, 80, heading, 12001, 2000)
    p = scene.ground(6200, 5100)
    lam = math.radians(12)
    east = np.array([-math.sin(lam), math.cos(lam), 0])
    up = ecef(12, 80, 1) - ecef(12, 80)
    north = np.cross(up, east)
    velocity = 6 * (
        math.cos(math.radians(course)) * north + math.sin(math.radians(course)) * east
    )
    epoch = 6200 * DT
    line, pixel = scene.seen(p, velocity, epoch)
    result = _run(scene, scene.fixes(p, velocity, epoch))
    assert math.dist(result["target"], (pixel, line)) < 0.5
    # The displacement being corrected is far larger than the tolerance.
    assert course == 0 or abs(line - 6200) > 5


def test_degrees_bend_near_the_pole_but_metres_do_not() -> None:
    scene = Scene(-20, 84, 200, 12001, 2000)
    _, doc = _document(scene.xml("HH")[0].encode(), "HH", scene.hit())
    p = scene.ground(5000, 5000)
    lat = math.degrees(math.atan2(p[2], (1 - 0.00669438) * math.hypot(p[0], p[1])))
    lon = math.degrees(math.atan2(p[1], p[0]))
    cell, (u, v) = f.place(doc["points"], (lon, lat))
    assert cell[0] == (4000, 4000)
    assert math.dist((u, v), (0.5, 0.5)) * 2000 < 0.5
    corners = [(float(doc["points"][k][3]), float(doc["points"][k][2])) for k in cell]
    a, b = _inverse(corners, (lon, lat))
    assert math.dist((a, b), (0.5, 0.5)) * 2000 > 5


def test_mountain_heights_in_the_grid_do_not_move_the_ship() -> None:
    line, pixel = 5140.0, 6890.0
    for terrain in (0.0, 550.0):
        scene = Scene(-54, 70.3, 200, 12001, 2000, terrain)
        fixes = scene.fixes(scene.ground(line, pixel), np.zeros(3), line * DT)
        result = _run(scene, fixes)
        assert math.dist(result["target"], (pixel, line)) < 0.3
        # The grid alone would be hundreds of metres out near mountains.
        error = abs(result["grid_pixel_error_m"])
        assert error > 300 if terrain else error < 5


def test_sea_level_moves_the_ship_towards_the_satellite() -> None:
    line, pixel = 5140.0, 6890.0
    scene = Scene(-20, 78, -20, 12001, 2000)
    spot = scene.raised(line, pixel, 45)
    fixes = scene.fixes(spot, np.zeros(3), line * DT)
    result = _run(scene, fixes, 45.0)
    assert math.dist(result["target"], (pixel, line)) < 0.3
    # Height divided by the tangent of a 45 degree incidence angle, roughly.
    assert 35 < (_run(scene, fixes)["target"][0] - pixel) * 10 < 60


def test_geoid_grid(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    body = bytearray(struct.pack(">4d2i", -90, -180, 0.25, 0.25, 721, 1440))
    rows, cols = np.mgrid[0:721, 0:1440]
    body += (rows * 0.1 - 40 + cols * 0.01).astype(">f4").tobytes()
    path = tmp_path / "grid.gtx"
    path.write_bytes(body)
    with pytest.raises(ValueError, match="Unverified"):
        geoid.undulation(path, [(0, 0)])
    monkeypatch.setattr(geoid, "SHA256", hashlib.sha256(body).hexdigest())
    lon, lat = -20.1, 78.33
    (value,) = geoid.undulation(path, [(lon, lat)])
    expected = (lat + 90) * 0.4 - 40 + (lon + 180) * 0.04
    assert value == pytest.approx(expected, abs=1e-4)
    # The grid wraps at the antimeridian.
    (edge,) = geoid.undulation(path, [(179.875, 0)])
    assert edge == pytest.approx(-4 + (14.39 + 0) / 2, abs=1e-3)
    with pytest.raises(ValueError):
        geoid.undulation(path, [(0, 90)])


def test_refuses_outside_grid_and_inconsistent_annotations() -> None:
    scene = Scene(5, 70, 200, 8001, 2000)
    p = scene.ground(4000, 4000)
    fixes = scene.fixes(p, np.zeros(3), 4000 * DT)
    away = [dict(r, lat=r["lat"] + 2) for r in fixes]
    with pytest.raises(ValueError, match="image position"):
        _run(scene, away)
    hh, hv = (scene.xml(b)[0] for b in f.BANDS)
    with pytest.raises(ValueError, match="co-registered"):
        f.forecast(
            scene.hit(),
            fixes,
            (hh.encode(), hv.replace("<latitude>7", "<latitude>6", 1).encode()),
            0.0,
        )
    turned = [x.replace("Descending", "Ascending").encode() for x in (hh, hv)]
    with pytest.raises(ValueError, match="image geometry"):
        f.forecast(scene.hit(), fixes, (turned[0], turned[1]), 0.0)
    shifted = [x.replace("<sr0>", "<sr0>1", 1).encode() for x in (hh, hv)]
    with pytest.raises(ValueError, match="annotation grid"):
        f.forecast(scene.hit(), fixes, (shifted[0], shifted[1]), 0.0)
    gap = [dict(r, flag="2") if i == 14 else r for i, r in enumerate(fixes)]
    with pytest.raises(ValueError, match="single-source"):
        _run(scene, gap)
