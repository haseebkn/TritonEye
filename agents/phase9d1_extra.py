"""Select disjoint development crops from exposed storage using metadata only."""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from dataclasses import dataclass
from datetime import timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

from shapely import STRtree
from shapely.geometry import Point, shape

from agents import navigation_intake as intake
from agents import phase8f_sources as sources
from agents import phase8gb_screen as screen
from agents import (
    phase8gc,
    phase8gd,
    phase9b,
    phase9b_inventory,
    phase9b_sample,
    phase9b_test,
    phase9d,
)
from agents import phase8gd_labrador as lab
from agents import phase8gd_plan as spans
from agents import phase9b_acquire as acquire
from agents import phase9b_native as native
from agents import phase9d1_rule50 as rule
from agents import phase9d1_rule50_run as last
from agents.artifacts import REPO_ROOT, digest
from agents.calibration import Calibrator
from agents.hh_hv_shoreline import locate
from agents.navigation_measurements import Measurement
from agents.navigation_timing import _time
from agents.phase8e_screen import _orbit
from agents.public_cache import read_metadata
from agents.public_navigation import AREA

Row = dict[str, Any]
WINTER, OFFSHORE, REPEAT = GROUPS = ("winter", "offshore", "winter_centres")
ROOT = REPO_ROOT / "data/research/phase9d1_extra"
PLAN = phase9b.EVIDENCE.parent / "PHASE9D1_EXTRA_PLAN.md"
PUBLIC = phase9b.EVIDENCE / "phase9d1_extra_freeze.json"
PRIVATE = ROOT / "roster.json"
MODULES = """
phase9d1_extra phase9d1_extra_run phase9d1_rule50_run
phase8gd_labrador phase8gd_plan phase8gc_archive phase8f_sources
phase9b_native phase9b_acquire phase9b_windows phase9b_sample phase8a_context
navigation_raster navigation_intake navigation_timing calibration
""".split()


def binding() -> Row:
    if digest(rule.verify()) != last.FREEZE:
        raise ValueError("Rule 50 freeze changed")
    return dict(
        schema="phase9d1.extra.v1",
        reference="phase75",
        rule50_sha256=last.FREEZE,
        cutoff_hex=rule.CUT.hex(),
        protocol_sha256_lf=phase9b._hash(PLAN),
        code_sha256_lf={
            m: phase9b._hash(Path(__file__).with_name(m + ".py")) for m in MODULES
        },
        phase9b=acquire.APPROVED,
        acquired=phase9b_test.ACQUIRED,
        phase8gd=phase8gd.RESULT,
        labrador_plan=lab.PLAN,
        land_sha256=last.binding()["land_sha256"],
        projection_sha256=last.binding()["projection_sha256"],
        region_sha256=phase9b._hash(AREA),
        development_only=True,
        independent_testing=False,
        new_acquisitions=0,
        thresholds_changed=False,
        automatic_promotion=False,
        labels_admitted=0,
        recall=None,
        precision=None,
        false_alarms_per_water_km2=None,
    )


def overlap(a: list[int], b: list[int]) -> bool:
    return all(a[j] < b[j] + b[j + 2] and b[j] < a[j] + a[j + 2] for j in (0, 1))


def lattice(rect: list[int], original: list[int]) -> list[list[int]]:
    left, top, w, h = rect
    return [
        crop
        for y in range(top, top + h - 511, 512)
        for x in range(left, left + w - 511, 512)
        if not overlap(crop := [x, y, 512, 512], original)
    ]


@dataclass
class Parent:
    source: str
    orbit: str
    xml: bytes
    original: list[int]
    bands: list[tuple[lab._Tiles, Calibrator, set[tuple[int, int]]]]
    doc: Row
    entry: Row
    hashes: dict[str, str]
    sigma: str | None


def parent(entry: Row, old: bool, hashes: dict[str, str], sigma: str | None) -> Parent:
    hit = sources.candidate(entry["record" if old else "product"])
    hit["lon"], hit["lat"] = entry["center_lon_lat" if old else "centre_lon_lat"]
    root = phase8gc.ROOT if old else phase9b_inventory.ROOT
    folder, archive = sources.annotations(root, hit, offline=True)
    group = entry["group" if old else "acquisition_group"]
    original = entry["context_xywh" if old else "window"]
    if archive != entry["archive"] or hit["acquisition_group"] != group:
        raise ValueError("Archive changed")
    xml = read_metadata(folder / "annotation/iw-hh.xml")
    if (
        hashlib.sha256(xml).hexdigest()
        != archive["annotation_sha256"]["annotation/iw-hh.xml"]
    ):
        raise ValueError("Annotation changed")
    meta = [intake._metadata(folder, hit, b) for b in native.BANDS]
    doc, x, y = intake._locate(meta[0][0], meta[1][0], hit)
    size = 572 if old else 512
    if original != [round(x) - size // 2, round(y) - size // 2, size, size]:
        raise ValueError("Registration mismatch")
    bands = []
    for pol, (_, cal) in zip(native.BANDS, meta, strict=True):
        name = "measurement/iw-" + pol.lower() + ".tiff"
        item = Measurement(name, *archive["listing"][name])
        tif = lab._Tiles(folder, archive["prefix"], item, online=False)
        tiles, rect = intake._plan(tif, cal, original, doc)
        saved = entry["plan"][pol]
        if (
            tif.spans != saved["directory"]
            or [tif.tile_width, tif.tile_height] != saved["tile_size"]
            or tif.ranges(tiles) != saved["tile_xy_offset_length"]
            or rect != saved["storage_xywh"]
            or rect != entry["plan"]["HH"]["storage_xywh"]
        ):
            raise ValueError("Storage plan mismatch")
        bands.append((tif, cal, tiles))
    allowed = spans.ranges(dict(entries=[entry]))
    if not allowed.keys() <= hashes.keys():
        raise ValueError("Unrecorded tile")
    return Parent(
        "8gd" if old else "9b",
        _orbit(group),
        xml,
        original,
        bands,
        doc,
        entry,
        {k: hashes[k] for k in allowed},
        sigma,
    )


def parents() -> list[Parent]:
    entries = acquire.roster()["entries"]
    manifest = phase9d._load(acquire.MANIFEST)
    if digest(manifest) != phase9b_test.ACQUIRED:
        raise ValueError("Changed 9B manifest")
    pool = []
    for entry, visit in zip(entries, manifest["visits"], strict=True):
        if entry["stratum"] == "coastal":
            continue
        if visit["failure"] or visit["exposure"]["token"] != entry["token"]:
            raise ValueError("Unverified exposure")
        pool.append(parent(entry, False, visit["tiles"], None))
    # Only the four unassigned winter areas. No transfer or reader data.
    lab_plan = phase9d._load(phase8gc.ROOT / "acquisition_plan.json")
    receipt = phase9d._load(phase8gd.RECEIPT)
    prior = phase9d._load(spans.ROOT / "pixels.json")
    if (
        digest(lab_plan) != lab.PLAN
        or digest(receipt) != phase8gd.RESULT
        or digest(prior) != receipt["local"]["private_manifest_sha256"]
        or prior["plan_sha256"] != phase8gd.READ_PLAN
    ):
        raise ValueError("Changed Labrador evidence")
    for entry, grid in zip(lab_plan["entries"], prior["grids"][8:], strict=True):
        pool.append(parent(entry, True, prior["tiles"], grid["sigma"]))
    if len(pool) != 20 or len({p.orbit for p in pool}) != 20:
        raise ValueError("Changed parent set")
    return pool


def blocks(rows: list[Row]) -> None:
    """Transitive closure of orbit or proximity, independent of outcomes."""
    ids = list(range(len(rows)))
    centres = [screen._point(*r["xy"]) for r in rows]
    for i, j in combinations(range(len(rows)), 2):
        if (
            rows[i]["parent"] == rows[j]["parent"]
            or centres[i].distance(centres[j]) <= screen.SPACING
        ):
            a, b = ids[i], ids[j]
            ids = [a if v == b else v for v in ids]
    for r, block in zip(rows, ids, strict=True):
        r["block"] = block


def roster(pool: list[Parent], land: STRtree, projected: STRtree) -> Row:
    region = shape(phase9d._load(AREA)["features"][0]["geometry"])
    exclusions: Counter[str] = Counter()
    rows = []
    for i, p in enumerate(pool):
        old = p.source == "8gd"
        winter = old or p.entry["stratum"] == "ice_context"
        day = p.entry["center_row_utc" if old else "centre_row_utc"][:10]
        if winter:
            daily, sha = phase9b_sample._daily(day, False)
            if not day.startswith("2026-02") or (
                not old and sha != p.entry["context"]["sha256"]
            ):
                raise ValueError("Changed winter map")
        elif not "2026-08-18" <= day <= "2026-11-04":
            raise ValueError("Changed offshore dates")
        rect = p.entry["plan"]["HH"]["storage_xywh"]
        crops = lattice(rect, p.original)
        if old:
            crops.append(p.entry["evaluation_xywh"])
        for crop in crops:
            repeat = overlap(crop, p.original)
            x, y = crop[0] + 256, crop[1] + 256
            if repeat and (not old or p.original != [x - 286, y - 286, 572, 572]):
                raise ValueError("Unexpected overlap")
            clock = p.doc["timing"]
            when = _time(clock["productFirstLineUtcTime"]) + timedelta(
                seconds=float(clock["azimuthTimeInterval"]) * y
            )
            if when.date().isoformat() != day:
                raise ValueError("Changed day")
            for tif, cal, allowed in p.bands:
                tiles, _ = intake._plan(tif, cal, crop, p.doc)
                if not tiles <= allowed:
                    raise ValueError("Outside exposed footprint")
            xy = locate(p.xml, y, x)
            distance = screen._distance(projected, screen._point(*xy))
            if not math.isfinite(distance):
                raise ValueError("Invalid shore distance")
            ice = daily.ice(*xy, 3700)["ice_cells"] if winter else None
            if not region.contains(Point(xy)):
                exclusions["outside_region"] += 1
            elif distance <= (500 if winter else 4000):
                exclusions["shore_distance"] += 1
            elif winter and not ice:
                exclusions["no_nearby_ice"] += 1
            else:
                areas = native._water(p.xml, crop, land)
                rows.append(
                    dict(
                        parent=i,
                        source=p.source,
                        orbit=p.orbit,
                        window=crop,
                        xy=list(xy),
                        group=REPEAT if repeat else WINTER if winter else OFFSHORE,
                        zone=screen._zone(distance),
                        ice_cells=ice,
                        ice_sha256=sha if winter else None,
                        core_m2=areas["core_m2"],
                        full_m2=areas["full_m2"],
                        geometry_sha256=digest(areas),
                    )
                )
    for group in GROUPS:
        part = [r for r in rows if r["group"] == group]
        if not part or (group == REPEAT and len(part) != 4):
            raise ValueError("Incomplete workload groups")
        blocks(part)
    for a, b in combinations(rows, 2):
        if a["parent"] == b["parent"] and overlap(a["window"], b["window"]):
            raise ValueError("Overlapping windows")
    return dict(rows=rows, exclusions=dict(exclusions))


def summarize(private: Row) -> Row:
    result = {}
    for group in GROUPS:
        rows = [r for r in private["rows"] if r["group"] == group]
        result[group] = dict(
            windows=len(rows),
            passes=len({r["parent"] for r in rows}),
            blocks=len({r["block"] for r in rows}),
            coastal=sum(r["zone"] == "coastal" for r in rows),
            from_8gd=sum(r["source"] == "8gd" for r in rows),
            planned_km2=math.fsum(r["core_m2"] for r in rows) / 1e6,
        )
    return dict(
        groups=result, exclusions=private["exclusions"], roster_sha256=digest(private)
    )
