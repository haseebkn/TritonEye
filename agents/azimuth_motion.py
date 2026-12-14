"""Predict the native SAR azimuth shift without using radar amplitudes.

Use differential zero-Doppler time in an Earth-fixed frame. The moving point
and a stationary reference share the same track position at the navigation
epoch. Neither the peak nor a fitted radar offset enters this calculation.
"""

import math
from datetime import timedelta
from typing import Any

import numpy as np

from agents.navigation_timing import _blend, _time

Row = dict[str, Any]
Vector = np.ndarray[Any, np.dtype[np.float64]]
_C = 299792458.0
_WINDOWS = (2, 5, 10)


def ecef(lon: float, lat: float, height: float = 0.0) -> Vector:
    """WGS84 ellipsoidal coordinates in metres."""
    if not (-180 <= lon <= 180 and -90 <= lat <= 90 and math.isfinite(height)):
        raise ValueError("Invalid geodetic coordinates")
    lam, phi = map(math.radians, (lon, lat))
    f = 1 / 298.257223563
    e2 = f * (2 - f)
    n = 6378137.0 / math.sqrt(1 - e2 * math.sin(phi) ** 2)
    r = (n + height) * math.cos(phi)
    return np.array(
        [r * math.cos(lam), r * math.sin(lam), (n * (1 - e2) + height) * math.sin(phi)]
    )


def _horizontal_velocity(
    fixes: list[Row], timing: Row, seconds: int, up: Vector
) -> Vector:
    """Fit a local tangent velocity to consecutive, single-source fixes."""
    t = _time(timing["estimated_utc"])
    start = t.replace(microsecond=0) - timedelta(seconds=seconds)
    by_time = {_time(p["time"]): p for p in fixes}
    if len(by_time) != len(fixes):
        raise ValueError("Duplicate navigation timestamp")
    times = [
        start + timedelta(seconds=i)
        for i in range(2 * seconds + 1 + bool(t.microsecond))
    ]
    if any(d not in by_time or by_time[d]["flag"] != "1" for d in times):
        raise ValueError("Missing direct single-source navigation")
    track = np.asarray([ecef(by_time[d]["lon"], by_time[d]["lat"]) for d in times])
    if np.any(np.linalg.norm(np.diff(track, axis=0), axis=1) > 15):
        raise ValueError("Implausible motion between fixes")
    # A least-squares slope on the whole bracket estimates velocity at
    # the half-second, which can bias every window during acceleration.
    # Interpolate onto t-w, ..., t+w. For constant acceleration each
    # sample then has the same position bias, which cancels in the slope.
    if t.microsecond:
        track = track[:-1] + np.diff(track, axis=0) * (t.microsecond / 1e6)
    dt = np.arange(-seconds, seconds + 1)
    v: Vector = dt @ (track - track.mean(axis=0)) / (dt @ dt)
    return v - up * float(v @ up)


def _interpolate(states: Vector, t: float) -> tuple[Vector, Vector]:
    """Cubic Hermite position and its analytic derivative, no extrapolation."""
    i = int(np.searchsorted(states[:, 0], t, side="right")) - 1
    if i < 0 or t > states[-1, 0]:
        raise ValueError("Outside orbit bracket")
    i = min(i, len(states) - 2)
    a, b = states[i : i + 2]
    h = b[0] - a[0]
    u = (t - a[0]) / h
    p0, p1 = a[1:4], b[1:4]
    v0, v1 = a[4:], b[4:]
    d = p1 - p0
    c2 = 3 * d - h * (2 * v0 + v1)
    c3 = h * (v0 + v1) - 2 * d
    return p0 + u * (h * v0 + u * (c2 + u * c3)), v0 + u * (2 * c2 + 3 * u * c3) / h


def _closest(states: Vector, point: Vector, velocity: Vector) -> float:
    """Solve (S-P) dot (S'-P') = 0 for the time of closest approach."""

    def derivative(dt: float) -> float:
        sat, sv = _interpolate(states, dt)
        return float((sat - point - velocity * dt) @ (sv - velocity))

    lo, hi = -1.0, 1.0
    if not derivative(lo) < 0 < derivative(hi):
        raise ValueError("Zero-Doppler time is not bracketed")
    for _ in range(42):
        mid = (lo + hi) / 2
        if derivative(mid) > 0:
            hi = mid
        else:
            lo = mid
    return (lo + hi) / 2


_MSM123_CELL = tuple((y, x) for y in (10010, 12012) for x in (20512, 21794))
Cell = tuple[tuple[int, int], ...]


def _geometry(
    orbit: Row, timing: Row, cell: Cell = _MSM123_CELL
) -> tuple[float, float, float]:
    pts = orbit["points"]
    if len(cell) != 4 or tuple((p[0], p[1]) for p in pts) != cell:
        raise ValueError("Unexpected range grid")
    (top, left), _, _, (bottom, right) = cell
    if bottom <= top or right <= left or cell[1:3] != ((top, right), (bottom, left)):
        raise ValueError("Unordered range grid")
    u = (timing["pixel"] - left) / (right - left)
    v = (timing["line"] - top) / (bottom - top)
    if not (0 <= u <= 1 and 0 <= v <= 1):
        raise ValueError("Position outside motion grid")
    delay, incidence, height = (_blend([p[i] for p in pts], u, v) for i in (2, 3, 4))
    return delay * _C / 2, incidence, height


def predict(orbit: Row, timing: Row, annotation: Row, fixes: list[Row]) -> Row:
    """Frozen primary velocity half-window 5 s, with 2 s and 10 s sensitivity."""
    return predict_cell(
        orbit, timing, annotation, fixes, cell=_MSM123_CELL, direction="Ascending"
    )


def predict_cell(
    orbit: Row,
    timing: Row,
    annotation: Row,
    fixes: list[Row],
    *,
    cell: Cell,
    direction: str,
) -> Row:
    """Use the declared local cell and pass, with increasing row time on both passes."""
    t = _time(timing["estimated_utc"])
    dt = float(annotation["timing"]["azimuthTimeInterval"])
    spacing = float(annotation["timing"]["azimuthPixelSpacing"])
    states = np.array(
        [[(_time(r[0]) - t).total_seconds(), *r[1:]] for r in orbit["orbits"]],
        dtype=float,
    )
    if (
        states.shape != (4, 7)
        or not np.all(np.isfinite(states))
        or np.any(np.abs(np.diff(states[:, 0]) - 10) > 0.001)
        or not 0.001 < dt < 0.002
        or spacing != 10
        or direction not in ("Ascending", "Descending")
        or orbit["pass"] != direction
        or not np.all(states[:, 6] * (1 if direction == "Ascending" else -1) > 0)
    ):
        raise ValueError("Unexpected state vector sampling or image geometry")
    slant, angle, h = _geometry(orbit, timing, cell)
    lon, lat = timing["lon"], timing["lat"]
    point = ecef(lon, lat, h)
    up = ecef(lon, lat, 1) - ecef(lon, lat)
    up /= np.linalg.norm(up)
    sat, sv = _interpolate(states, 0)
    rng = float(np.linalg.norm(point - sat))
    away = (point - sat) / rng
    incidence = math.degrees(math.acos(float(-up @ away)))
    speed = float(np.linalg.norm(sv))
    baseline = _closest(states, point, np.zeros(3))
    if not (
        7000 < speed < 8000
        and 750000 < rng < 1100000
        and abs(rng - slant) < 250
        and abs(incidence - angle) < 0.1
        and abs(baseline) < 0.01
    ):
        raise ValueError("Orbit and annotation geometry disagree")
    models = []
    for seconds in _WINDOWS:
        v = _horizontal_velocity(fixes, timing, seconds, up)
        rate = float(away @ v)
        shift = _closest(states, point, v) - baseline
        models.append(
            {
                "velocity_half_window_s": seconds,
                "speed_m_s": round(float(np.linalg.norm(v)), 4),
                "receding_m_s": round(rate, 4),
                "shift_ms": round(shift * 1000, 4),
                "shift_rows": round(shift / dt, 5),
                "shift_m": round(shift / dt * spacing, 2),
                # Convert first-order time to ground rows, not spacecraft travel.
                "straight_path_check_m": round(
                    -slant * rate / speed**2 * spacing / dt, 2
                ),
            }
        )
    return {
        "slant_range_m": round(slant, 1),
        "orbit_speed_m_s": round(speed, 2),
        "range_difference_m": round(rng - slant, 2),
        "incidence_deg": round(angle, 3),
        "stationary_clock_offset_ms": round(baseline * 1000, 4),
        "primary_half_window_s": 5,
        "models": models,
    }


def compare(
    prediction: Row,
    actual_xy: tuple[float, float],
    reference_xy: tuple[float, float],
    spacing: float,
) -> Row:
    """Subtract the predicted shift along increasing native row only."""
    dx, dy = (a - b for a, b in zip(actual_xy, reference_xy, strict=True))
    if not all(math.isfinite(x) for x in (dx, dy, spacing)) or spacing <= 0:
        raise ValueError("Invalid measured coordinates")
    after = {
        str(m["velocity_half_window_s"]): round(
            math.hypot(dx, dy - m["shift_rows"]) * spacing, 1
        )
        for m in prediction["models"]
    }
    before = round(math.hypot(dx, dy) * spacing, 1)
    main = after[str(prediction["primary_half_window_s"])]
    return {
        "uncorrected_m": before,
        "compensated_m": main,
        "change_m": round(main - before, 1),
        "sensitivity_m": after,
    }
