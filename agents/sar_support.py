"""Shared spatial support for the NL detector, AIS association and scoring."""

import math
from dataclasses import dataclass
from numbers import Real
from pathlib import Path
from typing import Any

import geopandas as gpd
import numpy as np
import rasterio
from pyproj import Transformer
from rasterio.transform import GCPTransformer, rowcol
from rasterio.windows import Window
from shapely.geometry import Point


def detection_point(geometry: Any, properties: Any) -> Point:
    """Use the georeferenced target, never the span of a display marker.

    Only legacy files with neither coordinate field use the geometry centroid.
    A half-populated, invalid or inconsistent point is not a legacy record.
    """
    if geometry is None or geometry.is_empty or not geometry.is_valid:
        raise ValueError("Invalid or absent detection geometry")
    if "target_lon" not in properties and "target_lat" not in properties:
        return geometry.centroid
    lon, lat = properties.get("target_lon"), properties.get("target_lat")
    if not all(
        isinstance(v, Real) and not isinstance(v, bool) and math.isfinite(v)
        for v in (lon, lat)
    ):
        raise ValueError("Invalid native target coordinates")
    point = Point(lon, lat)
    if not (-180 <= lon <= 180 and -90 <= lat <= 90 and geometry.covers(point)):
        raise ValueError("Native target point disagrees with detection geometry")
    return point


def _valid_dn(source: Any, window: Window) -> bool:
    pixel = source.read(1, window=window, masked=True)
    return bool(
        not np.asarray(pixel.mask).any()
        and np.isfinite(pixel[0, 0])
        and pixel[0, 0] > 0
    )


def _sample(sources: tuple[Any, ...], points: list[Point]) -> list[bool]:
    """Read only requested pixels, using a single inverse for aligned grids."""
    src = sources[0]
    gcps, gcp_crs = src.gcps
    crs = gcp_crs if gcps else src.crs
    if crs is None or (not gcps and src.transform.is_identity):
        raise ValueError("SAR raster has no usable georeferencing")
    if not points:
        return []
    project = Transformer.from_crs("EPSG:4326", crs, always_xy=True)
    xs, ys = project.transform([p.x for p in points], [p.y for p in points])
    if gcps:
        with GCPTransformer(gcps, tps=True) as converter:
            rows, cols = converter.rowcol(xs, ys)
    else:
        rows, cols = rowcol(src.transform, xs, ys)
    valid = []
    for row, col in zip(rows, cols, strict=True):
        if not (0 <= row < src.height and 0 <= col < src.width):
            valid.append(False)
            continue
        window = Window(int(col), int(row), 1, 1)
        valid.append(all(_valid_dn(source, window) for source in sources))
    return valid


def valid_sar_points(vv_path: str, points: list[Point]) -> list[bool]:
    """Single-band compatibility API for historical diagnostics only."""
    if not points:
        return []
    with rasterio.open(vv_path) as src:
        return _sample((src,), points)


def joint_sar_points(bands: dict[str, str], points: list[Point]) -> list[bool]:
    """Require the detector's VV/VH grid and valid support on both bands."""
    if not isinstance(bands, dict):
        raise ValueError("SAR bands must identify VV and VH")
    vv_path, vh_path = bands.get("VV"), bands.get("VH")
    if (
        not isinstance(vv_path, (str, Path))
        or not isinstance(vh_path, (str, Path))
        or not vv_path
        or not vh_path
        or Path(vv_path).samefile(vh_path)
    ):
        raise ValueError("Distinct VV and VH bands required")
    with rasterio.open(vv_path) as vv, rasterio.open(vh_path) as vh:
        if vv.shape != vh.shape or vv.crs != vh.crs or vv.transform != vh.transform:
            raise ValueError("VV/VH raster grids must agree")
        vv_gcps, vv_crs = vv.gcps
        vh_gcps, vh_crs = vh.gcps
        a = [(p.row, p.col, p.x, p.y, p.z) for p in vv_gcps]
        b = [(p.row, p.col, p.x, p.y, p.z) for p in vh_gcps]
        if (
            vv_crs != vh_crs
            or len(a) != len(b)
            or (a and not np.allclose(a, b, rtol=0, atol=1e-8))
        ):
            raise ValueError("VV/VH ground control points must agree")
        return _sample((vv, vh), points)


@dataclass
class SceneSupport:
    """Detection indices refer to the original WGS84 target frame."""

    points: dict[int, Point]
    excluded: dict[int, str]
    positions: gpd.GeoDataFrame
    excluded_positions: gpd.GeoDataFrame
    diagnostics: dict[str, Any]


def scene_support(
    targets: gpd.GeoDataFrame,
    positions: gpd.GeoDataFrame,
    region: Any,
    bands: dict[str, str] | None,
) -> SceneSupport:
    """Filter after track interpolation, before any candidate assignment.

    Only the older standalone correlation API may omit rasters. The CLI and
    evaluator always pass a mapping, so absent bands cannot bypass validation.
    """
    points: dict[int, Point] = {}
    excluded: dict[int, str] = {}
    for index, row in targets.iterrows():
        idx = int(index)
        try:
            point = detection_point(row.geometry, row)
        except ValueError:
            excluded[idx] = "excluded_invalid_geometry"
            continue
        if not region.covers(point) or row.get("in_study_area") is False:
            excluded[idx] = "excluded_outside_region"
        else:
            points[idx] = point

    inside = positions.loc[[region.covers(p) for p in positions.geometry]]
    if bands is not None:
        combined = list(points.values()) + list(inside.geometry)
        valid = joint_sar_points(bands, combined)
        count = len(points)
        for idx, keep in zip(list(points), valid[:count], strict=True):
            if not keep:
                excluded[idx] = "excluded_invalid_sar"
                del points[idx]
        imaged = inside.loc[valid[count:]]
    else:
        imaged = inside
    diagnostics = {
        "pixel_support": "joint_vv_vh" if bands is not None else "legacy_unverified",
        "target_source": (
            "native" if "target_lon" in targets else "legacy_geometry_centroid"
        ),
        "ais_outside_region": len(positions) - len(inside),
        "ais_outside_valid_pixels": len(inside) - len(imaged),
        "excluded_targets": len(excluded),
    }
    return SceneSupport(
        points,
        excluded,
        imaged.reset_index(drop=True),
        positions.loc[~positions.index.isin(imaged.index)].reset_index(drop=True),
        diagnostics,
    )
