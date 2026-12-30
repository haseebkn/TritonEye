"""Decode a fixed 512-square pair offline and map peaks without a land buffer."""

from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from agents import navigation_intake as intake
from agents import phase8f_sources as sources
from agents import phase8gb_screen as screen
from agents import phase8gd_plan, phase9a
from agents import phase9b_acquire as acquisition
from agents import phase9b_inventory as inventory
from agents import phase9b_native as native
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.navigation_measurements import Measurement
from agents.phase8gd_labrador import _Tiles
from agents.public_cache import read_metadata

Row = dict[str, Any]
Array = np.ndarray[Any, Any]


class WindowError(ValueError):
    """A failed visit contributes neither counts nor processed water to either list."""


def decode(entry: Row, visit: Row, land: STRtree) -> tuple[Array, bytes, Row]:
    hit = sources.candidate(entry["product"])
    hit["lon"], hit["lat"] = entry["centre_lon_lat"]
    folder, archive = sources.annotations(inventory.ROOT, hit, offline=True)
    if (
        archive != entry["archive"]
        or hit["acquisition_group"] != entry["acquisition_group"]
        or visit["exposure"]["token"] != entry["token"]
        or entry["bands"] != ["HH", "HV"]
    ):
        raise ValueError("Changed native identity or annotations")
    xml = read_metadata(folder / "annotation/iw-hh.xml")
    window = entry["window"]
    x, y = window[:2]
    if (
        hashlib.sha256(xml).hexdigest()
        != archive["annotation_sha256"]["annotation/iw-hh.xml"]
        or entry["water"] != native._water(xml, window, land)
        or entry["core"] != [x + 30, y + 30, 452, 452]
    ):
        raise ValueError("Changed water or grid")
    meta = [intake._metadata(folder, hit, pol) for pol in native.BANDS]
    try:
        doc, cx, cy = intake._locate(meta[0][0], meta[1][0], hit)
    except ValueError as exc:
        raise WindowError("registration") from exc
    if max(abs(cx - x - 256), abs(cy - y - 256)) > 1e-4:
        raise WindowError("registration")
    pending = visit["tiles"].copy()

    def read(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        key = phase8gd_plan.key(prefix, item, offset, length)
        if key not in pending:
            raise ValueError("Unplanned or repeated tile")
        return acquisition.tile(key, length, pending.pop(key))

    raw, calibrated, checks = [], [], []
    for pol, (_, cal) in zip(native.BANDS, meta, strict=True):
        name = f"measurement/iw-{pol.lower()}.tiff"
        item = Measurement(name, *archive["listing"][name])
        tif = _Tiles(folder, archive["prefix"], item, online=False)
        tiles, rect = intake._plan(tif, cal, window, doc)
        band = entry["plan"][pol]
        if (
            rect != band["storage_xywh"]
            or [tif.tile_width, tif.tile_height] != band["tile_size"]
            or tif.spans != band["directory"]
            or tif.ranges(tiles) != band["tile_xy_offset_length"]
        ):
            raise ValueError("Native directory or planned read changed")
        try:
            values = tif.decode(read, window, tiles)
        except ValueError as exc:
            if "TIFF" not in str(exc):
                raise
            raise WindowError("decode") from exc
        dn = np.ascontiguousarray(values, dtype="<u2")
        if dn.shape != (512, 512) or not dn.all():
            raise WindowError("invalid_sample")
        try:
            sigma, check = intake._calibrate(dn, cal, x, y)
        except ValueError as exc:
            raise WindowError("calibration") from exc
        raw.append(dn)
        calibrated.append(sigma)
        checks.append(check)
    if pending:
        raise ValueError("Unused planned tile")
    image = np.ascontiguousarray(calibrated, dtype="<f4")
    if not np.isfinite(image).all() or (image <= -60).any():
        raise WindowError("incomplete_support")
    return (
        image,
        xml,
        dict(
            dn_sha256=hashlib.sha256(np.stack(raw).tobytes()).hexdigest(),
            sigma_sha256=hashlib.sha256(image.tobytes()).hexdigest(),
            calibration=checks,
        ),
    )


def rank(image: Array) -> Row:
    try:
        return phase9a.rank(image, polarizations=native.BANDS)
    except ValueError as exc:
        if str(exc) in {"Full calibrated HH/HV support required", "Incomplete support"}:
            raise WindowError("incomplete_support") from exc
        raise


def count(
    result: Row, xml: bytes, window: list[int], land: STRtree, projected: STRtree
) -> Row:
    rows = result["rows"]
    points = [tuple(r["xy"]) for r in rows]
    priority = {tuple(p) for p in result["priority_xy"]}
    strict = {tuple(p) for p in result["strict_xy"]}
    reference = result["reference"]["rows"]
    if (
        result["rule"] != phase9a.RULE
        or result["hh_cutoff_db"] != phase9a.HH_CUTOFF_DB
        or len(set(points)) != len(points)
        or [(r["xy"], r["reason"]) for r in rows]
        != [(r["xy"], r["reason"]) for r in reference]
        or result["priority_xy"]
        != [r["xy"] for r in reference if r["reason"] != "defer"]
        or result["strict_xy"] != [r["xy"] for r in rows if r["strict"]]
        or not strict <= priority
        or any(
            r["strict"]
            != (r["reason"] == "dual" and r["hh_contrast_3_db"] > phase9a.HH_CUTOFF_DB)
            for r in rows
        )
    ):
        raise ValueError("Changed ranking or strict subset")
    surfaces = {}
    for x, y in points:
        if not (30 <= x <= 481 and 30 <= y <= 481):
            raise ValueError("Peak outside the 452-square core")
        try:
            xy = locate(xml, window[1] + y, window[0] + x)
            gap = screen._distance(projected, screen._point(*xy))
            if not math.isfinite(gap):
                raise ValueError("Nonfinite shore distance")
            # Strict interior only. An exact shoreline tie remains water.
            on_land = bool(land.query(Point(xy), predicate="within").size)
        except (ValueError, KeyError) as exc:
            raise WindowError("geolocation") from exc
        surfaces[x, y] = "land" if on_land else ("near" if gap <= 500 else "far")

    def totals(selected: set[tuple[int, int]]) -> Row:
        labels = [surfaces[k] for k in selected]
        return dict(
            water=len(labels) - labels.count("land"),
            land=labels.count("land"),
            water_within_500m=labels.count("near"),
        )

    return dict(
        counts=dict(
            raw=totals(set(points)), priority=totals(priority), strict=totals(strict)
        ),
        surface_sha256=digest([surfaces[k] for k in points]),
    )
