"""Plan one native MSM123 review crop without opening a measurement.

The 5 km area constrains what can be reviewed. An oversized TIFF tile needs
its own separation check before decoding. Only the exact crop may leave the
decoder. This metadata check does not verify water, pixels or vessel identity.
"""

import json
import math
from bisect import bisect_right
from itertools import pairwise, product
from typing import Any

from agents.artifacts import digest
from agents.navigation_exposure import _edge_gap, _location, _ring, check_exposure
from agents.navigation_exposure import _xy as _xy
from agents.navigation_timing import EXTRACT, _blend, _validate
from agents.public_cache import read_metadata
from agents.public_navigation import AREA

# Canonical records from the pinned Phase 2 candidate and Phase 3 timing replay.
# This authorization boundary cannot be moved to an alias or a different fix.
_SCENE = "7c45dc6ef6c8fdf33b86965e894c098fa31e231614e6a71cfcbc97124e7fcf6d"
_TIMING = "c90a63f8acabbf261297296fa121d544b62c0ae0dc698f3ea8e9f3ddea1bbc40"
_REGION = "9b7824ea2b84bf5e5182cc93cb47da82ca475fb27448e01813a318c2b54f7178"
_SIZE = 256
_REVIEW_M = 5000
_MAX_READ_M = 20_000
_Row = dict[str, Any]
_Point = tuple[float, float]


def _axis(first: int, size: int, knots: list[int]) -> list[float]:
    # Grid indices refer to pixel centres, so include the outer half pixels.
    lo, hi = first - 0.5, first + size - 0.5
    if lo < knots[0] or hi > knots[-1]:
        raise ValueError("Read extent exceeds local annotation grid")
    return sorted(
        {lo + i for i in range(0, size, 32)}
        | {hi}
        | {float(k) for k in knots if lo < k < hi}
    )


def _extent_m(window: list[int], annotation: _Row, center: _Point) -> int:
    """Upper bound in the same regional projection as check_exposure.

    Split at every grid line and at most every 32 pixels. Bilinear longitude
    and latitude on each rectangle stay between their respective corner
    extrema. In the regional Lambert projection, radius varies monotonically
    with latitude, angle with longitude. Squared distance from the fixed
    centre is convex in radius and increases with absolute angular difference
    here (< pi). Thus one of the four lon/lat bounding-box corners attains
    the maximum over the box, even for a skewed image grid.
    """
    points = annotation["points"]
    cols = [int(p[1]) for p in points[:4]]
    rows = [int(p[0]) for p in points[::4]]
    x, y, width, height = window
    xs, ys = _axis(x, width, cols), _axis(y, height, rows)
    grid: dict[_Point, _Point] = {}
    for col, row in product(xs, ys):
        i = min(bisect_right(cols, col) - 1, 2)
        j = min(bisect_right(rows, row) - 1, 2)
        u = (col - cols[i]) / (cols[i + 1] - cols[i])
        v = (row - rows[j]) / (rows[j + 1] - rows[j])
        cell = [points[j * 4 + i + d] for d in (0, 1, 4, 5)]
        grid[col, row] = (
            _blend([float(p[3]) for p in cell], u, v),
            _blend([float(p[2]) for p in cell], u, v),
        )
    bound = 0.0
    for xx, yy in product(pairwise(xs), pairwise(ys)):
        lon, lat = zip(*(grid[key] for key in product(xx, yy)), strict=True)
        for corner in product((min(lon), max(lon)), (min(lat), max(lat))):
            bound = max(bound, math.dist(center, _xy(*corner)))
    return math.ceil(bound)


def _guard(candidate: _Row, center: _Point, read_m: int) -> tuple[int, bool]:
    region = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    if digest(region) != _REGION:
        raise ValueError("Study polygon differs from Phase 2")
    for geometry in (region, candidate["catalogue_record"]["GeoFootprint"]):
        ring = _ring(geometry)
        if _location(ring, center) != 1 or _edge_gap(center, ring) <= read_m:
            raise ValueError("Read envelope exceeds study area or scene")
    exposure = check_exposure(candidate)
    gaps = exposure["proposed_roi_to_prior_km_floor"]
    if (
        exposure["known_identity_match"] is not False
        or exposure["proposed_roi_conflict"] is not False
        or exposure["proposed_roi_inside_footprint"] is not True
        or exposure["proposed_roi_radius_m"] != _REVIEW_M
        or exposure["separation_guard_m"] != 10_000
        or set(gaps) != {"train", "validation", "test", "quarantine", "planned"}
    ):
        raise ValueError("Unresolved or conflicting exposure evidence")
    # Distances already rounded down from the 5 km circle. For a concentric
    # expansion, subtracting the extra radius preserves a conservative bound.
    distances = [*gaps.values(), exposure["proposed_roi_to_held_out_scene_km_floor"]]
    if any(type(v) is not int for v in distances):
        raise ValueError("Missing protected-region distance")
    remaining = min(distances) - (read_m - _REVIEW_M) // 1000
    if remaining * 1000 <= exposure["separation_guard_m"]:
        raise ValueError("Storage tile violates geographic separation")
    return remaining, exposure["full_scene_intersects_held_out_scene"]


def plan_window(
    candidate: _Row,
    timing: _Row,
    annotation: _Row,
    *,
    block_width: int,
    block_height: int,
) -> _Row:
    """Plan one zero-based crop. Only the nested public dictionary is shareable.

    Windows use [col, row, width, height]. Tile indices use [tile_col, tile_row]
    in row-major order. Pass the actual native TIFF block layout of each band.
    """
    if (
        digest(candidate) != _SCENE
        or digest(timing) != _TIMING
        or digest(annotation) != EXTRACT
        or timing["extract_sha256"] != EXTRACT
        or timing["status"] != "estimated_from_annotations"
    ):
        raise ValueError("Unrecognized scene, timing or annotation record")
    _validate(candidate, annotation)
    if any(
        type(n) is not int or not 16 <= n <= 2048 or n % 16
        for n in (block_width, block_height)
    ):
        raise ValueError("Expected bounded native TIFF tiles")
    col, row = (math.floor(timing[k] + 0.5) for k in ("pixel", "line"))
    x, y = col - _SIZE // 2, row - _SIZE // 2
    window = [x, y, _SIZE, _SIZE]
    left, top = x // block_width, y // block_height
    right = (x + _SIZE - 1) // block_width + 1
    bottom = (y + _SIZE - 1) // block_height + 1
    info = annotation["timing"]
    if (
        min(left, top) < 0
        or right * block_width > int(info["numberOfSamples"])
        or bottom * block_height > int(info["numberOfLines"])
        or (right - left) * (bottom - top) > 4
    ):
        raise ValueError("Expected one to four complete native TIFF tiles")
    read = [
        left * block_width,
        top * block_height,
        (right - left) * block_width,
        (bottom - top) * block_height,
    ]
    center = _xy(candidate["lon"], candidate["lat"])
    review_bound = _extent_m(window, annotation, center)
    read_bound = _extent_m(read, annotation, center)
    if review_bound >= _REVIEW_M or read_bound >= _MAX_READ_M:
        raise ValueError("Review or storage footprint exceeds maximum scope")
    read_m = (read_bound // _REVIEW_M + 1) * _REVIEW_M
    remaining, overlap = _guard(candidate, center, read_m)
    return {
        "center_line": row,
        "center_pixel": col,
        "window": window,
        "read_window": read,
        "tile_indices": [
            [i, j] for j in range(top, bottom) for i in range(left, right)
        ],
        "review_bound_m": review_bound,
        "read_bound_m": read_bound,
        "public": {
            "status": "bounded_metadata_only",
            "review_size_pixels": _SIZE,
            "block_width": block_width,
            "block_height": block_height,
            "tiles_per_band": (right - left) * (bottom - top),
            "review_envelope_m": _REVIEW_M,
            "read_envelope_m": read_m,
            "minimum_separation_km_floor": remaining,
            "full_scene_intersects_held_out_scene": overlap,
            "training_approved": False,
        },
    }
