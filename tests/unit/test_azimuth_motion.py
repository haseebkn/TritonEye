"""Analytic tests with synthetic ECEF orbits, no private files."""

import math
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest

from agents import azimuth_motion as m

T = datetime(2024, 1, 1, tzinfo=UTC)


def linear() -> m.Vector:
    return np.array(
        [[t, 7500 * t, 900000, 0, 7500, 0, 0] for t in (-15, -5, 5, 15)], dtype=float
    )


@pytest.mark.parametrize("v", [-7.0, 0, 7.0])
def test_straight_orbit_closed_form(v: float) -> None:
    result = m._closest(linear(), np.zeros(3), np.array([0, -v, 0]))
    assert result == pytest.approx(-900000 * v / (7500**2 + v**2), abs=1e-10)
    assert m._closest(linear(), np.zeros(3), np.array([v, 0, 0])) == pytest.approx(
        0, abs=1e-10
    )


def test_cubic_and_no_extrapolation() -> None:
    states = np.array(
        [[t, t**3, t**2, t, 3 * t * t, 2 * t, 1] for t in range(4)], dtype=float
    )
    for t in (0, 1.5, 2.75, 3):
        pos, vel = m._interpolate(states, t)
        np.testing.assert_allclose(pos, [t**3, t**2, t])
        np.testing.assert_allclose(vel, [3 * t * t, 2 * t, 1])
    for t in (-1, 3.01):
        with pytest.raises(ValueError, match="bracket"):
            m._interpolate(states, t)
    with pytest.raises(ValueError, match="bracket"):
        m._closest(linear(), np.array([1e6, 0, 0]), np.zeros(3))


def scene() -> tuple[m.Row, m.Row, m.Row, list[m.Row]]:
    altitude, across = 720000, 540000
    s = m.ecef(0, 0)
    orbit = {
        "pass": "Ascending",
        "orbits": [
            [
                (T + timedelta(seconds=t)).isoformat(),
                s[0] + altitude,
                -across,
                7500 * t,
                0,
                0,
                7500,
            ]
            for t in (-15, -5, 5, 15)
        ],
        "points": [
            [r, c, 2 * 900000 / 299792458, math.degrees(math.acos(0.8)), 0]
            for r in (10010, 12012)
            for c in (20512, 21794)
        ],
    }
    timing = {
        "lon": 0,
        "lat": 0,
        "estimated_utc": T.isoformat(),
        "pixel": 21000,
        "line": 11000,
    }
    annotation = {"timing": {"azimuthTimeInterval": 0.0015, "azimuthPixelSpacing": 10}}
    fixes = [
        {
            "time": (T + timedelta(seconds=t)).isoformat(),
            "flag": "1",
            "lon": math.degrees(t * 5 / 6378137),
            "lat": 0,
        }
        for t in range(-10, 11)
    ]
    return orbit, timing, annotation, fixes


def test_predict_uses_only_external_geometry_and_fixes() -> None:
    orb, t, a, fixes = scene()
    result = m.predict(orb, t, a, fixes)
    assert result["slant_range_m"] == 900000
    assert result["stationary_clock_offset_ms"] == 0
    for model in result["models"]:
        assert model["speed_m_s"] == 5 and model["receding_m_s"] == 3
        assert model["shift_ms"] == pytest.approx(-48, abs=0.001)
        assert model["shift_rows"] == pytest.approx(-32, abs=0.001)
        assert model["straight_path_check_m"] == -320
    residual = m.compare(result, (3, -32), (0, 0), 10)
    assert residual["compensated_m"] == 30
    assert residual["change_m"] < 0
    assert m.compare(result, (3, 32), (0, 0), 10)["change_m"] > 0


@pytest.mark.parametrize("fraction", [0.05, 0.5, 0.95])
def test_velocity_at_fractional_epoch_under_constant_acceleration(
    fraction: float,
) -> None:
    t = {"estimated_utc": (T + timedelta(seconds=fraction)).isoformat()}
    fixes = [
        {
            "time": (T + timedelta(seconds=i)).isoformat(),
            "flag": "1",
            "lon": math.degrees((5 * i + 0.2 * i**2) / 6378137),
            "lat": 0,
        }
        for i in range(-10, 12)
    ]
    for window in (2, 5, 10):
        vel = m._horizontal_velocity(fixes, t, window, np.array([1, 0, 0]))
        assert vel[1] == pytest.approx(5 + 0.4 * fraction, abs=1e-8)
    with pytest.raises(ValueError, match="Missing direct"):
        m._horizontal_velocity(fixes[:-1], t, 10, np.array([1, 0, 0]))


@pytest.mark.parametrize(
    "error",
    [
        "missing",
        "flag",
        "jump",
        "duplicate",
        "pass",
        "height",
        "bad_grid",
        "cadence",
        "invalid_time",
    ],
)
def test_predict_abstains(error: str) -> None:
    orbit, t, a, f = scene()
    if error == "missing":
        f.pop()
    elif error == "flag":
        f[10]["flag"] = "INTERP"
    elif error == "jump":
        f[5]["lon"] = 1.0
    elif error == "duplicate":
        f.append(f[0])
    elif error == "pass":
        orbit["pass"] = "Descending"
    elif error == "height":
        for p in orbit["points"]:
            p[4] = 3000
    elif error == "bad_grid":
        t["pixel"] = 100000
    elif error == "cadence":
        orbit["orbits"][0][0] = T.isoformat()
    elif error == "invalid_time":
        a["timing"]["azimuthTimeInterval"] = float("nan")
    with pytest.raises(ValueError):
        m.predict(orbit, t, a, f)


def test_nonfinite_inputs() -> None:
    with pytest.raises(ValueError):
        m.ecef(0, float("nan"))
    with pytest.raises(ValueError):
        m.compare({}, (0, 0), (0, 0), float("inf"))
