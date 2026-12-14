"""Conservative offshore screen for one circular navigation research window.

A positive result requires separation from *every* polygon envelope in a
pinned global OSM snapshot. An intersecting envelope is inconclusive. Do
not use this offshore shortcut to classify coastal targets or issue alerts.
"""

import hashlib
import json
import math
import mmap
import struct
from typing import Any

from agents.artifacts import REPO_ROOT, digest
from agents.coastal_policy import annotations
from agents.infrastructure import EXCLUSION_RADIUS_M, INSTALLATIONS
from agents.track_geometry import boundary_distance_m, covers

_LAND = REPO_ROOT / "data/reference/land-polygons-split-4326/land_polygons.shp"
_AREA = REPO_ROOT / "configs/aois/newfoundland_labrador.geojson"
_CONTROLS = REPO_ROOT / "configs/coastline"
_LAND_SHA = "aa13c07469a82836f9fafc7547e8aede7cb2b167b3826a094816fcea0b5bc996"
_PRJ_SHA = "a02a27b1d1982c8516d83398e85a3c8b1aef1713c13ef4d84d7bde17430c07c4"
_AREA_SHA = "9b7824ea2b84bf5e5182cc93cb47da82ca475fb27448e01813a318c2b54f7178"
_CONTROL_SHA = "f8ca9ef3ae75cd1c858051be7b9b04d97b18fe72d593fd59319976409481e622"
_INFRA_SHA = "0a174db5df46cc6d7b84fba080c520c05306cc81f167e653a3e14ee7eb86e9f5"
_POLYGONS = 871_125


def _bound(
    lon: float, lat: float, west: float, south: float, east: float, north: float
) -> float:
    """Lower bound in metres to a non-wrapping geographic box on WGS84.

    Minimize each haversine term independently, including the latitude
    cosine, and use a radius below both WGS84 radii of curvature everywhere.
    The bound holds for the entire box, including its interior and edges.
    """
    dx = 0.0
    if not west <= lon <= east:
        a, b = abs(lon - west), abs(lon - east)
        dx = min(a, b, 360 - a, 360 - b)
    dy = max(0.0, south - lat, lat - north)
    h = math.sin(math.radians(dy) / 2) ** 2 + (
        math.cos(math.radians(lat))
        * math.cos(math.radians(max(abs(south), abs(north))))
        * math.sin(math.radians(dx) / 2) ** 2
    )
    return 2 * 6_300_000 * math.asin(math.sqrt(min(1.0, h)))


def _shore_bound(lon: float, lat: float) -> int:
    """Read only the SHP record envelopes after verifying the exact vector bytes."""
    prj = _LAND.with_suffix(".prj")
    if any(p.resolve() != p for p in (_LAND, prj)):
        raise ValueError("Unexpected shoreline reference path")
    if hashlib.sha256(prj.read_bytes()).hexdigest() != _PRJ_SHA:
        raise ValueError("Unverified shoreline CRS")
    with (
        _LAND.open("rb") as stream,
        mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
    ):
        if hashlib.sha256(data).hexdigest() != _LAND_SHA:
            raise ValueError("Unverified shoreline polygons")
        if (
            len(data) < 100
            or struct.unpack_from(">i", data)[0] != 9994
            or 2 * struct.unpack_from(">i", data, 24)[0] != len(data)
            or struct.unpack_from("<2i", data, 28) != (1000, 5)
        ):
            raise ValueError("Malformed polygon shapefile")
        best = math.inf
        offset = 100
        for expected in range(1, _POLYGONS + 1):
            if offset + 52 > len(data):
                raise ValueError("Truncated shoreline polygons")
            index, words = struct.unpack_from(">2i", data, offset)
            kind, w, s, e, n, parts, points = struct.unpack_from(
                "<i4d2i", data, offset + 8
            )
            if not (
                index == expected
                and kind == 5
                and 2 * words == 44 + 4 * parts + 16 * points
                and points >= 4 * parts > 0
                and -180 <= w <= e <= 180
                and -90 <= s <= n <= 90
            ):
                raise ValueError("Malformed shoreline polygon")
            best = min(best, _bound(lon, lat, w, s, e, n))
            offset += 8 + 2 * words
        if offset != len(data):
            raise ValueError("Unexpected shoreline record count")
    return math.floor(best)


def _screen_scope(lon: float, lat: float, radius: float) -> None:
    area = json.loads(_AREA.read_bytes())["features"][0]["geometry"]
    # For this pinned extent (45–61.5 N, 16.5 degrees of longitude), 0.45
    # rounds down the minimum latitude cosine, arc/chord and radius factors
    # relative to the local equirectangular metric in boundary_distance_m.
    if (
        digest(area) != _AREA_SHA
        or not covers(area, lon, lat)
        or 0.45 * boundary_distance_m(area, lon, lat) <= radius
    ):
        raise ValueError("Window not established inside the NL study area")
    if digest([EXCLUSION_RADIUS_M, INSTALLATIONS]) != _INFRA_SHA:
        raise ValueError("Unverified infrastructure reference")
    registry = json.loads((_CONTROLS / "regional_controls.json").read_bytes())
    controls = []
    for entry in registry["collections"]:
        path = (_CONTROLS / entry["path"]).resolve()
        if path.parent != _CONTROLS or path.suffix != ".geojson":
            raise ValueError("Unexpected control path")
        controls.append(json.loads(path.read_bytes()))
    if digest([registry, *controls]) != _CONTROL_SHA:
        raise ValueError("Unverified shoreline controls")
    for collection in controls:
        for feature in collection["features"]:
            x, y = feature["geometry"]["coordinates"]
            if _bound(lon, lat, x, y, x, y) <= radius:
                raise ValueError("Local controls require full shoreline validation")


def check_water(lon: float, lat: float, radius_m: float) -> dict[str, Any]:
    """Check the entire disk against mapped land and fixed infrastructure.

    Invalid inputs and missing or changed references stop the assessment.
    Unknown or insufficient clearance never grants water eligibility.
    """
    if (
        any(
            type(v) not in (int, float) or not math.isfinite(v)
            for v in (lon, lat, radius_m)
        )
        or radius_m <= 0
    ):
        raise ValueError("Expected finite coordinates and positive window radius")
    _screen_scope(lon, lat, radius_m)
    shore = max(0, math.floor(_shore_bound(lon, lat) - radius_m))
    fixed = [item for item in INSTALLATIONS if item["fixed"]]
    separation = min(
        _bound(lon, lat, item["lon"], item["lat"], item["lon"], item["lat"])
        for item in fixed
    )
    nearby = separation <= radius_m + EXCLUSION_RADIUS_M
    policy = annotations(
        "water" if shore > 0 else "unknown",
        shore if shore > 0 else None,
        infrastructure=nearby,
    )
    return {
        "water_eligible": policy["alert_eligible"],
        "reason": policy["alert_eligibility_reason"],
        "physical_surface": policy["physical_surface"],
        "radius_m": radius_m,
        "window_shore_clearance_lower_bound_m": shore,
        "coastal_buffer_m": policy["coastal_buffer_m"],
        "coastal_policy_version": policy["coastal_policy_version"],
        "fixed_installations_screened": len(fixed),
        "fixed_reference_clear": not nearby,
        "infrastructure_radius_m": EXCLUSION_RADIUS_M,
        "infrastructure_sha256": _INFRA_SHA,
        "shoreline_controls_sha256": _CONTROL_SHA,
        "local_controls": 0,
        "shoreline": {
            "source": "https://osmdata.openstreetmap.de/data/land-polygons.html",
            "licence": "ODbL, © OpenStreetMap contributors",
            "snapshot_utc": "2026-08-24T00:00:00Z",
            "polygons_checked": _POLYGONS,
            "method": "minimum WGS84 clearance bound over all land envelopes",
            "shp_sha256": _LAND_SHA,
            "prj_sha256": _PRJ_SHA,
        },
        "limitations": (
            "Reference-relative offshore screen only. No local visual check, "
            "contemporaneous waterline or ice assessment. Fixed installation "
            "list is provisional and excludes mobile facilities."
        ),
        "operational_alert": False,
    }
