"""Find historical Sentinel-1 footprint overlaps for public navigation voyages.

Run from the project root with python -m agents.public_navigation.
No AIS, imagery, credentials, model or project GIS environment required.
"""

import argparse
import hashlib
import json
import sys
from datetime import date
from itertools import pairwise
from pathlib import Path
from typing import Any

from agents.acquisition import native_acquisition_group, product_id, unique_acquisitions
from agents.artifacts import REPO_ROOT, digest
from agents.historical_catalogue import fetch_catalogue, voyage_url
from agents.public_cache import PublicCache, publish_once, read_metadata
from agents.public_tracks import (
    SOURCES,
    Fix,
    Source,
    normalize_html,
    parse_matrix,
    parse_track,
)
from agents.track_geometry import boundary_distance_m, covers, validate_geometry
from agents.voyage_overlap import (
    FIX_TIME_ALLOWANCE_S,
    MAX_BRACKET_S,
    MAX_SPEED_M_S,
    screen,
)

ROOT = REPO_ROOT / "data/public_navigation"
AREA = REPO_ROOT / "configs/aois/newfoundland_labrador.geojson"
# 12 minutes at 15 m/s is 10.8 km. Include nearby fixes when choosing search
# dates, then require the estimated midpoint itself to be within the polygon.
SEARCH_MARGIN_M = 15_000


def _json(data: Any) -> bytes:
    return (json.dumps(data, indent=2, sort_keys=True, allow_nan=False) + "\n").encode()


def _footprint(value: Any) -> bool:
    # Fail the entire screen if even one alias has an invalid footprint.
    validate_geometry(value)
    return True


def _track(
    voyage: str,
    source: Source,
    cache: PublicCache,
    matrix_dir: Path | None,
    textfile: bool,
) -> tuple[list[Fix], dict[str, Any]]:
    html_url = source.url.replace("format=textfile", "format=html&full=yes")
    if matrix_dir is not None:
        data = read_metadata(matrix_dir / f"{voyage}.tsv")
        receipt = {
            "method": "normalized_html_matrix",
            "url": html_url,
            "sha256": hashlib.sha256(data).hexdigest(),
            "bytes": len(data),
        }
    elif textfile:
        return parse_track(cache.fetch(source.url), source), cache.receipts[-1]
    else:
        data = normalize_html(cache.fetch(html_url), source)
        receipt = cache.receipts[-1]
    return parse_matrix(data, source), receipt


def _bundle(path: Path) -> tuple[dict[str, dict[str, Any]], str]:
    """One complete, browser-rendered OData result per voyage, never HTTP bytes."""
    raw = read_metadata(path)
    rows = json.loads(raw)
    if not isinstance(rows, list):
        raise ValueError("Expected a catalogue bundle")
    pages: dict[str, dict[str, Any]] = {}
    for row in rows:
        if (
            not isinstance(row, dict)
            or set(row) != {"voyage", "url", "page"}
            or not isinstance(row["voyage"], str)
            or row["voyage"] not in SOURCES
            or row["voyage"] in pages
        ):
            raise ValueError("Invalid or repeated voyage in catalogue bundle")
        pages[row["voyage"]] = row
    if pages.keys() != SOURCES.keys():
        raise ValueError("Incomplete voyage bundle")
    return pages, hashlib.sha256(raw).hexdigest()


def _catalogue(
    url: str, cache: PublicCache, page: dict[str, Any] | None
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if page is None:
        first = len(cache.receipts)
        rows = fetch_catalogue(url, cache.fetch)
        return rows, cache.receipts[first:]

    def replay(request: str) -> bytes:
        if page is None or request != url or page["url"] != request:
            raise ValueError("Missing or mismatched catalogue query in bundle")
        return _json(page["page"])

    return fetch_catalogue(url, replay), [
        {
            "url": url,
            "method": "browser_rendered_json",
            "page_sha256": digest(page["page"]),
        }
    ]


def _coverage(fixes: list[Fix], area: dict[str, Any]) -> tuple[list[date], int]:
    days: set[date] = set()
    inside = 0
    for fix in fixes:
        here = covers(area, fix.lon, fix.lat)
        inside += int(here)
        if here or boundary_distance_m(area, fix.lon, fix.lat) <= SEARCH_MARGIN_M:
            days.add(fix.time.date())
    return sorted(days), inside


def collect(
    cache: PublicCache,
    *,
    matrix_dir: Path | None = None,
    catalogue_bundle: Path | None = None,
    textfile: bool = False,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Return the aggregate and the local evidence only after all sources pass."""
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    validate_geometry(area)
    pages, bundle_hash = _bundle(catalogue_bundle) if catalogue_bundle else ({}, None)
    voyages: dict[str, Any] = {}
    local: dict[str, Any] = {}
    datatakes: set[str] = set()
    candidates: set[str] = set()
    by_pol: dict[str, set[str]] = {"VV/VH": set(), "HH/HV": set(), "single": set()}
    for voyage, source in SOURCES.items():
        fixes, track_receipt = _track(voyage, source, cache, matrix_dir, textfile)
        days, inside = _coverage(fixes, area)
        rows, receipts = _catalogue(voyage_url(days, area), cache, pages.get(voyage))
        products = unique_acquisitions(rows, footprint_validator=_footprint)
        counts, hits = screen(fixes, products, area)
        for product in products:
            group = native_acquisition_group(product["Name"])
            if group is None:
                raise ValueError("Missing acquisition group")
            datatakes.add(group)
        selected = {product_id(product["Id"]): product for product in products}
        for hit in hits:
            group_id = hit["acquisition_group"]
            candidates.add(group_id)
            by_pol[hit["polarization"]].add(group_id)
            hit["catalogue_record"] = selected[hit["product_id"]]
        voyages[voyage] = {
            "doi": source.doi,
            "attribution": source.attribution,
            "license": source.license,
            "fixes": len(fixes),
            "fixes_in_region": inside,
            "max_gap_seconds": max(
                int((b.time - a.time).total_seconds()) for a, b in pairwise(fixes)
            ),
            "catalogue_records": len(rows),
            "aliases_removed": len(rows) - len(products),
            **counts,
        }
        local[voyage] = {
            "navigation": track_receipt,
            "catalogue": receipts,
            "candidates": hits,
        }
    totals: dict[str, Any] = {
        field: sum(v[field] for v in voyages.values())
        for field in (
            "fixes",
            "fixes_in_region",
            "catalogue_records",
            "aliases_removed",
            "slices",
            "candidate_slices",
            "interior",
            "uncertain_edge",
            "possible_edge",
        )
    }
    totals.update(
        datatakes=len(datatakes),
        candidate_datatakes=len(candidates),
        candidate_datatakes_by_polarization={k: len(v) for k, v in by_pol.items()},
    )
    private = {"catalogue_bundle_sha256": bundle_hash, "voyages": local}
    summary = {
        "schema": "tritoneye.public_navigation.v1",
        "status": "metadata_only",
        "source_type": "ship_navigation",
        "satellite_source": "Copernicus Data Space Ecosystem Sentinel-1 IW GRDH",
        "area_sha256": digest(area),
        "private_evidence_sha256": digest(private),
        "max_bracket_seconds": MAX_BRACKET_S,
        "max_speed_m_s": MAX_SPEED_M_S,
        "fix_time_allowance_seconds": FIX_TIME_ALLOWANCE_S,
        "search_margin_m": SEARCH_MARGIN_M,
        "valid_pixels_verified": False,
        "identity_verified": False,
        "training_approved": False,
        "labels_admitted": 0,
        "totals": totals,
        "voyages": voyages,
    }
    return summary, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    connection = parser.add_mutually_exclusive_group()
    connection.add_argument(
        "--offline", action="store_true", help="Never use the network"
    )
    connection.add_argument(
        "--refresh", action="store_true", help="Fetch new responses"
    )
    tracks = parser.add_mutually_exclusive_group()
    tracks.add_argument("--matrix-dir", type=Path, help="Pinned <voyage>.tsv matrices")
    tracks.add_argument(
        "--textfile", action="store_true", help="Use PANGAEA text exports"
    )
    parser.add_argument("--catalogue-bundle", type=Path, help="Replay rendered pages")
    parser.add_argument("--verify", type=Path, help="Compare a saved summary offline")
    args = parser.parse_args(argv)
    if args.refresh and (args.matrix_dir or args.catalogue_bundle or args.verify):
        parser.error("--refresh requires live sources and cannot verify a saved run")
    try:
        cache = PublicCache(
            ROOT / "cache",
            offline=args.offline or bool(args.verify),
            refresh=args.refresh,
        )
        summary, private = collect(
            cache,
            matrix_dir=args.matrix_dir,
            catalogue_bundle=args.catalogue_bundle,
            textfile=args.textfile,
        )
        run = digest(summary)
        if args.verify:
            if digest(json.loads(read_metadata(args.verify))) != run:
                raise ValueError("Saved public summary differs from replay")
        else:
            folder = ROOT / "runs" / run
            publish_once(folder / "private.json", _json(private))
            publish_once(folder / "public_summary.json", _json(summary))
        print(
            json.dumps({"run": run, "verified": bool(args.verify), **summary["totals"]})
        )
        return 0
    except (OSError, ValueError, KeyError, IndexError, TypeError, OverflowError) as exc:
        print(
            f"Navigation screen incomplete ({exc}). No result issued.", file=sys.stderr
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
