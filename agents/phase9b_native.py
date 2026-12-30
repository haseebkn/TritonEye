"""Native metadata for Phase 9B. No previews, pixel I/O or scoring."""

from __future__ import annotations

import math
from datetime import timedelta
from itertools import pairwise, product
from typing import Any

from shapely import STRtree, union_all
from shapely.geometry import Point, shape
from shapely.ops import transform

from agents import hh_hv_shoreline as shore
from agents import navigation_exposure as exposure
from agents import navigation_intake as intake
from agents import phase8f_sources as sources
from agents import phase8gb
from agents import phase8gb_screen as screen
from agents import phase9b_inventory as inventory
from agents.navigation_measurements import Measurement
from agents.navigation_timing import _time
from agents.navigation_window import _extent_m
from agents.phase8gc_archive import _Directory
from agents.public_cache import PublicCache, read_metadata

Row = dict[str, Any]
BANDS = ("HH", "HV")


class IneligibleError(ValueError):
    """An explicit geometric exclusion. Missing or changed inputs must abort."""


def nearest(xml: bytes, lon: float, lat: float) -> tuple[int, int, float]:
    """Minimize (ellipsoidal metres, line, sample) on the native HH mesh."""
    if not (-65 < lon < -40 and 40 < lat < 65):
        raise ValueError("Expected NL coordinates")
    rows, cols, points = shore._grid(xml)
    # At NL latitudes 0.001 degrees spans >40 m on either axis. Find every
    # centre inside a conservative box and demand a solution within 20 m.
    # A bilinear cell stays inside its four corners' coordinate bounds.
    stack = [(a, b, c, d) for (a, b), (c, d) in product(pairwise(rows), pairwise(cols))]
    options = []
    while stack:
        a, b, c, d = stack.pop()
        corners = [
            points.get((i, j)) or shore.locate(xml, i, j)
            for i, j in product((a, b), (c, d))
        ]
        xs, ys = zip(*corners, strict=True)
        if not (
            min(xs) - 0.001 <= lon <= max(xs) + 0.001
            and min(ys) - 0.001 <= lat <= max(ys) + 0.001
        ):
            continue
        if max(b - a, d - c) <= 6:
            for i, j in product(range(a, b + 1), range(c, d + 1)):
                xy = shore.locate(xml, i, j)
                options.append((float(phase8gb.GEOD.inv(lon, lat, *xy)[2]), i, j))
        elif b - a > d - c:
            m = (a + b) // 2
            stack.extend([(a, m, c, d), (m + 1, b, c, d)])
        else:
            m = (c + d) // 2
            stack.extend([(a, b, c, m), (a, b, m + 1, d)])
    if not options or not min(options)[0] < 20:
        raise IneligibleError("unresolved_grid")
    metres, line, sample = min(options)
    return sample, line, metres


def _water(xml: bytes, window: list[int], land: STRtree) -> Row:
    outer, inner = (phase8gb._grid_polygon(xml, window, k) for k in (0, 30))
    if not outer.contains(inner):
        raise IneligibleError("invalid_core")
    mask = union_all(land.geometries.take(land.query(outer)))
    full, core = outer.difference(mask), inner.difference(mask)
    a, b = phase8gb._area(full), phase8gb._area(core)
    if not (full.is_valid and core.is_valid and 0 < b <= a):
        raise IneligibleError("invalid_water_area")
    return dict(full_m2=a, core_m2=b, full_wkb=full.wkb_hex, core_wkb=core.wkb_hex)


def plan(
    lead: Row,
    guards: screen._Guards,
    land: STRtree,
    projected: STRtree,
    earlier: list[tuple[str, Point]],
    cache: PublicCache,
) -> Row:
    """Check identity and both calibrations before planning the 512-square read."""
    p = lead["product"]
    hit = sources.candidate(p)
    record = sources.catalogue(cache, p["Name"])
    if record != {k: p[k] for k in record} or not record["Online"]:
        raise ValueError("Changed exact catalogue identity")
    folder, source = sources.annotations(inventory.ROOT, hit, offline=cache.offline)
    meta = [intake._metadata(folder, hit, band) for band in BANDS]
    xml = read_metadata(folder / "annotation/iw-hh.xml")
    x, y, distance = nearest(xml, *lead["lon_lat"])
    lon, lat = shore.locate(xml, y, x)
    hit.update(lon=lon, lat=lat)
    doc, px, py = intake._locate(meta[0][0], meta[1][0], hit)
    if max(abs(px - x), abs(py - y)) > 1e-4:
        raise IneligibleError("misregistered_centre")
    centre = screen._point(lon, lat)
    swath = transform(screen.PROJECT, shape(p["GeoFootprint"]))
    conflict = guards.location(centre, swath)
    if conflict:
        raise IneligibleError("snapped_" + conflict)
    if any(centre.distance(q) <= screen.SPACING for _, q in earlier):
        raise IneligibleError("snapped_spacing")
    shore_m = screen._distance(projected, centre)
    zone = screen._zone(shore_m)
    if zone != lead["zone"]:
        raise IneligibleError("snapped_zone")
    crop = [x - 256, y - 256, 512, 512]
    bounds = exposure._xy(lon, lat)
    plans: Row = {}
    for band, (_, cal) in zip(BANDS, meta, strict=True):
        name = f"measurement/iw-{band.lower()}.tiff"
        item = Measurement(name, *source["listing"][name])
        header = _Directory(folder, source["prefix"], item, not cache.offline)
        tiles, rect = intake._plan(header, cal, crop, doc)
        plans[band] = dict(
            storage_xywh=rect,
            bound_m=_extent_m(rect, doc, bounds),
            tile_size=[header.tile_width, header.tile_height],
            directory=header.spans,
            tile_xy_offset_length=header.ranges(tiles),
        )
    radius = max(b["bound_m"] for b in plans.values())
    clearance = (
        min(
            screen._distance(guards.areas, centre),
            screen._distance(guards.anchors, centre) - screen.STORAGE,
            *(centre.distance(q) - screen.STORAGE for _, q in earlier),
        )
        - radius
    )
    if not 0 < radius <= screen.STORAGE or clearance <= screen.GAP:
        raise IneligibleError("storage_clearance")
    clock = doc["timing"]
    when = _time(clock["productFirstLineUtcTime"]) + timedelta(
        seconds=float(clock["azimuthTimeInterval"]) * y
    )
    if when.date() != _time(hit["start_utc"]).date():
        raise IneligibleError("utc_date_change")
    return dict(
        **lead,
        acquisition_group=hit["acquisition_group"],
        centre_lon_lat=[lon, lat],
        centre_row_utc=when.isoformat(),
        shore_m=shore_m,
        snap_distance_m=distance,
        window=crop,
        core=[x - 226, y - 226, 452, 452],
        water=_water(xml, crop, land),
        bands=list(BANDS),
        catalogue_sha256=cache.receipts[-1]["sha256"],
        archive=source,
        plan=plans,
        clearance_m_floor=math.floor(clearance),
    )
