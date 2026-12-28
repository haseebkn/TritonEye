"""Lower-bound distance from a ship to the mapped shoreline, anywhere below 89 N.

The regional HH/HV screen stops at the Newfoundland and Labrador boundary, and
its fixed 0.02 degree box covers less than its 500 m cap above about 77 N. Here
the box is computed from the cap and the latitude, so it always contains every
point within the cap. Uses the same pinned OSM land polygons.
"""

import hashlib
import math
import mmap
import struct
from typing import Any

import numpy as np

from agents import navigation_water as water
from agents.hh_hv_shoreline import _edges
from agents.public_cache import read_metadata

Point = tuple[float, float]
Array = np.ndarray[Any, Any]
CAP_M = 20_000.0
# Below both WGS84 radii of curvature at every latitude.
_RADIUS_M = 6_300_000.0


def box(lat: float, cap: float = CAP_M) -> tuple[float, float]:
    """Half-width in degrees of longitude and latitude that contains the cap."""
    dy = math.degrees(cap / _RADIUS_M) * 1.0001
    top = abs(lat) + dy
    if not (math.isfinite(lat) and cap > 0 and top < 89):
        raise ValueError("Latitude outside the shoreline check")
    return dy / math.cos(math.radians(top)), dy


def measure(
    lon: float, lat: float, a: Array, b: Array, cap: float = CAP_M
) -> tuple[bool, float]:
    """Odd-even fill of all rings, then a clearance lower bound in metres.

    Inside the box each haversine term is at least its planar value with the
    smallest cosine and the sin(t)/t factor at the largest angle, so the scaled
    planar distance cannot exceed the true one.
    """
    x, y = a.T
    u, v = b.T
    across = (y > lat) != (v > lat)
    intercept = x[across] + (lat - y[across]) * (u[across] - x[across]) / (
        v[across] - y[across]
    )
    if np.count_nonzero(intercept > lon) % 2:
        return True, 0.0
    dx, dy = box(lat, cap)
    near = (
        (np.minimum(y, v) <= lat + dy)
        & (np.maximum(y, v) >= lat - dy)
        & (np.minimum(x, u) <= lon + dx)
        & (np.maximum(x, u) >= lon - dx)
    )
    if not near.any():
        return False, cap
    half = math.radians(max(dx, dy)) / 2
    scale = (
        math.radians(_RADIUS_M)
        * (1 - half**2 / 6)
        * np.array([math.cos(math.radians(abs(lat) + dy)), 1.0])
    )
    origin = (a[near] - (lon, lat)) * scale
    vec = (b[near] - a[near]) * scale
    denom = (vec * vec).sum(axis=1)
    t = np.divide(
        -(origin * vec).sum(axis=1), denom, out=np.zeros_like(denom), where=denom > 0
    )
    nearest = origin + np.clip(t, 0, 1)[:, None] * vec
    return False, min(cap, float(np.sqrt((nearest**2).sum(axis=1).min())))


def clearance(points: list[Point], cap: float = CAP_M) -> list[tuple[bool, float]]:
    """Read the pinned land polygons once and check every point against them."""
    land, prj = water._LAND, water._LAND.with_suffix(".prj")
    if (
        land.resolve() != land
        or prj.resolve() != prj
        or hashlib.sha256(read_metadata(prj)).hexdigest() != water._PRJ_SHA
    ):
        raise ValueError("Unexpected shoreline path or CRS")
    boxes = [(lon, lat, *box(lat, cap)) for lon, lat in points]
    if any(abs(lon) + dx >= 180 for lon, _, dx, _ in boxes):
        raise ValueError("Shoreline check cannot cross the antimeridian")
    result = [(False, cap)] * len(points)
    with (
        land.open("rb") as stream,
        mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        if hashlib.sha256(data).hexdigest() != water._LAND_SHA:
            raise ValueError("Unverified land polygons")
        pos = 100
        for expected in range(1, water._POLYGONS + 1):
            index, words = struct.unpack_from(">2i", data, pos)
            kind, w, s, e, n, parts, count = struct.unpack_from("<i4d2i", data, pos + 8)
            start = pos + 52
            pos += 8 + 2 * words
            if (
                index != expected
                or kind != 5
                or 2 * words != 44 + 4 * parts + 16 * count
                or not count >= 4 * parts > 0
            ):
                raise ValueError("Malformed land polygon")
            edges = None
            for i, (lon, lat, dx, dy) in enumerate(boxes):
                if (
                    result[i][0]
                    or not s - dy <= lat <= n + dy
                    or not w - dx <= lon <= e + dx
                ):
                    continue
                edges = edges or _edges(data, start, parts, count)
                inside, metres = measure(lon, lat, *edges, cap)
                result[i] = inside, min(result[i][1], metres)
        if pos != len(data):
            raise ValueError("Incomplete land survey")
    return result
