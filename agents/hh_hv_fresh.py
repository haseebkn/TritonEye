"""Offline intake for two previously unseen HH/HV development windows.

The CLI stages and hashes opaque objects only. prepare() checks both native
grids, crops and full storage envelopes before decoding either band's pixels.
No model outputs, independent labels, allocation or alert decisions here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Any

import numpy as np

from agents import navigation_archive, navigation_intake
from agents.acquisition import native_acquisition_group
from agents.ingest.storage import StorageBlockedError
from agents.navigation_exposure import _GUARD_M, _xy
from agents.navigation_measurements import Measurement, _local
from agents.navigation_raster import Raster
from agents.navigation_window import _extent_m
from agents.public_cache import read_metadata
from agents.public_navigation import ROOT

archive = navigation_archive
intake = navigation_intake

Row = dict[str, Any]
Manifest = tuple[str, dict[str, Measurement]]
OUTPUT = ROOT / "hh_fresh" / "v1"
CATALOGUE = "9e786ef1050ec024e4229752ffab10dace925f02af983446bebb5f2e4a26a93b"
# Coordinates of the ticket terminal, independent of ship observations.
TERMINAL = "https://www.marineatlantic.ca/sailing-information/terminals/argentia-nl"
ARGENTIA = (-(53 + 59 / 60 + 33 / 3600), 47 + 17 / 60 + 25 / 3600)
NAMES = {
    "argentia": (
        "S1A_IW_GRDH_1SDH_20220823T094223_20220823T094248_044678_055577_479A.SAFE"
    ),
    "ocean": "S1A_IW_GRDH_1SDH_20220830T093215_20220830T093240_044780_0558F0_4060.SAFE",
}
# Public bucket observations on 12 December 2026. The single-part ETags
# are checked as MD5 against each supplied file. Record SHA-256 separately.
_KEYS = (
    "annotation/calibration/calibration-iw-hh.xml",
    "annotation/calibration/calibration-iw-hv.xml",
    "annotation/iw-hh.xml",
    "annotation/iw-hv.xml",
    "measurement/iw-hh.tiff",
    "measurement/iw-hv.tiff",
)
_LISTINGS = {
    "argentia": (
        (1011703, "1501c04d1fd3b4ee519e509b6b6b551b"),
        (1011703, "4a8cc2880709abcf119485d437160cfb"),
        (1695152, "08135b9385e1457bb72a85c93b384c16"),
        (1696031, "5dd449cb36aa6674c5008393d764ca2f"),
        (529152474, "dd3441f016222c8adf5a5d4c3095e19d"),
        (456719129, "d9db8b3e52a16d478f884132fa2dac0e"),
    ),
    "ocean": (
        (1017966, "8ed5add8979dd644f5c3fa103eca213d"),
        (1017966, "13c7054003f6dccc6e46aaa1e00927d7"),
        (1751607, "bf3c075fe2bc139e27ea15b5a903eb7f"),
        (1752640, "1f85fce523a698d89574bb6f90317889"),
        (537968344, "4b0f5b304dfccb15c1884163118cfc1d"),
        (423425362, "7dc7864029fde182dbc1bff118b42e2d"),
    ),
}


def _manifest(site: str) -> Manifest:
    if site not in NAMES:
        raise ValueError("Unexpected fresh HH/HV site")
    prefix = archive._prefix(NAMES[site], "DH")
    listing = dict(zip(_KEYS, _LISTINGS[site], strict=True))
    archive._validate(prefix, listing)
    return prefix, {k: Measurement(k, size, tag) for k, (size, tag) in listing.items()}


def stage(paths: list[Path]) -> None:
    _stage(paths, OUTPUT, {s: _manifest(s) for s in NAMES})


def _stage(paths: list[Path], output: Path, manifests: dict[str, Manifest]) -> None:
    """Accept mixed batches and browser suffixes without trusting filenames."""
    objects = {
        f"{site}/{k}": v
        for site, (_, files) in manifests.items()
        for k, v in files.items()
    }
    for key, path in intake._identify(paths, objects).items():
        site = key.split("/", 1)[0]
        intake._stage(output / site, manifests[site][0], objects[key], path)


def audit(site: str) -> Row:
    return _audit(site, OUTPUT, _manifest(site))


def _audit(site: str, output: Path, manifest: Manifest) -> Row:
    prefix, objects = manifest
    hashes = {}
    missing = []
    for key, item in objects.items():
        try:
            hashes[key] = _local(intake._target(output / site, key), item)
        except FileNotFoundError:
            missing.append(key)
    return {
        "site": site,
        "source_sha256": hashes,
        "missing": missing,
        "source_bytes": sum(objects[k].size for k in hashes),
        "source_url": f"https://{archive.HOST}/{prefix}",
        "pixels_decoded": 0,
    }


def _selection(site: str) -> Row:
    prefix, _ = _manifest(site)
    return _catalogue_selection(
        NAMES[site],
        ROOT / "expansion/catalogue.json",
        CATALOGUE,
        ocean_prefix=prefix if site == "ocean" else None,
    )


def _catalogue_selection(
    name: str, catalogue: Path, expected: str, *, ocean_prefix: str | None = None
) -> Row:
    """Bind original and COG aliases and the image-independent centres."""
    raw = read_metadata(catalogue)
    if hashlib.sha256(raw).hexdigest() != expected:
        raise ValueError("Unexpected source catalogue")
    group = native_acquisition_group(name)
    rows = [
        r
        for page in json.loads(raw)
        for r in page["page"]["value"]
        if native_acquisition_group(r["Name"]) == group
    ]
    (record,) = [r for r in rows if r["Name"] == name]
    ids = sorted({r["Id"] for r in rows})
    if ocean_prefix is not None:
        selection = intake._selection("M184", ocean_prefix)
        if selection["candidate"]["product_id"] != record["Id"] or not set(
            selection["ids"]
        ).issubset(ids):
            raise ValueError("Changed M184 acquisition")
        return {**selection, "ids": ids}
    return {
        "candidate": {
            "product_id": record["Id"],
            "product_name": name,
            "catalogue_record": record,
            "lon": ARGENTIA[0],
            "lat": ARGENTIA[1],
            "acquisition_group": group,
            "start_utc": record["ContentDate"]["Start"],
            "end_utc": record["ContentDate"]["End"],
        },
        "bands": ["HH", "HV"],
        "ids": ids,
        "radius_m": 6000,
    }


def _guard(site: str, selection: Row, read_bound: int, crop_bound: int) -> Row:
    """All sites keep the geographic controls. Only ocean requires open water."""
    if site == "ocean":
        result = intake._guard(selection, read_bound, crop_bound)
    elif site == "argentia":
        result = intake._spatial_guard(selection, read_bound, crop_bound)
        result["purpose"] = "mixed_land_water_harbour"
    else:
        raise ValueError("Unknown study area")
    # Prior study bounded both exposures below 20 km. Reserve the same
    # conservative radius around the other new centre before either read.
    prior = [
        intake._selection(s, p)
        for s, p in archive.select().items()
        if s in {"M184", "central"}
    ]
    other = _selection("ocean" if site == "argentia" else "argentia")

    def point(r: Row) -> tuple[float, float]:
        return _xy(r["candidate"]["lon"], r["candidate"]["lat"])

    clearance = math.floor(
        min(math.dist(point(selection), point(r)) for r in [*prior, other])
        - 20000
        - read_bound
    )
    if clearance <= _GUARD_M:
        raise ValueError("New storage overlaps a prior or paired read")
    result["other_intake_clearance_m_floor"] = clearance
    return result


def prepare(site: str) -> tuple[Row, np.ndarray[Any, Any]]:
    receipt = audit(site)
    if receipt["missing"]:
        raise ValueError("Six verified source objects required")
    return _calibrated_crop(site, OUTPUT / site, _selection(site), receipt, CATALOGUE)


def _calibrated_crop(
    site: str,
    folder: Path,
    chosen: Row,
    receipt: Row,
    catalogue_sha256: str,
    *,
    offset: tuple[int, int] = (0, 0),
) -> tuple[Row, np.ndarray[Any, Any]]:
    """Check every bound before decoding the preselected 512 x 512 crop.

    A nonzero offset moves the window origin by whole pixels so that a
    track-selected centre need not sit at the image centre. The default
    reproduces every earlier crop exactly.
    """
    dx, dy = offset
    if type(dx) is not int or type(dy) is not int or max(abs(dx), abs(dy)) > 200:
        raise ValueError("Crop offset must be whole pixels within 200")
    hit = chosen["candidate"]
    bands = chosen["bands"]
    meta, cals = zip(*(intake._metadata(folder, hit, b) for b in bands), strict=True)
    doc, col, row = intake._locate(meta[0], meta[1], hit)
    center = _xy(hit["lon"], hit["lat"])
    x, y = math.floor(col + 0.5) - 256 + dx, math.floor(row + 0.5) - 256 + dy
    window = [x, y, 512, 512]
    arrays = []
    stats = {}
    with ExitStack() as stack:
        files = [
            stack.enter_context(Raster(folder / "measurement" / f"iw-{b.lower()}.tiff"))
            for b in bands
        ]
        plans = [
            intake._plan(t, c, window, doc) for t, c in zip(files, cals, strict=True)
        ]
        read_bound = max(_extent_m(extent, doc, center) for _, extent in plans)
        guard = _guard(site, chosen, read_bound, _extent_m(window, doc, center))
        for b, t, c, (tiles, _) in zip(bands, files, cals, plans, strict=True):
            dn = np.asarray(
                t.read_window(*window, allowed_tiles=tiles), dtype=np.uint16
            )
            db, stats[b] = intake._calibrate(dn, c, x, y)
            arrays.append(db)
    values = np.ascontiguousarray(arrays, dtype="<f4")
    extra = {"offset_px": [dx, dy]} if offset != (0, 0) else {}
    return {
        **extra,
        **{
            k: hit[k]
            for k in (
                "product_id",
                "product_name",
                "acquisition_group",
                "start_utc",
                "end_utc",
            )
        },
        "site": site,
        "window": window,
        "source_sha256": receipt["source_sha256"],
        "source_url": receipt["source_url"],
        "source_bytes": receipt["source_bytes"],
        "annotation": str(folder / "annotation/iw-hh.xml"),
        "center_lon_lat": [hit["lon"], hit["lat"]],
        "center_source": TERMINAL if site == "argentia" else "M184 navigation midpoint",
        "catalogue_sha256": catalogue_sha256,
        "guard": guard,
        "bands": bands,
        "read_windows": [extent for _, extent in plans],
        "calibration": stats,
        "sigma0_sha256": hashlib.sha256(values.tobytes()).hexdigest(),
        "labels_admitted": 0,
        "operational_alerts": 0,
        "training_approved": False,
    }, values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--import-files", type=Path, nargs="+")
    mode.add_argument("--audit", action="store_true")
    mode.add_argument("--urls", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.urls:
            print(
                json.dumps(
                    [
                        f"https://{archive.HOST}/{_manifest(s)[0]}{k}"
                        for s in NAMES
                        for k in _KEYS
                    ]
                )
            )
            return 0
        if args.import_files:
            stage(args.import_files)
        results = [audit(site) for site in NAMES]
        print(json.dumps(results))
        return 2 if any(row["missing"] for row in results) else 0
    except (IndexError, TypeError, ValueError, OSError, StorageBlockedError) as exc:
        print(f"Fresh intake refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
