"""Plan the four frozen Labrador windows using metadata only.

Use conditional byte ranges for the TIFF directory. No tile gets fetched,
decompressed, classified or assigned a split by this module.
"""

from __future__ import annotations

import hashlib
import math
import os
from collections import Counter
from datetime import timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

from shapely import STRtree
from shapely.geometry import shape
from shapely.ops import transform

from agents import navigation_exposure as exposure
from agents import navigation_intake as intake
from agents import phase8a_sources, phase8f_sources, phase8ga, phase8gb
from agents import phase8gb_screen as screen
from agents.artifacts import REPO_ROOT, digest
from agents.hh_hv_native import _text
from agents.navigation_measurements import Measurement
from agents.navigation_raster import Raster
from agents.navigation_timing import _time
from agents.navigation_window import _extent_m
from agents.phase5_vv import _range
from agents.public_cache import PublicCache, publish_once, read_metadata

Row = dict[str, Any]
SHORTLIST = "e45f5a564d3e2d41afe71d8e39691864288c623c941afde22b2475289f15f7ec"
LIMIT = 1024**2


class _Directory(Raster):
    """Only let Raster._metadata request exact header and tag spans."""

    def __init__(self, folder: Path, prefix: str, item: Measurement, online: bool):
        self.folder = folder / "directory" / Path(item.filename).stem
        self.prefix, self.item = prefix, item
        self._size = item.size
        self.spans: Row = {}
        self._online = online
        self._reading = True
        try:
            self._metadata()
        finally:
            self._reading = False
        if max(r["end"] for r in self.spans.values()) > min(o for o, _ in self._tiles):
            raise ValueError("Directory overlaps imagery")

    def _read(self, offset: int, length: int) -> bytes:
        if (
            not self._reading
            or min(offset, length - 1) < 0
            or offset + length > min(LIMIT, self._size)
            or len(self.spans) >= 12
        ):
            raise ValueError("Outside TIFF directory budget")
        file = intake._target(self.folder, f"{offset}-{length}.bin")
        if not file.exists() and self._online:
            publish_once(file, _range(self.prefix, self.item, offset, length))
        data = read_metadata(file, length)
        if len(data) != length:
            raise ValueError("Incomplete directory bytes")
        self.spans[str(offset)] = dict(
            end=offset + length, sha256=hashlib.sha256(data).hexdigest()
        )
        return data

    def ranges(self, tiles: set[tuple[int, int]]) -> list[list[int]]:
        return [[x, y, *self._tiles[y * self._columns + x]] for x, y in sorted(tiles)]


def _selection() -> list[Row]:
    shortlist = phase8ga._read(phase8gb.ROOT / "shortlist.json")
    if digest(shortlist) != SHORTLIST:
        raise ValueError("Frozen selection changed")
    rows: list[Row] = shortlist["entries"]
    _spacing(rows)
    return rows


def _spacing(rows: list[Row]) -> int:
    if (
        len(rows) != 4
        or Counter(r["zone"] for r in rows) != {"coastal": 2, "offshore": 2}
        or len({r["group"].rsplit("_", 1)[0] for r in rows}) != 4
    ):
        raise ValueError("Expected four distinct balanced passes")
    points = [screen._point(*r["center_lon_lat"]) for r in rows]
    least = min(a.distance(b) for a, b in combinations(points, 2))
    if not least > screen.SPACING:
        raise ValueError("Overlapping storage or geographic guard")
    return math.floor(float(least))


def _exposures(roots: tuple[Path, ...], planned: set[Path], rows: list[Row]) -> Row:
    """Look for earlier staging of these orbits, never opening a measurement."""
    orbits = {r["group"].rsplit("_", 1)[0] for r in rows}
    denied: Counter[str] = Counter()

    def check(folder: Path) -> bool:
        names = list(phase8a_sources._NAME.finditer(folder.as_posix()))
        if any(f"{m[1] or m[3]}_{m[2] or m[4]}" in orbits for m in names):
            raise ValueError("Shortlisted orbit already staged elsewhere")
        return bool(names)

    def failed(error: OSError) -> None:
        if not isinstance(error, PermissionError) or not error.filename:
            raise error
        # The registered priors still guard the RAW catalogue. A name-only
        # directory scan cannot certify that every local file is unexposed.
        identified = check(Path(error.filename))
        denied["orbit_visible" if identified else "unknown_contents"] += 1

    for base in roots:
        for folder, dirs, _ in os.walk(base, onerror=failed):
            if not ("measurement" in dirs or "annotation" in dirs):
                continue
            if Path(folder) in planned and "measurement" not in dirs:
                continue
            check(Path(folder))
    return dict(inaccessible_directories=dict(denied), exhaustive_clearance=False)


def _scene(row: Row, product: Row, guards: screen._Guards) -> Row:
    if (
        row["id"] != product["Id"]
        or row["product"] != product["Name"]
        or row["group"] != phase8ga._group(product["Name"])
        or not product["Online"]
        or guards.scene(product)
    ):
        raise ValueError("Catalogue, exposure or holdout conflict")
    hit = phase8f_sources.candidate(product)
    lon, lat = row["center_lon_lat"]
    swath = transform(screen.PROJECT, shape(product["GeoFootprint"]))
    if guards.location(screen._point(lon, lat), swath):
        raise ValueError("Insufficient storage clearance")
    return dict(hit, lon=lon, lat=lat)


def _plan_one(root: Path, hit: Row, land: STRtree, online: bool) -> Row:
    folder, archive = phase8f_sources.annotations(root, hit, not online)
    bands = ("HH", "HV")
    meta = [intake._metadata(folder, hit, b) for b in bands]
    doc, x, y = intake._locate(meta[0][0], meta[1][0], hit)
    center = exposure._xy(hit["lon"], hit["lat"])
    crop = [round(x) - 256, round(y) - 256, 512, 512]
    halo = [crop[0] - 30, crop[1] - 30, 572, 572]
    crop_m = _extent_m(crop, doc, center)
    halo_m = _extent_m(halo, doc, center)
    if not 0 < crop_m < halo_m < screen.STORAGE:
        raise ValueError("Inconsistent context footprint")
    _, aliases = exposure._identity(hit, "HH/HV")
    selection = dict(candidate=hit, ids=sorted(aliases), radius_m=6000)
    xml = folder / "annotation/iw-hh.xml"
    raw = read_metadata(xml)
    outer = phase8gb._grid_polygon(raw, crop, 0)
    inner = phase8gb._grid_polygon(raw, crop, 30)
    water, core = phase8gb._water(outer, inner, land)
    clock = doc["timing"]
    line_time = _time(clock["productFirstLineUtcTime"]) + timedelta(
        seconds=float(clock["azimuthTimeInterval"]) * round(y)
    )
    plans: dict[str, Row] = {}
    for band, (_, cal) in zip(bands, meta, strict=True):
        name = f"measurement/iw-{band.lower()}.tiff"
        item = Measurement(name, *archive["listing"][name])
        header = _Directory(folder, archive["prefix"], item, online)
        tiles, rect = intake._plan(header, cal, halo, doc)
        plans[band] = dict(
            storage_xywh=rect,
            bound_m=_extent_m(rect, doc, center),
            tile_size=[header.tile_width, header.tile_height],
            directory=header.spans,
            tile_xy_offset_length=header.ranges(tiles),
        )
    radius = max(p["bound_m"] for p in plans.values())
    protection = intake._spatial_guard(selection, radius, halo_m)
    if protection["dependent_groups"] or radius < halo_m:
        raise ValueError("Unresolved storage dependence")
    return dict(
        archive=archive,
        plan=plans,
        protection=protection,
        pass_direction=_text(intake._xml(xml), ".//pass"),
        center_row_utc=line_time.isoformat(),
        center_offset_s=round(
            (line_time - _time(hit["midpoint_utc"])).total_seconds(), 4
        ),
        evaluation_xywh=crop,
        context_xywh=halo,
        evaluation_bound_m=crop_m,
        mapped_water_m2=round(water),
        mapped_core_m2=round(core),
    )


def _aggregate(plan: Row) -> Row:
    entries = plan["entries"]
    bands = [b for e in entries for b in e["plan"].values()]
    spans = [r for b in bands for r in b["tile_xy_offset_length"]]
    files = [
        pair[0]
        for e in entries
        for name, pair in e["archive"]["listing"].items()
        if name.startswith("measurement/")
    ]
    return dict(
        shortlist_sha256=SHORTLIST,
        private_plan_sha256=digest(plan),
        catalogue_matches=len(entries),
        passes_by_direction=Counter(e["pass_direction"] for e in entries),
        windows_by_zone=Counter(e["zone"] for e in entries),
        minimum_site_spacing_m_floor=_spacing(entries),
        max_midpoint_to_center_line_s=max(abs(e["center_offset_s"]) for e in entries),
        annotation_and_calibration_files=sum(
            len(e["archive"]["annotation_sha256"]) for e in entries
        ),
        verified_directories=len(bands),
        directory_ranges=sum(len(b["directory"]) for b in bands),
        full_measurement_bytes=sum(files),
        planned_tiles=len(spans),
        planned_compressed_tile_bytes=sum(s[-1] for s in spans),
        max_context_bound_m=max(e["protection"]["crop_bound_m"] for e in entries),
        max_storage_bound_m=max(e["protection"]["read_bound_m"] for e in entries),
        min_storage_to_protected_m_floor=min(
            e["protection"]["storage_to_protected_m_floor"] for e in entries
        ),
        mapped_water_km2=round(sum(e["mapped_water_m2"] for e in entries) / 1e6, 4),
        mapped_inner_water_km2=round(
            sum(e["mapped_core_m2"] for e in entries) / 1e6, 4
        ),
        validated_radar_water_km2=None,
        pretraining_overlap="unknown",
        imagery_authorized=False,
        measurement_tiles_requested=0,
        split_assignments=0,
    )


def plan(root: Path, *, online: bool = False) -> tuple[Row, Row]:
    """Revalidate selection before staging any metadata or planning tile ranges."""
    rows = _selection()
    region, products, catalogue = screen._catalogue(phase8gb.ROOT)
    frozen = phase8ga._read(phase8gb.RECEIPT)["local"]["search"]
    guards, protection = screen._guards(region)
    if digest(catalogue) != digest(frozen["catalogue"]) or digest(protection) != digest(
        frozen["protection"]
    ):
        raise ValueError("Catalogue or protected inventory drift")
    index = {p["Id"]: p for p in products}
    hits = [_scene(r, index[r["id"]], guards) for r in rows]
    planned = {phase8f_sources.folder(root, h) for h in hits}
    scan = _exposures((REPO_ROOT / "data", Path("D:/workspace")), planned, rows)
    cache = PublicCache(root / "catalogue", offline=not online)
    land = STRtree(phase8gb._land().values)
    entries = []
    for row, hit in zip(rows, hits, strict=True):
        record = phase8f_sources.catalogue(cache, hit["product_name"])
        if record != {k: hit["catalogue_record"][k] for k in record} or not (
            record["Online"] and record["Id"] == row["id"]
        ):
            raise ValueError("Exact catalogue lookup mismatch")
        item = _plan_one(root, hit, land, online)
        entries.append(
            dict(
                row,
                **item,
                record=record,
                catalogue_sha256=cache.receipts[-1]["sha256"],
            )
        )
    private = dict(
        schema="tritoneye.phase8gc.acquisition_plan.v1",
        entries=entries,
        shortlist_sha256=SHORTLIST,
        split=None,
        imagery_authorized=False,
    )
    return dict(_aggregate(private), local_exposure_scan=scan), private
