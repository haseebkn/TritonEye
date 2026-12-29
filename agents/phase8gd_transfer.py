"""Recover context from bounded tiles of the original validation products."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from agents import hh_hv_development as dev
from agents import navigation_exposure as exposure
from agents import navigation_intake as intake
from agents import phase5_hh, phase8a_sources, phase8f, phase8f_sources, phase8ga
from agents import phase8gb_screen as screen
from agents import phase8gc_halo as halo
from agents import phase8gd_labrador as tiles
from agents.artifacts import REPO_ROOT, digest
from agents.hh_hv_shoreline import locate
from agents.navigation_measurements import Measurement
from agents.navigation_vv_discovery import _historical
from agents.navigation_window import _extent_m
from agents.public_cache import PublicCache, read_metadata
from agents.public_navigation import AREA

Row = dict[str, Any]
Anchors = list[tuple[Point, int]]


def _protected(groups: set[str], leads: Row) -> tuple[STRtree, Anchors, BaseGeometry]:
    """Exclude only this validation pool. Include the actual prior read radii."""
    priors, held, _, _ = exposure._inventory(set())
    own = [r for r in priors if r.get("acquisition_group") in groups]
    if len(own) != 8 or any(r["split"] != "validation" or r["quarantine"] for r in own):
        raise ValueError("Unexpected prior role for transfer areas")
    polygons = [
        transform(screen.PROJECT, shape(r["geometry"]))
        for r in priors
        if r.get("acquisition_group") not in groups
    ]
    polygons.extend(transform(screen.PROJECT, shape(g)) for g in held)
    region = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    # Recheck the commitments to the earlier role, site and window records.
    guards, _ = screen._guards(shape(region))
    hh = phase8ga._read(REPO_ROOT / "data/public_navigation/phase5/hh/private.json")
    v7 = phase8ga._read(phase8a_sources.ROOT / "validation/current.json")
    if (
        digest(hh)
        != phase8ga._read(phase8ga.EVIDENCE / "phase5_hh_20261212.json")[
            "private_sha256"
        ]
        or digest(v7)
        != phase8ga._read(phase8ga.EVIDENCE / "phase8a_collection.json")[
            "roster_sha256"
        ]
    ):
        raise ValueError("Changed historical read radius")
    previous = hh["windows"] + [w for e in v7["entries"] for w in e["windows"]]
    anchors = [
        (screen._point(*w["center_lon_lat"]), w["guard"]["read_bound_m"])
        for w in previous
    ]
    anchors.extend(
        (screen._point(*xy), screen.STORAGE) for xy in phase5_hh.vv._SITES.values()
    )
    _, known = phase8f.frozen(phase8f_sources.ROOT)
    for r in known:
        t = r["forecast"]["timing"]
        anchors.append((screen._point(t["lon"], t["lat"]), screen.STORAGE))
    if len(anchors) != len(guards.anchors) or any(
        not 0 < radius <= screen.STORAGE or screen._distance(guards.anchors, p) != 0
        for p, radius in anchors
    ):
        raise ValueError("Incomplete anchor inventory")
    _, historic = _historical(region)
    for h in historic:
        radius = (
            screen.STORAGE
            if h["polarization"] == "VV/VH"
            else exposure.proposal_radius(h["movement_buffer_m"])
        )
        anchors.append((screen._point(h["lon"], h["lat"]), radius))
    anchors.extend(
        (screen._point(*r["center_lon_lat"]), r["protection"]["read_bound_m"])
        for r in leads["entries"]
    )
    return STRtree(polygons), anchors, guards.region


def _clearance(
    point: Point,
    bound: int,
    other: STRtree,
    anchors: Anchors,
    region: BaseGeometry,
    swath: BaseGeometry,
) -> int:
    if not 0 < bound < screen.STORAGE or any(
        not g.contains(point) or g.boundary.distance(point) <= bound
        for g in (region, swath)
    ):
        raise ValueError("Tile envelope exceeds study or swath bounds")
    nearest = min(
        screen._distance(other, point),
        min(float(point.distance(p)) - radius for p, radius in anchors),
    )
    gap = math.floor(nearest - bound)
    if gap <= screen.GAP:
        raise ValueError("Tile envelope too close to protected geography")
    return gap


def _product(scene: Row, cache: PublicCache) -> Row:
    record = phase8f_sources.catalogue(cache, scene["name"])
    hit = phase8f_sources.candidate(record)
    if (
        scene["split"] != "validation"
        or record["Online"] is not True
        or record["Id"] != scene["product_id"]
        or record["GeoFootprint"] != scene["footprint"]
        or hit["acquisition_group"] != scene["acquisition_group"]
    ):
        raise ValueError("Transfer identity or role changed")
    return hit


def plan(
    root: Path, leads: Row, *, online: bool = False
) -> tuple[Row, list[tiles._Prepared]]:
    release, reservation, hashes = dev._release()
    native = json.loads(dev._bound(release["prepared"])[1])
    records = [
        r
        for r in dev._plan(release, reservation, native, hashes)
        if r["scene"]["split"] == "validation"
    ]
    other, anchors, region = _protected(
        {r["scene"]["acquisition_group"] for r in records}, leads
    )
    cache = PublicCache(root / "catalogue", offline=not online)
    windows: list[tiles._Prepared] = []
    entries = []
    for rec in records:
        scene = rec["scene"]
        hit = _product(scene, cache)
        swath = transform(screen.PROJECT, shape(scene["footprint"]))
        path, source = phase8f_sources.annotations(root, hit, offline=not online)
        original = rec["native_bands"]
        for b, pol in zip(original, tiles.BANDS, strict=True):
            suffix = "iw-" + pol.lower() + ".xml"
            for field, key in (
                ("annotation", "annotation/" + suffix),
                ("calibration", "annotation/calibration/calibration-" + suffix),
            ):
                if b[field]["sha256"] != source["annotation_sha256"][key]:
                    raise ValueError("Different grid or calibration file")
        metadata = [intake._metadata(path, hit, pol) for pol in tiles.BANDS]
        xml = dev._bound(original[0]["annotation"])[1]
        for roi in rec["rois"]:
            crop = roi["window"]
            x, y = crop[:2]
            lon, lat = locate(xml, y + 256, x + 256)
            doc, cx, cy = intake._locate(
                metadata[0][0], metadata[1][0], dict(hit, lon=lon, lat=lat)
            )
            if max(abs(cx - x - 256), abs(cy - y - 256)) > 1e-4:
                raise ValueError("Misregistered centre")
            context = [x - halo.RADIUS, y - halo.RADIUS, halo.READ, halo.READ]
            prepared = tiles._Prepared(
                scene["acquisition_group"], roi["regime"], xml, crop, context, []
            )
            bands: dict[str, Row] = {}
            for pol, (_, cal) in zip(tiles.BANDS, metadata, strict=True):
                name = f"measurement/iw-{pol.lower()}.tiff"
                item = Measurement(name, *source["listing"][name])
                tif = tiles._Tiles(path, source["prefix"], item, online)
                allowed, rect = intake._plan(tif, cal, context, doc)
                radius = _extent_m(rect, doc, exposure._xy(lon, lat))
                gap = _clearance(
                    screen._point(lon, lat), radius, other, anchors, region, swath
                )
                prepared.bands.append((tif, cal, allowed))
                bands[pol] = dict(
                    storage_xywh=rect,
                    bound_m=radius,
                    clearance_m_floor=gap,
                    directory=tif.spans,
                    tile_xy_offset_length=tif.ranges(allowed),
                )
            expected = np.ascontiguousarray(
                [dev._measure(roi, i) for i in range(2)], dtype="<u2"
            )
            entries.append(
                dict(
                    id=roi["id"],
                    group=scene["acquisition_group"],
                    archive=source,
                    product_id=scene["product_id"],
                    region=scene["region"],
                    epoch=scene["epoch"],
                    zone=roi["regime"],
                    plan=bands,
                    context_xywh=context,
                    evaluation_xywh=crop,
                    catalogue_sha256=cache.receipts[-1]["sha256"],
                    expected_dn_sha256=hashlib.sha256(expected.tobytes()).hexdigest(),
                    expected_sigma_sha256=hashes[roi["id"]],
                )
            )
            windows.append(prepared)
    if len(entries) != 8 or len({e["id"] for e in entries}) != 8:
        raise ValueError("Incomplete validation context plan")
    return dict(entries=entries), windows


def load(plan: Row, windows: list[tiles._Prepared], read: tiles.Reader) -> list[Row]:
    results = []
    for entry, w in zip(plan["entries"], windows, strict=True):
        row = tiles._decode(w, read, region=entry["region"], epoch=entry["epoch"])
        if (
            row["core_dn_sha256"] != entry["expected_dn_sha256"]
            or row["core_sigma_sha256"] != entry["expected_sigma_sha256"]
        ):
            raise ValueError("Original 512-square centre changed")
        results.append(row)
    return results
