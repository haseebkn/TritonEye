"""Verified intake for two same-orbit Argentia HH/HV return visits.

The 2022 and 2023 crops share a geographic group. They are comparison
windows for research and cannot serve as independent validation scenes.
"""

from __future__ import annotations

import argparse
import json
import sys
from http.client import HTTPException
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_fresh as fresh
from agents import navigation_archive, navigation_intake
from agents.artifacts import REPO_ROOT, digest
from agents.hh_hv_native import _text, _xml
from agents.ingest.storage import StorageBlockedError
from agents.navigation_measurements import Measurement as Measurement
from agents.public_cache import read_metadata
from agents.public_navigation import ROOT

archive = navigation_archive
intake = navigation_intake

Row = dict[str, Any]
CONFIG = REPO_ROOT / "configs/candidates/hh_hv_repeats_v1.json"
INVENTORY_SHA256 = "8339307d71bd07c9a48ee2d89ae7f47d5f267d9a71e58f0291cd614902e85bc6"
OUTPUT = ROOT / "hh_repeats" / "v1"
_CATALOGUES = {
    "summer_2023": ("expansion/catalogue.json", fresh.CATALOGUE),
    "december_2023": (
        "catalogue.json",
        "cdeecf474a33c4aad15d308ae75b324e951481c0aeb345bd9b288cf5188e13d2",
    ),
}
SITES = tuple(_CATALOGUES)


def _entry(site: str) -> Row:
    inventory = json.loads(read_metadata(CONFIG))
    if site not in SITES or digest(inventory) != INVENTORY_SHA256:
        raise ValueError("Unknown repeat or changed Argentia inventory")
    row: Row = inventory[site]
    return row


def _manifest(site: str) -> fresh.Manifest:
    row = _entry(site)
    prefix = archive._prefix(row["name"], "DH")
    archive._validate(prefix, row["files"])
    return prefix, {
        key: Measurement(key, size, tag) for key, (size, tag) in row["files"].items()
    }


def stage(paths: list[Path]) -> None:
    """Identify opaque downloads by length and single-part ETag, never by name."""
    fresh._stage(paths, OUTPUT, {s: _manifest(s) for s in SITES})


def download() -> None:
    """Fetch only the twelve pinned public objects. Verify and reuse cached files."""
    for site in SITES:
        prefix, files = _manifest(site)
        for item in files.values():
            intake._stage(OUTPUT / site, prefix, item, None)


def audit(site: str | None = None) -> Row:
    """Report incomplete acquisitions without opening either raster."""
    if site is None:
        return {s: audit(s) for s in SITES}
    return fresh._audit(site, OUTPUT, _manifest(site))


def _selection(site: str) -> Row:
    name = _entry(site)["name"]
    source, expected = _CATALOGUES[site]
    return fresh._catalogue_selection(name, ROOT / source, expected)


def _orbit(folder: Path, name: str) -> Row:
    """Require the same S1A track and direction in both verified annotations."""
    for band in ("hh", "hv"):
        root = _xml(folder / f"annotation/iw-{band}.xml")
        mission = _text(root, "adsHeader/missionId")
        absolute = int(_text(root, "adsHeader/absoluteOrbitNumber"))
        direction = _text(root, "generalAnnotation/productInformation/pass").upper()
        # Sentinel-1A relative orbit numbers repeat every 175 absolute orbits.
        relative = (absolute - 73) % 175 + 1
        if (
            mission != "S1A"
            or absolute != int(name.split("_")[6])
            or relative != 156
            or direction != "DESCENDING"
        ):
            raise ValueError("Incompatible Argentia repeat orbit or direction")
    return {"relative_orbit_number": relative, "orbit_direction": direction}


def prepare(site: str) -> tuple[Row, np.ndarray[Any, Any]]:
    """Verify all six files, track, native grid and storage bounds before reads."""
    receipt = audit(site)
    if receipt["missing"]:
        raise ValueError("Six verified source objects required")
    chosen = _selection(site)
    folder = OUTPUT / site
    orbit = _orbit(folder, chosen["candidate"]["product_name"])
    info, image = fresh._calibrated_crop(
        "argentia", folder, chosen, receipt, _CATALOGUES[site][1]
    )
    return {
        **info,
        **orbit,
        "site": site,
        "geographic_group": "argentia",
        "inventory_sha256": INVENTORY_SHA256,
    }, image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--urls", action="store_true")
    mode.add_argument(
        "--download",
        action="store_true",
        help="Fetch missing public objects (up to 2 GB)",
    )
    mode.add_argument("--import-files", type=Path, nargs="+")
    mode.add_argument("--audit", action="store_true")
    args = parser.parse_args(argv)
    try:
        if args.urls:
            urls: list[str] = []
            for site in SITES:
                prefix, objects = _manifest(site)
                urls.extend(f"https://{archive.HOST}/{prefix}{key}" for key in objects)
            print(json.dumps(urls))
            return 0
        if args.import_files:
            stage(args.import_files)
        if args.download:
            download()
        results = audit()
        print(json.dumps(results, sort_keys=True))
        return 2 if any(r["missing"] for r in results.values()) else 0
    except (
        IndexError,
        TypeError,
        ValueError,
        OSError,
        HTTPException,
        StorageBlockedError,
    ) as exc:
        print(f"Argentia repeat intake refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
