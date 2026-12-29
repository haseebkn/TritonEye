"""Offline collection screen. No imagery, product ordering or AIS export."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely import STRtree, union_all
from shapely.geometry import Point, box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from agents import navigation_exposure as exposure
from agents import phase5_hh, phase8f, phase8f_sources, phase8ga, phase8gb_ais
from agents.acquisition import unique_acquisitions
from agents.artifacts import REPO_ROOT, digest
from agents.historical_catalogue import fetch_catalogue, voyage_url
from agents.infrastructure import INSTALLATIONS
from agents.phase8a_context import Context
from agents.phase8a_sources import ROOT as V7
from agents.phase8e_screen import _excluded, _orbit
from agents.public_cache import PublicCache, read_metadata
from agents.public_navigation import AREA

Row = dict[str, Any]
PROJECT = Transformer.from_crs(4326, 3347, always_xy=True).transform
RANGES = (
    ("2026-02-01", "2026-02-28"),
    ("2026-08-18", "2026-09-15"),
    ("2026-09-16", "2026-10-14"),
    ("2026-10-15", "2026-11-04"),
)
STORAGE = 20_000
GAP = 10_000
SPACING = 2 * STORAGE + GAP


def _catalogue(root: Path) -> tuple[BaseGeometry, list[Row], Row]:
    cache = PublicCache(root / "catalogue", offline=True)
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    raw = []
    for start, end in RANGES:
        url = voyage_url([date.fromisoformat(start), date.fromisoformat(end)], area)
        raw.extend(fetch_catalogue(url, cache.fetch))
    if len(raw) != len({p["Id"] for p in raw}):
        raise ValueError("Repeated catalogue UUID")
    rows = unique_acquisitions(raw)
    online = [p for p in rows if p["Online"]]
    return (
        shape(area),
        online,
        dict(
            date_ranges_inclusive=RANGES,
            area_sha256=digest(area),
            records=len(raw),
            physical_slices=len(rows),
            pages=len(cache.receipts),
            page_sha256=[r["sha256"] for r in cache.receipts],
            offline_slices=len(rows) - len(online),
            online_by_mode=Counter(p["Name"].split("_")[3] for p in online),
            native_groups=len({phase8ga._group(p["Name"]) for p in online}),
        ),
    )


def _point(lon: float, lat: float) -> Point:
    return Point(*PROJECT(lon, lat))


def _distance(tree: STRtree, point: Point) -> float:
    return float(point.distance(tree.geometries[tree.nearest(point)]))


@dataclass
class _Guards:
    orbits: set[str]
    uuids: set[str]
    held: BaseGeometry
    areas: STRtree
    anchors: STRtree
    region: BaseGeometry

    def scene(self, p: Row) -> str:
        if _orbit(phase8ga._group(p["Name"])) in self.orbits:
            return "prior_pass"
        if any(
            r["Id"].lower().replace("-", "") in self.uuids
            for r in p.get("catalogue_aliases", [p])
        ):
            return "prior_metadata"
        if self.held.intersects(shape(p["GeoFootprint"])):
            return "held_scene_overlap"
        return ""

    def location(self, point: Point, swath: BaseGeometry) -> str:
        if not swath.contains(point) or point.distance(swath.boundary) <= STORAGE:
            return "swath_edge"
        if (
            not self.region.contains(point)
            or point.distance(self.region.boundary) <= STORAGE
        ):
            return "study_edge"
        if _distance(self.areas, point) <= STORAGE + GAP:
            return "protected_area"
        if _distance(self.anchors, point) <= SPACING:
            return "previous_window"
        return ""


def _guards(region: BaseGeometry) -> tuple[_Guards, Row]:
    areas, held, _, inventory = exposure._inventory(set())
    # Check UUIDs for every alias. The snapshot contains both planned and
    # historical searches. A metadata hit alone does not prove image access.
    lock = json.loads(exposure._read(exposure._LOCK))
    target = exposure._bound(lock["manifest"], exposure._TARGET)
    priors = exposure._bound(target["private_priors"], exposure._FROZEN)
    uuids: set[str] = set()
    for name, checksum in priors["prior_metadata_hashes"].items():
        body = exposure._read(name, checksum).lower().replace(b"-", b"")
        uuids.update(v.decode() for v in re.findall(rb"[0-9a-f]{32}", body))
    blocked = set(_excluded()[0])
    root = REPO_ROOT / "data/public_navigation/phase5"
    audit = phase8ga._read(phase8ga.EVIDENCE / "phase5_complete.json")
    index = phase8ga._read(root / "runs" / digest(audit) / "private.json")
    hh = phase8ga._read(root / "hh/private.json")
    source = phase8ga._read(phase8ga.EVIDENCE / "phase5_hh_20261212.json")
    study = phase8ga._read(V7 / "validation/current.json")
    v7 = phase8ga._read(phase8ga.EVIDENCE / "phase8a_collection.json")
    if (
        digest(index) != audit["private_sha256"]
        or digest(hh) != source["private_sha256"]
        or digest(study) != v7["roster_sha256"]
    ):
        raise ValueError("Modified prior exposure index")
    blocked.update(_orbit(r["group"]) for r in index["windows"])
    _, known = phase8f.frozen(phase8f_sources.ROOT)
    blocked.update(_orbit(r["candidate"]["acquisition_group"]) for r in known)
    windows = hh["windows"] + [w for e in study["entries"] for w in e["windows"]]
    if any(w["guard"]["read_bound_m"] > STORAGE for w in windows):
        raise ValueError("Revisit storage exclusion radius")
    anchors = [_point(*w["center_lon_lat"]) for w in windows]
    anchors.extend(_point(*xy) for xy in phase5_hh.vv._SITES.values())
    for r in known:
        timing = r["forecast"]["timing"]
        anchors.append(_point(timing["lon"], timing["lat"]))
    protected = [transform(PROJECT, shape(a["geometry"])) for a in areas]
    protected.extend(transform(PROJECT, shape(g)) for g in held)
    protected.extend(_point(s["lon"], s["lat"]) for s in INSTALLATIONS)
    guards = _Guards(
        blocked,
        uuids,
        union_all([shape(g) for g in held]),
        STRtree(protected),
        STRtree(anchors),
        transform(PROJECT, region),
    )
    return guards, dict(
        registered_and_planned_areas=len(areas),
        held_scenes=len(held),
        prior_metadata_files=inventory["prior_metadata_files"],
        blocked_orbits=len(blocked),
        blocked_orbits_sha256=digest(sorted(blocked)),
        anchors=len(anchors),
        prior_anchors_sha256=digest([(round(p.x), round(p.y)) for p in anchors]),
        storage_radius_m=STORAGE,
        separation_m=GAP,
    )


def _harbours() -> STRtree:
    root = REPO_ROOT / "configs/coastline"
    registry = phase8ga._read(root / "regional_controls.json")
    return STRtree(
        [
            transform(PROJECT, shape(f["geometry"]))
            for r in registry["collections"]
            if "harbour" in r["location"]
            for f in json.loads(read_metadata(root / Path(r["path"]).name))["features"]
        ]
    )


def _zone(metres: float) -> str:
    if metres <= 0:
        return "mapped_land"
    if metres <= 500:
        return "water_within_500m"
    return "coastal" if metres <= 4000 else "offshore"


def _traffic(
    products: list[Row], region: BaseGeometry, guard: _Guards, land: STRtree
) -> Row:
    report, rows = phase8gb_ais.screen(products, region)
    lookup = {p["Id"]: p for p in products}
    harbours = _harbours()
    zones: Counter[str] = Counter()
    rejects: Counter[str] = Counter()
    eligible = 0
    for r in rows:
        p = lookup[r["id"]]
        point = _point(r["lon"], r["lat"])
        zone = _zone(_distance(land, point))
        zones[zone] += 1
        if _distance(harbours, point) <= 2000:
            zones["also_near_harbour_controls"] += 1
        if not (r["moving"] and r["spans"] and r["displacement_moving"]):
            rejects["motion_or_timing"] += 1
            continue
        reason = guard.scene(p) or guard.location(
            point, transform(PROJECT, shape(p["GeoFootprint"]))
        )
        if not reason and zone == "mapped_land":
            reason = "mapped_land"
        if not reason and r["competitors"]:
            reason = "competing_support"
        if reason:
            rejects[reason] += 1
        else:
            eligible += 1
    return dict(
        report,
        zones=zones,
        first_rejections=rejects,
        isolated_motion_leads=eligible,
        area_reference_complete=False,
    )


def _select(leads: list[Row]) -> list[Row]:
    """Balance proximity to shore. Never spend two slots on the same pass/site."""
    chosen: list[Row] = []
    for zone in ("coastal", "offshore"):
        eligible = [r for r in leads if r["zone"] == zone]
        accepted = 0
        for row in sorted(
            eligible, key=lambda r: (-r["ice_cells"] / r["cells"], digest(r))
        ):
            pt = _point(*row["center_lon_lat"])
            if any(
                _orbit(row["group"]) == _orbit(x["group"])
                or pt.distance(_point(*x["center_lon_lat"])) <= SPACING
                for x in chosen
            ):
                continue
            chosen.append(row)
            accepted += 1
            if accepted == 2:
                break
    return chosen


def _ice(
    products: list[Row],
    region: BaseGeometry,
    guard: _Guards,
    land: STRtree,
    context: Context,
) -> tuple[Row, list[Row]]:
    extent = box(-60, 52, -53, 59)
    grid = [
        (x / 4, y / 4, _point(x / 4, y / 4))
        for x in range(-240, -211)
        for y in range(208, 237)
        if region.covers(Point(x / 4, y / 4))
    ]
    zones = {pt: _zone(_distance(land, pt)) for _, _, pt in grid}
    days = {}
    leads = []
    landings: Counter[str] = Counter()
    dropped: Counter[str] = Counter()
    daily: Any = None
    previous = None
    for p in products:
        footprint = shape(p["GeoFootprint"])
        if "_1SDH_" not in p["Name"] or not extent.intersects(footprint):
            dropped["outside_extent_or_mode"] += 1
            continue
        when = datetime.fromisoformat(p["ContentDate"]["Start"])
        day = when.date().isoformat()
        if day != previous:
            daily, meta = context.masie(when)
            days[day] = meta["sha256"]
            previous = day
        reason = guard.scene(p)
        if reason:
            dropped[reason] += 1
            continue
        swath = transform(PROJECT, footprint)
        for lon, lat, pt in grid:
            if not footprint.covers(Point(lon, lat)):
                continue
            reject = guard.location(pt, swath)
            zone = zones[pt]
            if reject or zone == "mapped_land":
                landings[reject or zone] += 1
                continue
            cells = daily.ice(lon, lat, 3700)
            if not cells["ice_cells"]:
                landings["no_mapped_ice"] += 1
                continue
            landings["ice_context"] += 1
            leads.append(
                dict(
                    id=p["Id"],
                    product=p["Name"],
                    group=phase8ga._group(p["Name"]),
                    center_lon_lat=[lon, lat],
                    date=day,
                    zone=zone,
                    **cells,
                )
            )
    chosen = _select(leads)
    for row in chosen:
        pt = _point(*row["center_lon_lat"])
        patch = pt.buffer(3700)
        mask = union_all(land.geometries.take(land.query(patch)))
        row["mapped_nonland_fraction"] = round(
            patch.difference(mask).area / patch.area, 5
        )
    return (
        dict(
            slices=len(products),
            slice_rejections=dropped,
            slices_screened=len(products) - sum(dropped.values()),
            grid_points=len(grid),
            point_slice_outcomes=landings,
            masie_daily_sha256=days,
            lead_slices=len({r["id"] for r in leads}),
            lead_passes=len({_orbit(r["group"]) for r in leads}),
            lead_zones=Counter(r["zone"] for r in leads),
            all_leads_sha256=digest(leads),
            selected_by_zone=Counter(r["zone"] for r in chosen),
            selected_mapped_nonland_fractions=sorted(
                r["mapped_nonland_fraction"] for r in chosen
            ),
            valid_radar_water_km2=None,
            area_reference_complete=False,
            confirmed_ice_objects=0,
        ),
        chosen,
    )


def screen(root: Path, land: STRtree, context: Context) -> tuple[Row, Row]:
    region, online, catalogue = _catalogue(root)
    guard, prior = _guards(region)
    winter = [p for p in online if p["ContentDate"]["Start"].startswith("2026-02")]
    traffic = _traffic(
        [p for p in online if not p["ContentDate"]["Start"].startswith("2026-02")],
        region,
        guard,
        land,
    )
    ice, chosen = _ice(winter, region, guard, land, context)
    shortlist = dict(
        schema="tritoneye.phase8gb.leads.v1",
        entries=chosen,
        imagery_authorized=False,
        split=None,
        pretraining_overlap="unknown",
        complete_reference=False,
    )
    return (
        dict(
            catalogue=catalogue,
            protection=prior,
            traffic=traffic,
            ice=ice,
            shortlist_sha256=digest(shortlist),
            new_sar_downloads=0,
        ),
        shortlist,
    )
