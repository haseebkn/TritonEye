"""Deterministic metadata selection for the three Phase 9B comparisons."""

from __future__ import annotations

import math
from collections import Counter
from datetime import datetime
from functools import lru_cache
from typing import Any

import numpy as np
from shapely import STRtree, contains_xy
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from agents import phase8ga, phase8gb
from agents import phase8gb_screen as screen
from agents import phase9b_inventory as inventory
from agents import phase9b_native as native
from agents.artifacts import digest
from agents.baseline_statistics import dependence_blocks
from agents.phase8a_context import Context
from agents.phase8a_r2r import UnavailableError
from agents.phase8e_screen import _orbit
from agents.public_cache import PublicCache

Row = dict[str, Any]
STRATA = ("ice_context", "coastal", "offshore")
CAP = 10
MIN_WATER = math.log(60) / 0.1


def grid(region: BaseGeometry, winter: bool) -> list[tuple[float, float]]:
    """Zero-based row-major numbering after study clipping, before swath clipping."""
    west, south, east, north = region.bounds
    if winter:
        xs, ys = np.arange(-240, -211) / 4, np.arange(208, 237) / 4
    else:
        xs, ys = np.arange(west, east, 0.5), np.arange(south, north, 0.25)
    x, y = np.meshgrid(xs, ys)
    inside = contains_xy(region, x, y)
    return list(zip(x[inside].tolist(), y[inside].tolist(), strict=True))


@lru_cache(maxsize=2)
def _daily(day: str, online: bool) -> tuple[Any, str]:
    when = datetime.fromisoformat(day + "T00:00:00+00:00")
    try:
        daily, info = Context(phase8gb.ROOT, offline=True).masie(when)
    except UnavailableError:
        daily, info = Context(inventory.ROOT, offline=not online).masie(when)
    return daily, info["sha256"]


def _pool(
    region: BaseGeometry,
    products: list[Row],
    guards: screen._Guards,
    land: STRtree,
    ice_hashes: Row,
) -> tuple[dict[str, list[Row]], Row]:
    pools: dict[str, list[Row]] = {key: [] for key in STRATA}
    exclusions: Row = {}
    for winter in (True, False):
        grid_xy = grid(region, winter)
        xs, ys = np.array(grid_xy).T
        centres = [screen._point(*xy) for xy in grid_xy]
        zones = [screen._zone(screen._distance(land, pt)) for pt in centres]
        for p in products:
            day = p["ContentDate"]["Start"][:10]
            if "_1SDH_" not in p["Name"] or winter != day.startswith("2026-02"):
                continue
            reason = guards.scene(p)
            if not reason and p["Name"].endswith("_COG.SAFE"):
                reason = "no_original_safe"
            if reason:
                exclusions[p["Id"]] = reason
                continue
            footprint = shape(p["GeoFootprint"])
            swath = transform(screen.PROJECT, footprint)
            orbit = _orbit(phase8ga._group(p["Name"]))
            for index in np.flatnonzero(contains_xy(footprint, xs, ys)):
                i = int(index)
                zone = zones[i]
                xy = grid_xy[i]
                key = STRATA[0] if winter else zone
                token = digest(["phase9b.v1", key, p["Id"], i])
                reason = guards.location(centres[i], swath)
                if not reason and zone not in STRATA[1:]:
                    reason = zone
                if not reason and winter:
                    daily, sha = _daily(day, False)
                    if ice_hashes[day] != sha:
                        raise ValueError("Changed winter ice context")
                    if not daily.ice(*xy, 3700)["ice_cells"]:
                        reason = "no_mapped_ice"
                if reason:
                    exclusions[token] = reason
                    continue
                pools[key].append(
                    dict(
                        token=token,
                        grid_index=i,
                        lon_lat=list(xy),
                        product=p,
                        stratum=key,
                        orbit=orbit,
                        zone=zone,
                    )
                )
    return pools, exclusions


def _separation(lead: Row, earlier: list[tuple[str, Point]]) -> str:
    if any(orb == lead["orbit"] for orb, _ in earlier):
        return "same_pass"
    pt = screen._point(*lead["lon_lat"])
    if any(pt.distance(q) <= screen.SPACING for _, q in earlier):
        return "within_50_km"
    return ""


def _ice(row: Row, online: bool) -> Row:
    winter = row["stratum"] == STRATA[0]
    daily, sha = _daily(row["centre_row_utc"][:10], online and not winter)
    cells = daily.ice(*row["centre_lon_lat"], 3700)
    if winter and not cells["ice_cells"]:
        raise native.IneligibleError("snapped_no_mapped_ice")
    return dict(sha256=sha, **cells)


def qualify(rows: list[Row]) -> Row:
    blocks = dependence_blocks(rows)
    area = math.fsum(r["water"]["core_m2"] for r in rows) / 1e6
    enough = len(blocks) >= 5 and area >= MIN_WATER
    return dict(
        status="eligible" if enough else "insufficient_supply",
        qualified_windows=len(rows),
        blocks=len(blocks),
        planned_windows=len(rows) if enough else 0,
        full_water_km2=math.fsum(r["water"]["full_m2"] for r in rows) / 1e6,
        core_water_km2=area,
        nearby_ice=sum(r["context"]["ice_cells"] > 0 for r in rows),
        by_zone=dict(Counter(r["zone"] for r in rows)),
    )


def select(*, online: bool = False) -> tuple[Row, Row]:
    """No network by default. Online staging is limited to public metadata/maps."""
    _daily.cache_clear()
    region, products, guards, audit = inventory.refresh()
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    pools, log = _pool(region, products, guards, projected, audit["ice_map_hashes"])
    cache = PublicCache(inventory.ROOT / "catalogue", offline=not online)
    entries: list[Row] = []
    earlier: list[tuple[str, Point]] = []
    strata: Row = {}
    for key in STRATA:
        rows: list[Row] = []
        for lead in sorted(pools[key], key=lambda r: r["token"]):
            reason = "quota" if len(rows) == CAP else _separation(lead, earlier)
            if reason:
                log[lead["token"]] = reason
                continue
            try:
                row = native.plan(lead, guards, land, projected, earlier, cache)
                row["context"] = _ice(row, online)
            except native.IneligibleError as exc:
                log[lead["token"]] = str(exc)
                continue
            earlier.append((row["orbit"], screen._point(*row["centre_lon_lat"])))
            # Each site is new. All registered sites and every earlier accepted
            # centre have already cleared the geographic separation guard.
            row["geographic_group"] = row["token"]
            rows.append(row)
        strata[key] = qualify(rows)
        if strata[key]["status"] == "eligible":
            entries.extend(rows)
        else:
            for row in rows:
                log[row["token"]] = "insufficient_supply"
    for block, members in enumerate(dependence_blocks(entries)):
        for i in members:
            entries[i]["block"] = block
    private = dict(
        schema="phase9b.roster.v1",
        entries=entries,
        exclusions=log,
        pool_sha256=digest(pools),
        imagery_authorized=False,
    )
    public = dict(
        strata=strata,
        history=audit,
        pool_sha256=private["pool_sha256"],
        pool_sizes={k: len(v) for k, v in pools.items()},
        exclusions=dict(Counter(log.values())),
        exclusions_sha256=digest(log),
    )
    return private, public
