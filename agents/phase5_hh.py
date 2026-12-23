"""Collect additional native HH/HV contexts from four cached public acquisitions.

Select fixed coordinates with catalogue and shoreline metadata before reading
pixels. These are new windows in exposed swaths, never independent test scenes.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import math
import sys
from collections import Counter
from contextlib import ExitStack
from itertools import combinations, product
from pathlib import Path
from typing import Any

import numpy as np

from agents import (
    hh_hv_fresh,
    hh_hv_repeats,
    hh_hv_shoreline,
    navigation_archive,
    navigation_intake,
    navigation_vv_discovery,
)
from agents.artifacts import REPO_ROOT
from agents.artifacts import digest as digest
from agents.ingest.storage import StorageBlockedError, require_space
from agents.navigation_exposure import _GUARD_M as _GUARD_M
from agents.navigation_exposure import _xy as _xy
from agents.navigation_raster import Raster as Raster
from agents.navigation_water import check_water as check_water
from agents.navigation_window import _extent_m as _extent_m
from agents.public_cache import publish_once
from agents.public_cache import read_metadata as read_metadata
from agents.public_navigation import ROOT as ROOT
from agents.public_navigation import _json

archive = navigation_archive
repeats = hh_hv_repeats
vv = navigation_vv_discovery

fresh = hh_hv_fresh
intake = navigation_intake
shore = hh_hv_shoreline

Row = dict[str, Any]
Point = tuple[float, float]
OUTPUT = ROOT / "phase5/hh"
SUMMARY = REPO_ROOT / "docs/evidence/phase5_hh_20261212.json"
_RADIUS_M = 6000
_BANDS = ("HH", "HV")
# Sites fixed by geography and storage clearance only. No forecasting,
# radar intensity, ship observations or detector outputs select the centres.
_AVALON = {
    "trepassey": (-53.37, 46.74),
    "banks_west": (-53.50, 46.25),
    "banks_middle": (-52.70, 46.25),
    "banks_east": (-52.00, 46.25),
    "banks_north": (-51.95, 46.70),
}
_LABRADOR = {
    "labrador_southeast": (-48.5, 53.0),
    "labrador_east": (-48.5, 53.5),
    "labrador_west": (-50.5, 53.5),
    "labrador_north": (-49.5, 54.0),
    "labrador_northwest": (-50.5, 54.0),
}
_SOURCES = ("argentia", *repeats.SITES, "ocean")


def _source(key: str) -> tuple[Path, Row, Row]:
    """Verify full cached objects against pinned single-part bucket listings."""
    if key in repeats.SITES:
        folder = repeats.OUTPUT / key
        receipt = repeats.audit(key)
        choice = repeats._selection(key)
        catalogue = repeats._CATALOGUES[key][1]
    else:
        folder = fresh.OUTPUT / key
        receipt = fresh.audit(key)
        choice = fresh._selection(key)
        catalogue = fresh.CATALOGUE
    if receipt["missing"] or len(receipt["source_sha256"]) != 6:
        raise ValueError("All six original source objects required")
    hit = choice["candidate"]
    if key != "ocean":
        repeats._orbit(folder, hit["product_name"])
    if choice["bands"] != list(_BANDS):
        raise ValueError("Unexpected native pair")
    return (
        folder,
        choice,
        {
            "product_name": hit["product_name"],
            "catalogue_sha256": catalogue,
            "source_sha256": receipt["source_sha256"],
            "source_bytes": receipt["source_bytes"],
            "source_url": receipt["source_url"],
            "original_selection": "navigation" if key == "ocean" else "terminal",
        },
    )


def _plan_scene(key: str, folder: Path, choice: Row) -> list[Row]:
    """Inspect geolocation, LUTs and TIFF directories. Decode no tiles."""
    original = choice["candidate"]
    meta, cals = zip(
        *(intake._metadata(folder, original, b) for b in _BANDS), strict=True
    )
    rows = []
    with ExitStack() as stack:
        rasters = [
            stack.enter_context(Raster(folder / f"measurement/iw-{b.lower()}.tiff"))
            for b in _BANDS
        ]
        for site, point in (_LABRADOR if key == "ocean" else _AVALON).items():
            hit = {**original, "lon": point[0], "lat": point[1]}
            selected = {**choice, "candidate": hit, "radius_m": _RADIUS_M}
            doc, x, y = intake._locate(meta[0], meta[1], hit)
            window = [math.floor(x + 0.5) - 256, math.floor(y + 0.5) - 256, 512, 512]
            plans = [
                intake._plan(t, c, window, doc)
                for t, c in zip(rasters, cals, strict=True)
            ]
            center = _xy(*point)
            read = max(_extent_m(ext, doc, center) for _, ext in plans)
            crop = _extent_m(window, doc, center)
            guard = intake._spatial_guard(selected, read, crop)
            if guard["dependent_groups"]:
                raise ValueError("Additional proposal inside storage clearance")
            month = int(hit["start_utc"][5:7])
            if month not in (8, 12):
                raise ValueError("Unexpected acquisition month")
            rows.append(
                {
                    "site": site,
                    "geographic_group": site,
                    "parent_site": "ocean" if key == "ocean" else "argentia",
                    "parent_acquisition_exposed": True,
                    "source": key,
                    "acquisition_group": hit["acquisition_group"],
                    "start_utc": hit["start_utc"],
                    "end_utc": hit["end_utc"],
                    "season": "summer" if month == 8 else "winter",
                    "setting": "harbour" if site == "trepassey" else "offshore",
                    "center_lon_lat": list(point),
                    "bands": list(_BANDS),
                    "window": window,
                    "read_windows": [ext for _, ext in plans],
                    "tiles": [sorted(map(list, tiles)) for tiles, _ in plans],
                    "guard": guard,
                    "split": "unassigned",
                    "file": f"{key}_{site}.npy",
                }
            )
    return rows


def _separate(rows: list[Row], previous: list[Point]) -> int:
    """Keep the entire storage envelope clear of other sites and previous reads.

    Reserve the upper limit of 20 km around each earlier intake and all
    three VV/VH anchors. Only exact same-site revisits can share geography.
    """

    def point(row: Row) -> Point:
        return _xy(*row["center_lon_lat"])

    def radius(row: Row) -> int:
        return int(row["guard"]["read_bound_m"])

    clearance = min(
        math.dist(point(row), _xy(*old)) - radius(row) - 20000
        for row in rows
        for old in previous
    )
    for a, b in combinations(rows, 2):
        if a["site"] == b["site"]:
            if point(a) != point(b) or a["acquisition_group"] == b["acquisition_group"]:
                raise ValueError("Inconsistent repeat site")
            continue
        gap = math.dist(point(a), point(b)) - radius(a) - radius(b)
        clearance = min(clearance, gap)
    if math.floor(clearance) <= _GUARD_M:
        raise ValueError("Insufficient separation from prior or adjacent storage")
    return math.floor(clearance)


def _shoreline(rows: list[Row], folders: dict[str, Path]) -> Row:
    """Check the full offshore disk and actual land/water mix at the harbour."""
    points: list[Point] = []
    for row in rows:
        if row["setting"] == "harbour":
            raw = read_metadata(folders[row["source"]] / "annotation/iw-hh.xml")
            x, y = row["window"][:2]
            points.extend(
                shore.locate(raw, y + j, x + i)
                for i, j in product((96, 256, 416), repeat=2)
            )
    land, _ = shore._mask(points)
    counts = [int(samples.sum()) for samples in land.reshape(-1, 9)]
    if len(counts) != 3 or any(n == 0 or n == 9 for n in counts):
        raise ValueError("Expected mixed shoreline on all three harbour visits")
    water = {}
    for row in rows:
        site = row["site"]
        if row["setting"] == "offshore" and site not in water:
            screen = check_water(*row["center_lon_lat"], _RADIUS_M)  # type: ignore[call-arg]
            if not screen["water_eligible"]:
                raise ValueError("Insufficient offshore clearance")
            water[site] = screen
    return {"harbour_land_samples_of_nine": counts, "offshore": water}


def plan() -> tuple[Row, dict[str, Path], dict[str, Row]]:
    sources, folders, choices = {}, {}, {}
    rows = []
    for key in _SOURCES:
        folder, choice, sources[key] = _source(key)
        choices[key] = choice
        folders[key] = folder
        rows.extend(_plan_scene(key, folder, choice))
    primary = intake._selection("M184", archive.select()["M184"])
    previous = [
        (v["candidate"]["lon"], v["candidate"]["lat"])
        for v in (primary, *choices.values())
    ]
    minimum = _separate(rows, [*previous, *vv._SITES.values()])
    return (
        {
            "schema": "tritoneye.phase5_hh.v1",
            "sources": sources,
            "min_additional_clearance_m_floor": minimum,
            "shoreline": _shoreline(rows, folders),
            "windows": rows,
            "labels_admitted": 0,
            "training_approved": False,
            "accuracy_truth_admitted": False,
            "operational_alerts": 0,
        },
        folders,
        choices,
    )


def _crop(row: Row, folder: Path, choice: Row) -> bytes:
    """Revalidate native tile layout before each constrained read."""
    arrays, stats = [], {}
    x, y = row["window"][:2]
    for i, band in enumerate(_BANDS):
        meta, cal = intake._metadata(folder, choice["candidate"], band)
        with Raster(folder / f"measurement/iw-{band.lower()}.tiff") as raster:
            tiles, ext = intake._plan(raster, cal, row["window"], meta)
            if (
                ext != row["read_windows"][i]
                or sorted(map(list, tiles)) != row["tiles"][i]
            ):
                raise ValueError("Changed native tile plan")
            dn = np.asarray(
                raster.read_window(*row["window"], allowed_tiles=tiles), dtype=np.uint16
            )
        db, stats[band] = intake._calibrate(dn, cal, x, y)
        if stats[band]["valid_pixels"] != 512**2:
            raise ValueError("Incomplete crop coverage")
        arrays.append(db)
    values = np.ascontiguousarray(arrays, dtype="<f4")
    buf = io.BytesIO()
    np.save(buf, values, allow_pickle=False)
    payload = buf.getvalue()
    row.update(
        calibration=stats,
        sigma0_sha256=hashlib.sha256(values.tobytes()).hexdigest(),
        file_sha256=hashlib.sha256(payload).hexdigest(),
    )
    return payload


def _summary(private: Row) -> Row:
    rows = private["windows"]
    stats = [b for r in rows for b in r["calibration"].values()]
    return {
        "schema": private["schema"],
        "private_sha256": digest(private),
        "plan_sha256": private["plan_sha256"],
        "windows": len(rows),
        "sites": len({r["site"] for r in rows}),
        "acquisitions_reused": len({r["acquisition_group"] for r in rows}),
        "new_acquisitions": 0,
        "source_objects_verified": sum(
            len(s["source_sha256"]) for s in private["sources"].values()
        ),
        "navigation_selected_parent_windows": sum(
            r["parent_site"] == "ocean" for r in rows
        ),
        "season_setting": dict(Counter(f"{r['season']}_{r['setting']}" for r in rows)),
        "split": "unassigned",
        "minimum_storage_clearance_m_floor": min(
            private["min_additional_clearance_m_floor"],
            *(r["guard"]["storage_to_protected_m_floor"] for r in rows),
        ),
        "bands_checked": len(stats),
        "valid_band_samples": sum(b["valid_pixels"] for b in stats),
        "calibration_checks": sum(b["checked_pixels"] for b in stats),
        "max_difference_db": max(b["max_difference_db"] for b in stats),
        "labels_admitted": 0,
        "training_approved": False,
        "accuracy_truth_admitted": False,
        "operational_alerts": 0,
    }


def _save(path: Path, data: bytes, verify: bool) -> None:
    if path.resolve() != path.absolute() or path.is_symlink():
        raise ValueError("Unsafe Phase 5 cache path")
    if verify:
        if read_metadata(path) != data:
            raise ValueError(f"Phase 5 replay mismatch in {path.name}")
    else:
        publish_once(path, data)


def run(*, verify: bool, plan_only: bool = False) -> Row:
    private, folders, choices = plan()
    seal = digest(private)
    if plan_only:
        return {"plan_sha256": seal, "windows": len(private["windows"]), "decoded": 0}
    if not verify:
        require_space(ROOT, (len(private["windows"]) * 3 + 1) * 1024**2, phase="HH/HV")
    _save(OUTPUT / "plan.json", _json(private), verify)
    private["plan_sha256"] = seal
    for row in private["windows"]:
        key = row["source"]
        payload = _crop(row, folders[key], choices[key])
        _save(OUTPUT / row["file"], payload, verify)
    summary = _summary(private)
    _save(OUTPUT / "private.json", _json(private), verify)
    _save(SUMMARY, _json(summary), verify)
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args(argv)
    try:
        print(json.dumps(run(verify=args.verify, plan_only=args.plan), sort_keys=True))
        return 0
    except (KeyError, TypeError, ValueError, OSError, StorageBlockedError) as exc:
        print(f"HH/HV expansion refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
