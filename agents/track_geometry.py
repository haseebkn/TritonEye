"""Regional WGS84 metadata screening without a GIS runtime.

Use bare GeoJSON polygons in longitude/latitude order. This conservative subset
excludes uncut antimeridian crossings and touching rings or components. Distances
are approximate and intended for preliminary screening only.
"""

import math
from functools import lru_cache
from itertools import combinations, pairwise
from typing import Any

_Point = tuple[float, float]
_Ring = tuple[_Point, ...]
_Polygon = tuple[_Ring, ...]
_Geometry = tuple[_Polygon, ...]
_RADIUS_M = 6_371_008.8
_EPS = 1e-12  # degrees, for roundoff on a boundary


def _array(value: Any) -> list[Any] | tuple[Any, ...]:
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("Expected a nonempty coordinate array")
    return value


def _point(value: Any) -> _Point:
    p = _array(value)
    if len(p) not in (2, 3) or any(
        type(v) is not int and (type(v) is not float or not math.isfinite(v)) for v in p
    ):
        raise ValueError("Expected finite numeric coordinates")
    if not (-180 <= p[0] <= 180 and -90 <= p[1] <= 90):
        raise ValueError("Coordinates outside WGS84 bounds")
    return p[0], p[1]


def _ring(value: Any) -> _Ring:
    positions = _array(value)
    xy = tuple(_point(p) for p in positions)
    if any(len(p) != len(positions[0]) for p in positions) or tuple(
        positions[0]
    ) != tuple(positions[-1]):
        raise ValueError("Inconsistent or unclosed ring coordinates")
    return xy


def _side(a: _Point, b: _Point, p: _Point) -> int:
    dx, dy = b[0] - a[0], b[1] - a[1]
    cross = dx * (p[1] - a[1]) - dy * (p[0] - a[0])
    if abs(cross) <= _EPS * max(abs(dx), abs(dy)):
        return 0
    return 1 if cross > 0 else -1


def _intersect(a: _Point, b: _Point, c: _Point, d: _Point) -> bool:
    for i in (0, 1):
        if max(a[i], b[i]) < min(c[i], d[i]) or max(c[i], d[i]) < min(a[i], b[i]):
            return False
    return _side(a, b, c) * _side(a, b, d) <= 0 and _side(c, d, a) * _side(c, d, b) <= 0


def _location(ring: _Ring, p: _Point) -> int:
    """Return +1 inside, 0 on the boundary, -1 outside by ray crossing."""
    inside = False
    for a, b in pairwise(ring):
        side = _side(a, b, p)
        if side == 0 and all(
            min(a[i], b[i]) - _EPS <= p[i] <= max(a[i], b[i]) + _EPS for i in (0, 1)
        ):
            return 0
        if (a[1] > p[1]) != (b[1] > p[1]) and (side > 0) == (b[1] > a[1]):
            inside = not inside
    return 1 if inside else -1


def _covered(poly: _Polygon, p: _Point) -> bool:
    return _location(poly[0], p) >= 0 and all(
        _location(hole, p) <= 0 for hole in poly[1:]
    )


def _check_ring(ring: _Ring) -> None:
    if len(ring) < 4 or len(set(ring)) != len(ring) - 1:
        raise ValueError("Expected a closed ring with distinct vertices")
    for i, (a, b) in enumerate(pairwise(ring)):
        if math.dist(a, b) <= _EPS:
            raise ValueError("Degenerate footprint edge")
        if abs(b[0] - a[0]) > 180:
            raise ValueError("Split regional footprints at the antimeridian")
        prev = ring[i - 1] if i else ring[-2]
        if _side(prev, a, b) == 0 and any(
            (b[j] - a[j]) * (a[j] - prev[j]) < 0 for j in (0, 1)
        ):
            raise ValueError("Ring doubles back on itself")
        for j in range(i + 2, len(ring) - 1):
            if i == 0 and j == len(ring) - 2:
                continue
            if _intersect(a, b, ring[j], ring[j + 1]):
                raise ValueError("Self-intersecting ring")


@lru_cache(maxsize=128)
def _validate(polygons: _Geometry) -> None:
    # Cache immutable coordinates, so editing an input cannot bypass validation.
    rings = [ring for poly in polygons for ring in poly]
    for ring in rings:
        _check_ring(ring)
    for first, second in combinations(rings, 2):
        if any(
            _intersect(a, b, c, d)
            for a, b in pairwise(first)
            for c, d in pairwise(second)
        ):
            raise ValueError("Intersecting footprint boundaries")
    for shell, *holes in polygons:
        if any(_location(shell, hole[0]) != 1 for hole in holes):
            raise ValueError("Hole outside shell")
        for one, two in combinations(holes, 2):
            if _location(one, two[0]) >= 0 or _location(two, one[0]) >= 0:
                raise ValueError("Nested holes")
    for a, b in combinations(polygons, 2):
        if _covered(a, b[0][0]) or _covered(b, a[0][0]):
            raise ValueError("Overlapping polygons")


def _polygons(geometry: dict[str, Any]) -> _Geometry:
    if not isinstance(geometry, dict) or geometry.get("type") not in (
        "Polygon",
        "MultiPolygon",
    ):
        raise ValueError("Expected Polygon or MultiPolygon")
    coords = _array(geometry.get("coordinates"))
    raw = [coords] if geometry["type"] == "Polygon" else coords
    polygons = tuple(tuple(_ring(ring) for ring in _array(poly)) for poly in raw)
    _validate(polygons)
    return polygons


def validate_geometry(geometry: dict[str, Any]) -> None:
    """Raise ValueError for malformed or unsupported regional footprints."""
    _polygons(geometry)


def covers(geometry: dict[str, Any], lon: float, lat: float) -> bool:
    """Include exterior and hole boundaries, and exclude hole interiors."""
    point = _point((lon, lat))
    return any(_covered(poly, point) for poly in _polygons(geometry))


def distance_m(lon1: float, lat1: float, lon2: float, lat2: float) -> float:
    """Great-circle separation in metres on a mean-radius sphere."""
    _point((lon1, lat1))
    _point((lon2, lat2))
    h = math.sin(math.radians(lat2 - lat1) / 2) ** 2 + (
        math.cos(math.radians(lat1))
        * math.cos(math.radians(lat2))
        * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * _RADIUS_M * math.asin(math.sqrt(min(1.0, h)))


def boundary_distance_m(geometry: dict[str, Any], lon: float, lat: float) -> float:
    """Unsigned local distance to the nearest shell or hole for small buffers."""
    _point((lon, lat))
    sy = math.radians(1) * _RADIUS_M
    sx = sy * math.cos(math.radians(lat))
    best = math.inf
    for poly in _polygons(geometry):
        for ring in poly:
            for a, b in pairwise(ring):
                x, y = (a[0] - lon) * sx, (a[1] - lat) * sy
                dx, dy = (b[0] - a[0]) * sx, (b[1] - a[1]) * sy
                t = -(x * dx + y * dy) / (dx * dx + dy * dy)
                t = max(0.0, min(1.0, t))
                best = min(best, math.hypot(x + t * dx, y + t * dy))
    return best
