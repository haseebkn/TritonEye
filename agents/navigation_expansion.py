"""Screen additional public voyages and verify every candidate at one second.

Use the local expansion/catalogue.json bundle by default. --download opts in
to public archive and catalogue requests. Only public_summary.json is public.
"""

import argparse
import hashlib
import json
import math
import sys
from bisect import bisect_left
from collections import Counter, defaultdict
from itertools import combinations, product
from pathlib import Path
from typing import Any
from zipfile import BadZipFile

from agents.acquisition import (
    catalogue_digest,
    native_acquisition_group,
    product_id,
    unique_acquisitions,
)
from agents.ais_validation import parse_utc
from agents.artifacts import digest
from agents.expansion_tracks import (
    TRACKS as TRACKS,
)
from agents.expansion_tracks import (
    ensure_track,
    has_direct_coverage,
    read_track,
)
from agents.historical_catalogue import voyage_url as voyage_url
from agents.ingest.storage import STORAGE_BLOCKED_EXIT, StorageBlockedError
from agents.mastertrack import bracket
from agents.navigation_exposure import _GUARD_M, _xy, check_exposure, proposal_radius
from agents.navigation_refinement import PHASE2_RUN as PHASE2_RUN
from agents.navigation_refinement import _inputs
from agents.public_cache import PublicCache as PublicCache
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import (
    ROOT,
    SEARCH_MARGIN_M,
    _bundle,
    _catalogue,
    _coverage,
    _footprint,
    _json,
)
from agents.track_geometry import covers, distance_m
from agents.voyage_overlap import FIX_TIME_ALLOWANCE_S, MAX_SPEED_M_S, screen

OUTPUT = ROOT / "expansion"
_POLARIZATIONS = ("VV/VH", "HH/HV", "single")
_Row = dict[str, Any]


def _group(item: _Row) -> str:
    group = native_acquisition_group(item["Name"])
    if not group:
        raise ValueError("Unresolved native acquisition")
    return group


def _stem(item: _Row) -> str:
    """Variant comparison only. Never replace the stricter acquisition key."""
    dates = item["ContentDate"]
    return digest(
        [
            item["Name"].split("_")[:8],
            str(parse_utc(dates["Start"])),
            str(parse_utc(dates["End"])),
        ]
    )


def _variants(rows: list[_Row], expected: Counter[str]) -> None:
    """Require agreement from every retained geometry for the same voyage."""
    by_stem: dict[str, list[_Row]] = defaultdict(list)
    for row in rows:
        by_stem[_stem(row["coarse"]["catalogue_record"])].append(row)
    for stem, matches in by_stem.items():
        count = expected[stem]
        if not 0 < len(matches) <= count:
            raise ValueError("Inconsistent variant inventory")
        outcomes = {(r["coarse"]["classification"], r["status"]) for r in matches}
        consensus = len(matches) == count and all(
            r["status"] == "direct_interior" for r in matches
        )
        for row in matches:
            row["variant_count"] = count
            row["variant_disagreement"] = len(matches) != count or len(outcomes) > 1
            row["unanimous_interior"] = consensus
            row["unanimous_without_roi_conflict"] = consensus and all(
                r["exposure"] is not None
                and not r["exposure"]["proposed_roi_conflict"]
                and not r["exposure"]["known_identity_match"]
                for r in matches
            )


def _exposure(hit: _Row) -> _Row:
    """The exposure checker accepts single polygons. Keep the raw record intact."""
    record = hit["catalogue_record"]
    geom = record["GeoFootprint"]
    if geom["type"] == "MultiPolygon" and len(geom["coordinates"]) == 1:
        # Same polygon, all rings and vertices preserved, no bounding-box proxy.
        polygon = {"type": "Polygon", "coordinates": geom["coordinates"][0]}
        hit = {**hit, "catalogue_record": {**record, "GeoFootprint": polygon}}
    return check_exposure(hit, polarization=hit["polarization"])


def _baseline() -> tuple[_Row, set[str], list[_Row]]:
    """Bind both the original catalogue and its candidate subset to Phase 2."""
    area, voyages = _inputs()
    pages, checksum = _bundle(ROOT / "catalogue.json")
    local = json.loads(read_metadata(ROOT / "runs" / PHASE2_RUN / "private.json"))
    if checksum != local["catalogue_bundle_sha256"]:
        raise ValueError("Phase 2 catalogue differs from its receipt")
    groups = {_group(p) for page in pages.values() for p in page["page"]["value"]}
    hits = [c for rows in voyages.values() for c in rows]
    if not {c["acquisition_group"] for c in hits} <= groups:
        raise ValueError("Phase 2 candidates missing from catalogue")
    return area, groups, hits


def _separation(original: list[_Row], additions: list[_Row]) -> tuple[_Row, _Row]:
    """Compare proposed areas across native groups, including every variant."""

    def proposals(hits: list[_Row]) -> dict[str, list[tuple[tuple[float, float], int]]]:
        result: dict[str, list[tuple[tuple[float, float], int]]] = defaultdict(list)
        for hit in hits:
            center = _xy(hit["lon"], hit["lat"])
            radius = proposal_radius(hit["movement_buffer_m"])
            result[hit["acquisition_group"]].append((center, radius))
        return dict(result)

    old, new = proposals(original), proposals(additions)
    if old.keys() & new.keys():
        raise ValueError("Repeated acquisition in expansion")
    groups = {**old, **new}
    public: _Row = {"guard_m": _GUARD_M}
    private: _Row = {}
    for name, pairs in (
        ("new_vs_original", product(sorted(new), sorted(old))),
        ("within_new", combinations(sorted(new), 2)),
    ):
        conflicts = []
        count = 0
        for a, b in pairs:
            count += 1
            if any(
                math.dist(x, y) - r - s <= _GUARD_M
                for (x, r), (y, s) in product(groups[a], groups[b])
            ):
                conflicts.append([a, b])
        private[name] = conflicts
        public[name] = {"pairs": count, "within_guard": len(conflicts)}
    return public, private


def _pages(path: Path) -> tuple[dict[str, _Row], str]:
    raw = read_metadata(path)
    items = json.loads(raw)
    if not isinstance(items, list):
        raise ValueError("Expected expansion catalogue array")
    pages: dict[str, _Row] = {}
    for row in items:
        if (
            not isinstance(row, dict)
            or set(row) != {"voyage", "url", "page"}
            or not isinstance(row["voyage"], str)
            or row["voyage"] not in TRACKS
            or row["voyage"] in pages
        ):
            raise ValueError("Invalid or duplicate expansion page")
        pages[row["voyage"]] = row
    if pages.keys() != TRACKS.keys():
        raise ValueError("Incomplete expansion catalogue")
    return pages, hashlib.sha256(raw).hexdigest()


def _refine(
    voyage: str,
    hits: list[_Row],
    area: _Row,
    navigation: _Row,
    prior_hits: set[str],
) -> list[_Row]:
    """Keep all coarse positives, including edge and missing-support outcomes."""
    if not hits:
        return []
    times = [bracket(hit) for hit in hits]
    fixes, replay = read_track(voyage, [(t[0], t[-1]) for t in times])
    if replay != navigation:
        raise ValueError("Navigation archive changed between passes")
    rows: list[_Row] = []
    for hit, stamps in zip(hits, times, strict=True):
        repeat = hit["acquisition_group"] in prior_hits
        row: _Row = {
            "voyage": voyage,
            "coarse": hit,
            "phase2_repeat": repeat,
            "refined": None,
            "exposure": None,
            "status": "no_direct_support",
        }
        rows.append(row)
        if not has_direct_coverage(fixes, stamps[0], stamps[-1]):
            continue
        index = bisect_left(fixes, stamps[0], key=lambda f: f.time)
        samples = fixes[index : index + len(stamps)]
        record = hit["catalogue_record"]
        _, refined = screen(samples, [record], area)
        if not refined:
            row["status"] = "outside_refined_screen"
            continue
        point = refined[0]
        row["refined"] = point
        if point["classification"] != "interior" or hit["classification"] != "interior":
            row["status"] = "edge"
            continue
        if any(
            not covers(area, f.lon, f.lat)
            or not covers(record["GeoFootprint"], f.lon, f.lat)
            or distance_m(hit["lon"], hit["lat"], f.lon, f.lat)
            > hit["movement_buffer_m"]
            for f in samples
        ):
            row["status"] = "outside_original_bounds"
            continue
        row["status"] = "direct_interior"
        # Recheck the original, wider uncertainty region. Do not recenter it
        # on the one-second estimate or authorize a new image read.
        if not repeat and hit["polarization"] in ("VV/VH", "HH/HV"):
            row["exposure"] = _exposure(hit)
    return rows


def _summarize(rows: list[_Row], slices: dict[str, str]) -> _Row:
    """Count physical slices once even when alternate UUIDs won separate queries."""

    def slice_ids(items: list[_Row]) -> set[str]:
        return {slices[r["coarse"]["product_id"]] for r in items}

    def groups(items: list[_Row]) -> set[str]:
        return {r["coarse"]["acquisition_group"] for r in items}

    def stems(items: list[_Row]) -> int:
        return len({_stem(r["coarse"]["catalogue_record"]) for r in items})

    direct = [r for r in rows if r["status"] == "direct_interior"]
    new = [r for r in direct if not r["phase2_repeat"]]
    checked = [r for r in rows if r["exposure"] is not None]
    robust = [r for r in new if r["unanimous_interior"]]
    unblocked = [r for r in robust if r["unanimous_without_roi_conflict"]]
    return {
        "candidate_observations": len(rows),
        "candidate_slices": len(slice_ids(rows)),
        "candidate_datatakes": len(groups(rows)),
        "recheck_outcomes": dict(Counter(r["status"] for r in rows)),
        "direct_interior_slices": len(slice_ids(direct)),
        "direct_interior_datatakes": len(groups(direct)),
        "phase2_candidate_datatake_overlap": len(
            groups([r for r in rows if r["phase2_repeat"]])
        ),
        "new_direct_interior_datatakes": len(groups(new)),
        "candidate_stems": stems(rows),
        "candidate_variant_stems": stems([r for r in rows if r["variant_count"] > 1]),
        "variant_disagreement_stems": stems(
            [r for r in rows if r["variant_disagreement"]]
        ),
        "new_robust_stems": stems(robust),
        "new_robust_datatakes": len(groups(robust)),
        "new_robust_datatakes_without_roi_conflict": len(groups(unblocked)),
        "exposure_checks": len(checked),
        "prior_roi_conflicts": sum(
            r["exposure"]["proposed_roi_conflict"] for r in checked
        ),
        "known_identity_matches": sum(
            r["exposure"]["known_identity_match"] for r in checked
        ),
        "full_scene_overlaps": sum(
            r["exposure"]["full_scene_intersects_held_out_scene"] for r in checked
        ),
    }


def assess(*, download: bool = False, use_cache: bool = False) -> tuple[_Row, _Row]:
    """Return public counts and local evidence. Never fetch measurements."""
    area, prior_groups, original = _baseline()
    prior_hits = {hit["acquisition_group"] for hit in original}
    bundle = OUTPUT / "catalogue.json"
    cache = PublicCache(OUTPUT / "cache", offline=not download)
    pages, checksum = ({}, None) if download or use_cache else _pages(bundle)
    local: _Row = {}
    voyages: _Row = {}
    catalogue: dict[str, _Row] = {}
    all_rows: list[_Row] = []
    for voyage, source in TRACKS.items():
        if download:
            ensure_track(voyage, offline=False)
        fixes, track = read_track(voyage)
        days, inside = _coverage(fixes, area)
        records, receipts = _catalogue(voyage_url(days, area), cache, pages.get(voyage))
        for item in records:
            key = product_id(item["Id"])
            if key in catalogue and catalogue_digest(item) != catalogue_digest(
                catalogue[key]
            ):
                raise ValueError("Catalogue UUID differs between voyages")
            catalogue[key] = item
        products = unique_acquisitions(records, footprint_validator=_footprint)
        variants = Counter(_stem(item) for item in products)
        counts, hits = screen(fixes, products, area)
        selected = {product_id(p["Id"]): p for p in products}
        for hit in hits:
            hit["catalogue_record"] = selected[hit["product_id"]]
        rows = _refine(voyage, hits, area, track, prior_hits)
        all_rows.extend(rows)
        local[voyage] = {"navigation": track, "catalogue": receipts, "candidates": rows}
        voyages[voyage] = {
            "doi": source.doi,
            "license": source.license,
            "vessel_group": source.vessel_group,
            "archive_rows": track["rows"],
            "flag_counts": track["flag_counts"],
            "fixes": len(fixes),
            "fixes_in_region": inside,
            "search_days": len(days),
            "catalogue_records": len(records),
            "aliases_removed": len(records) - len(products),
            "variant_stems": sum(n > 1 for n in variants.values()),
            **counts,
        }
    combined = unique_acquisitions(
        list(catalogue.values()), footprint_validator=_footprint
    )
    slices = {
        product_id(alias["Id"]): product_id(item["Id"])
        for item in combined
        for alias in item.get("catalogue_aliases", [item])
    }
    groups = {_group(p) for p in combined}
    variants = Counter(_stem(item) for item in combined)
    for voyage, data in voyages.items():
        _variants(local[voyage]["candidates"], variants)
        data.update(_summarize(local[voyage]["candidates"], slices))
    totals = {
        key: sum(v[key] for v in voyages.values())
        for key in ("archive_rows", "fixes", "fixes_in_region")
    }
    totals.update(
        catalogue_records=len(catalogue),
        repeated_records=sum(v["catalogue_records"] for v in voyages.values())
        - len(catalogue),
        aliases_removed=len(catalogue) - len(combined),
        slices=len(combined),
        datatakes=len(groups),
        variant_stems=sum(n > 1 for n in variants.values()),
        phase2_catalogue_datatake_overlap=len(groups & prior_groups),
        **_summarize(all_rows, slices),
    )
    separation, conflicts = _separation(
        original,
        [
            r["coarse"]
            for r in all_rows
            if r["unanimous_interior"] and not r["phase2_repeat"]
        ],
    )
    private = {
        "phase2_run": PHASE2_RUN,
        "navigation_pairs_within_guard": conflicts,
        "catalogue_bundle_sha256": checksum,
        "voyages": local,
    }
    by_ship = {}
    for group in sorted({track.vessel_group for track in TRACKS.values()}):
        names = sorted(k for k, track in TRACKS.items() if track.vessel_group == group)
        rows = [r for r in all_rows if r["voyage"] in names]
        by_ship[group] = {"voyages": names, **_summarize(rows, slices)}
    return {
        "schema": "tritoneye.navigation_expansion.v1",
        "status": "metadata_only",
        "phase2_run": PHASE2_RUN,
        "area_sha256": digest(area),
        "private_evidence_sha256": digest(private),
        "catalogue_source": "bundle" if checksum else "cache",
        "satellite_source": "Copernicus Data Space Ecosystem Sentinel-1 IW GRDH",
        "search_margin_m": SEARCH_MARGIN_M,
        "max_speed_m_s": MAX_SPEED_M_S,
        "fix_time_allowance_seconds": FIX_TIME_ALLOWANCE_S,
        "sample_stride_s": 60,
        "totals": totals,
        "navigation_separation": separation,
        "voyages": voyages,
        "by_vessel_group": by_ship,
        "by_polarization": {
            pol: _summarize(
                [r for r in all_rows if r["coarse"]["polarization"] == pol], slices
            )
            for pol in _POLARIZATIONS
        },
        "valid_pixels_verified": False,
        "identity_verified": False,
        "imagery_cleared": False,
        "split_assigned": False,
        "classifier_scored": False,
        "training_approved": False,
        "labels_admitted": 0,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--download", action="store_true", help="Fetch missing public metadata"
    )
    mode.add_argument(
        "--verify", type=Path, help="Replay saved public and private evidence offline"
    )
    args = parser.parse_args(argv)
    try:
        expected = json.loads(read_metadata(args.verify)) if args.verify else {}
        summary, private = assess(
            download=args.download,
            use_cache=bool(args.verify and expected["catalogue_source"] == "cache"),
        )
        key = digest(summary)
        folder = OUTPUT / "runs" / key
        if args.verify:
            if digest(expected) != key:
                raise ValueError("Expansion summary differs from replay")
            saved = json.loads(read_metadata(folder / "private.json"))
            aggregate = json.loads(read_metadata(folder / "public_summary.json"))
            if (
                digest(aggregate) != key
                or digest(saved) != summary["private_evidence_sha256"]
            ):
                raise ValueError("Private expansion evidence differs from replay")
        else:
            publish_once(folder / "private.json", _json(private))
            publish_once(folder / "public_summary.json", _json(summary))
        print(
            json.dumps({"run": key, "verified": bool(args.verify), **summary["totals"]})
        )
        return 0
    except StorageBlockedError as exc:
        print(str(exc), file=sys.stderr)
        return STORAGE_BLOCKED_EXIT
    except (
        BadZipFile,
        ValueError,
        OSError,
        TypeError,
        KeyError,
        IndexError,
        OverflowError,
    ) as exc:
        print(f"Expansion incomplete ({exc}). No result issued.", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
