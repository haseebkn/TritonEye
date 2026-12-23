"""Replay historical VV/VH coverage or add up to seven days of CDSE metadata.

The three offshore search sites were chosen after exploring catalogue
footprints on a coarse grid and refining the western edge. They are repeated
geographies. This procedure reads neither pixels nor labels.
"""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import date, timedelta
from itertools import combinations
from pathlib import Path
from typing import Any

from agents.acquisition import catalogue_digest, product_id, unique_acquisitions
from agents.artifacts import REPO_ROOT, digest
from agents.historical_catalogue import catalogue_urls as catalogue_urls
from agents.navigation_expansion import _group, _pages, _stem
from agents.navigation_exposure import (
    _GUARD_M,
    _distance,
    _edge_gap,
    _gap,
    _inventory,
    _ring,
    _xy,
    proposal_radius,
)
from agents.navigation_refinement import PHASE2, PHASE2_RUN
from agents.navigation_water import check_water
from agents.public_cache import PublicCache as PublicCache
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT, _bundle, _catalogue, _footprint
from agents.public_navigation import _json as _json
from agents.track_geometry import _location, boundary_distance_m, covers

_Row = dict[str, Any]
_Point = tuple[float, float]
_Ring = tuple[_Point, ...]
_EXPANSION = "f911a139ea3a70627ac2962f45f69da888c6a78b3e43abe02635585b370f374b"
_DOC = REPO_ROOT / "docs/evidence/navigation_expansion_20261212.json"
OUTPUT = ROOT / "vv_discovery"
_RADIUS = 15_000
# Fixed survey anchors chosen for broad repeat coverage and clearance.
# Keep all repeats together by site.
_SITES: dict[str, _Point] = {
    "west": (-59.05, 45.35),
    "central": (-55.25, 45.5),
    "east": (-52.75, 45.75),
}


def _historical(area: _Row) -> tuple[dict[str, list[_Row]], list[_Row]]:
    """Bind both catalogue exports and all proposals, even uncertain edges."""
    records: dict[str, list[_Row]] = {}
    protected: list[_Row] = []
    cache = PublicCache(OUTPUT / "cache", offline=True)
    for base, path, run, loader in (
        (ROOT, PHASE2, PHASE2_RUN, _bundle),
        (ROOT / "expansion", _DOC, _EXPANSION, _pages),
    ):
        folder = base / "runs" / run
        public = json.loads(read_metadata(path))
        private = json.loads(read_metadata(folder / "private.json"))
        pages, checksum = loader(base / "catalogue.json")
        if (
            digest(public) != run
            or digest(json.loads(read_metadata(folder / "public_summary.json"))) != run
            or digest(private) != public["private_evidence_sha256"]
            or checksum != private["catalogue_bundle_sha256"]
            or digest(area) != public["area_sha256"]
            or pages.keys() != private["voyages"].keys()
        ):
            raise ValueError("Unverified historical catalogue")
        for name, page in pages.items():
            voyage = private["voyages"][name]
            items, receipts = _catalogue(page["url"], cache, page)
            if receipts != voyage["catalogue"] or name in records:
                raise ValueError("Historical query mismatch")
            records[name] = items
            for row in voyage["candidates"]:
                protected.append(row["coarse"] if run == _EXPANSION else row)
    return records, protected


def _sites(
    area: _Row, priors: list[_Row], held: list[_Ring], navigation: list[_Row]
) -> dict[str, _Row]:
    """Reject drift in previously screened sites, never silently move a disk."""
    regions = [_ring(row["geometry"]) for row in priors]
    centers = [_xy(*point) for point in _SITES.values()]
    if any(
        math.dist(a, b) <= 2 * _RADIUS + _GUARD_M for a, b in combinations(centers, 2)
    ):
        raise ValueError("Survey sites are too close")
    result = {}
    for key, (lon, lat) in _SITES.items():
        point = _xy(lon, lat)
        gaps = {
            "prior": min(_gap(point, ring) for ring in regions) - _RADIUS,
            "held_out": min(_gap(point, ring) for ring in held) - _RADIUS,
            "navigation": min(
                math.dist(point, _xy(hit["lon"], hit["lat"]))
                - proposal_radius(hit["movement_buffer_m"])
                for hit in navigation
            )
            - _RADIUS,
        }
        if not covers(area, lon, lat) or min(gaps.values()) <= _GUARD_M:
            raise ValueError("Survey site conflicts with prior exposure")
        # check_water also requires the full disk to lie inside the pinned AOI.
        water = check_water(lon, lat, _RADIUS)
        if not water["water_eligible"]:
            raise ValueError("Offshore clearance not established")
        result[key] = {
            "gap_m_floor": {k: math.floor(g) for k, g in gaps.items()},
            "water": water,
        }
    return result


def _coverage(row: _Row, held: list[_Ring]) -> set[str]:
    """Test a complete disk against an actual polygon, never its bounding box."""
    geom = row["GeoFootprint"]
    if geom["type"] == "MultiPolygon" and len(geom["coordinates"]) == 1:
        geom = {"type": "Polygon", "coordinates": geom["coordinates"][0]}
    if geom["type"] != "Polygon" or len(geom["coordinates"]) != 1:
        return set()
    ring = _ring(geom)
    points = set()
    for key, (lon, lat) in _SITES.items():
        projected = _xy(lon, lat)
        if (
            covers(geom, lon, lat)
            and boundary_distance_m(geom, lon, lat) > _RADIUS
            and _location(ring, projected) > 0
            and _edge_gap(projected, ring) > _RADIUS
        ):
            points.add(key)
    if points and any(_distance(ring, test) == 0 for test in held):
        return set()
    return points


def _eligible(
    rows: list[_Row], protected: set[str], prior: set[str], held: list[_Ring]
) -> tuple[_Row, list[_Row]]:
    """Require consensus across all aliases and variants of the same slice."""
    by_id: dict[str, _Row] = {}
    for record in rows:
        uid = product_id(record["Id"])
        if uid in by_id and (
            catalogue_digest(record) != catalogue_digest(by_id[uid])
            or record["Online"] is not by_id[uid]["Online"]
        ):
            raise ValueError("Catalogue UUID conflict")
        by_id[uid] = record
    vv = [
        item
        for item in by_id.values()
        if item["Name"].split("_")[1:4] == ["IW", "GRDH", "1SDV"]
    ]
    unique = unique_acquisitions(vv, footprint_validator=_footprint)
    groups = {_group(item) for item in vv}
    available = groups - protected - prior
    # Check every alias, including UUIDs that were not chosen as representatives.
    # An unexplained UUID match makes this batch unsafe even if its name changed.
    ids = {product_id(row["Id"]) for row in vv if _group(row) in available}
    if ids:
        _, _, checked, audit = _inventory(ids)
        if checked != prior or audit["prior_metadata_uuid_match"]:
            raise ValueError("Inconsistent exposure inventory or known catalogue UUID")
    variants: dict[str, list[_Row]] = defaultdict(list)
    intervals: dict[str, str] = {}
    for item in unique:
        key = "_".join(item["Name"].split("_")[:8])
        stem = _stem(item)
        if intervals.setdefault(key, stem) != stem:
            raise ValueError("Conflicting precise times on a native slice")
        variants[stem].append(item)
    leads: list[_Row] = []
    for items in variants.values():
        group = _group(items[0])
        if group not in available:
            continue
        aliases = [
            product_id(alias["Id"])
            for row in items
            for alias in row.get("catalogue_aliases", [row])
        ]
        if not all(by_id[uid]["Online"] is True for uid in aliases):
            continue
        common = set.intersection(*(_coverage(row, held) for row in items))
        if not common:
            continue
        # Prefer the original SAFE among unanimous variants.
        representative = min(
            items, key=lambda item: ("_COG" in item["Name"], product_id(item["Id"]))
        )
        leads.append(
            {
                "group": group,
                "sites": sorted(common),
                "representative": representative,
                "catalogue_ids": sorted(aliases),
            }
        )
    kept = {hit["group"] for hit in leads}
    totals = {
        "catalogue_records": len(by_id),
        "repeated_records": len(rows) - len(by_id),
        "vv_vh_records": len(vv),
        "confirmed_aliases_removed": len(vv) - len(unique),
        "retained_variants": len(unique),
        "slice_stems": len(variants),
        "multi_variant_stems": sum(len(v) > 1 for v in variants.values()),
        "vv_vh_datatakes": len(groups),
        "prior_inventory_datatakes": len(groups & prior),
        "navigation_proposal_datatakes": len(groups & protected),
        "excluded_distinct_datatakes": len(groups - available),
        "no_eligible_site_datatakes": len(available - kept),
        "coverage_only_datatakes": len(kept),
        "coverage_only_slices": len(leads),
        "sites_with_coverage": len({s for lead in leads for s in lead["sites"]}),
    }
    return totals, leads


def assess(
    start: date | None = None, days: int = 1, *, download: bool = False
) -> tuple[_Row, _Row]:
    """Replay the seven historical searches. Optionally add a bounded interval."""
    if not 1 <= days <= 7 or (start is None and (download or days != 1)):
        raise ValueError("Expected a start date and one to seven UTC days")
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    sources, proposals = _historical(area)
    historical = {_group(item) for records in sources.values() for item in records}
    receipts: list[_Row] = []
    extension = None
    if start is not None:
        dates = [start + timedelta(days=i) for i in range(days)]
        (url,) = catalogue_urls(dates, area)
        cache = PublicCache(OUTPUT / "cache", offline=not download)
        sources["extension"], receipts = _catalogue(url, cache, None)
        extension = {"start": start.isoformat(), "days": days}
    protected = {row["acquisition_group"] for row in proposals}
    priors, tests, prior, inventory = _inventory(set())
    held = [_ring(geom) for geom in tests]
    totals, leads = _eligible(
        [item for records in sources.values() for item in records],
        protected,
        prior,
        held,
    )
    sites = _sites(area, priors, held, proposals)
    groups = {row["group"] for row in leads}
    totals["extension_only_coverage_datatakes"] = len(groups - historical)
    for key, site in sites.items():
        subset = [row for row in leads if key in row["sites"]]
        site["datatakes"] = len({row["group"] for row in subset})
        site["slices"] = len(subset)
    private = {
        "anchors": _SITES,
        "leads": leads,
        "extension_receipts": receipts,
        "inventory_sha256": digest([priors, tests, sorted(prior)]),
    }
    public = {
        "schema": "tritoneye.navigation_vv_discovery.v1",
        "status": "coverage_only",
        "satellite_source": "Copernicus Data Space Ecosystem Sentinel-1 IW GRDH VV/VH",
        "phase2_run": PHASE2_RUN,
        "expansion_run": _EXPANSION,
        "private_evidence_sha256": digest(private),
        "extension": extension,
        "area_sha256": digest(area),
        "search_radius_m": _RADIUS,
        "separation_guard_m": _GUARD_M,
        "prior_inventory": inventory,
        "totals": totals,
        "sites": sites,
        "by_search": {
            key: len({_group(item) for item in items} & groups)
            for key, items in sources.items()
        },
        "by_year": dict(
            sorted(
                Counter(
                    {
                        row["group"]: row["representative"]["Name"].split("_")[4][:4]
                        for row in leads
                    }.values()
                ).items()
            )
        ),
        "new_vessel_matches": 0,
        "imagery_cleared": False,
        "valid_pixels_verified": False,
        "identity_verified": False,
        "split_assigned": False,
        "training_approved": False,
        "labels_admitted": 0,
    }
    return public, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--download",
        type=date.fromisoformat,
        metavar="YYYY-MM-DD",
        help="Add a public catalogue search starting on this UTC date",
    )
    mode.add_argument(
        "--verify", type=Path, help="Replay a previously saved aggregate offline"
    )
    parser.add_argument(
        "--days",
        type=int,
        choices=range(1, 8),
        help="Extend a download to this many UTC days",
    )
    args = parser.parse_args(argv)
    if args.days is not None and not args.download:
        parser.error("--days requires --download")
    try:
        expected = json.loads(read_metadata(args.verify)) if args.verify else {}
        extra = expected.get("extension")
        start = date.fromisoformat(extra["start"]) if extra else args.download
        days = extra["days"] if extra else args.days or 1
        public, private = assess(start, days, download=bool(args.download))
        run = digest(public)
        folder = OUTPUT / "runs" / run
        if args.verify and digest(expected) != run:
            raise ValueError("Discovery receipt differs from replay")
        for name, data in (("private", private), ("public_summary", public)):
            path = folder / (name + ".json")
            if args.verify:
                if digest(json.loads(read_metadata(path))) != digest(data):
                    raise ValueError("Saved evidence differs from replay")
            else:
                publish_once(path, _json(data))
        print(
            json.dumps({"run": run, "verified": bool(args.verify), **public["totals"]})
        )
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        AttributeError,
        OSError,
        ArithmeticError,
        IndexError,
    ) as exc:
        print(f"VV/VH discovery incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
