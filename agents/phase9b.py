"""Freeze or replay Phase 9B metadata. This command cannot authorize pixel reads."""

from __future__ import annotations

import argparse
import hashlib
import json
import platform
from importlib.metadata import version
from itertools import combinations
from pathlib import Path
from typing import Any

from agents import hh_hv_candidates, phase8gd_plan, phase9a, phase9a_replay
from agents import phase8gb_screen as screen
from agents import phase9b_sample as sample
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_water import _LAND_SHA, _PRJ_SHA
from agents.phase9b_inventory import ROOT
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
PRIVATE = ROOT / "roster.json"
EVIDENCE = REPO_ROOT / "docs/evidence"
PUBLIC = EVIDENCE / "phase9b_freeze.json"
PROTOCOL = REPO_ROOT / "docs/PHASE9B.md"
PLAN = "5b90d539ec5cd74ceddedc9462342f86871e6fb747b5a2f8d37a5897cf260510"
DEVELOPMENT = "32ccab60aa833a111f608948cd13a0ce1e2f39850e3a9ec0f0eedd1a7b3f45b1"
MODULES = """
acquisition ais_validation artifacts baseline_statistics calibration hh_hv_candidates
hh_hv_shoreline historical_catalogue infrastructure navigation_annotation
navigation_archive navigation_exposure
navigation_intake navigation_measurements navigation_raster navigation_timing
navigation_water navigation_window phase5_hh phase5_vv phase7 phase7_collect phase75
phase8a_context phase8a_sources phase8e_cohort phase8e_screen phase8f phase8f_sources
phase8ga phase8gb phase8gb_screen phase8gc_archive phase8gd_exposure phase8gd_plan
phase9a phase9a_replay phase9b phase9b_inventory phase9b_native phase9b_sample
public_cache public_navigation track_geometry
""".split()


def _hash(path: Path) -> str:
    return hashlib.sha256(read_metadata(path).replace(b"\r\n", b"\n")).hexdigest()


def commitments() -> Row:
    """Bind the unchanged protocol and reference without loading imagery."""
    report = phase9a_replay.RECEIPT
    if _hash(PROTOCOL) != PLAN or _hash(report) != DEVELOPMENT:
        raise ValueError("Changed Phase 9A evidence or Phase 9B protocol")
    prior = json.loads(read_metadata(report))
    reference = json.loads(read_metadata(EVIDENCE / "phase75.json"))
    hashes = {f"{m}.py": _hash(REPO_ROOT / "agents" / f"{m}.py") for m in MODULES}
    hh_hv_candidates.frozen_settings()
    if (
        prior["rule"] != phase9a.RULE
        or prior["hh_cutoff_db"] != phase9a.HH_CUTOFF_DB
        or prior["phase75_results_sha256"] != reference["results_sha256"]
        or prior["detector_config_sha256"] != hh_hv_candidates.CONFIG_SHA256
        or any(hashes[k] != v for k, v in prior["code_sha256_lf"].items())
    ):
        raise ValueError("Phase 9A ranking or detector drift")
    return dict(
        protocol_sha256_lf=PLAN,
        development_sha256_lf=DEVELOPMENT,
        phase75_sha256=digest(reference),
        rule=phase9a.RULE,
        hh_cutoff_db=phase9a.HH_CUTOFF_DB,
        detector_config_sha256=hh_hv_candidates.CONFIG_SHA256,
        land_sha256=_LAND_SHA,
        projection_sha256=_PRJ_SHA,
        code_sha256_lf=hashes,
    )


def _environment() -> Row:
    libraries = ("numpy", "scipy", "shapely", "pyproj", "geopandas", "pyogrio")
    packages = {name: version(name) for name in libraries}
    previous = json.loads(read_metadata(phase9a_replay.RECEIPT))["versions"]
    if any(packages[k] != v for k, v in previous.items()):
        raise ValueError("Use the Phase 9A numerical environment")
    return dict(python=platform.python_version(), **packages)


def _layout(private: Row) -> Row:
    rows = private["entries"]
    if (
        not rows
        or private["imagery_authorized"] is not False
        or len({r["orbit"] for r in rows}) != len(rows)
    ):
        raise ValueError("Missing or dependent Phase 9B entries")
    for key in {r["stratum"] for r in rows}:
        group = [r for r in rows if r["stratum"] == key]
        if (
            key not in sample.STRATA
            or len(group) > sample.CAP
            or len({r["block"] for r in group}) < 5
            or sample.qualify(group)["status"] != "eligible"
        ):
            raise ValueError("Ineligible stratum entered the roster")
    points = [screen._point(*r["centre_lon_lat"]) for r in rows]
    spacing = min(a.distance(b) for a, b in combinations(points, 2))
    bands = [b for r in rows for b in r["plan"].values()]
    maximum = max(b["bound_m"] for b in bands)
    if spacing <= screen.SPACING or maximum > screen.STORAGE:
        raise ValueError("Storage separation failure")
    spans = phase8gd_plan.ranges(private)
    return dict(
        passes=len(rows),
        blocks=len({r["block"] for r in rows}),
        minimum_spacing_m_floor=int(spacing),
        max_storage_radius_m=maximum,
        minimum_clearance_m_floor=min(r["clearance_m_floor"] for r in rows),
        annotation_files=sum(len(r["archive"]["annotation_sha256"]) for r in rows),
        directory_ranges=sum(len(b["directory"]) for b in bands),
        planned_tiles=len(spans),
        planned_compressed_bytes=sum(spans.values()),
        ranges_sha256=digest(spans),
        native_metadata_sha256=digest(
            [[r["archive"], r["plan"], r["catalogue_sha256"]] for r in rows]
        ),
        selected_ice_maps_sha256=digest([r["context"]["sha256"] for r in rows]),
    )


def _build(*, online: bool = False) -> tuple[Row, Row]:
    inputs, environment = commitments(), _environment()
    private, summary = sample.select(online=online)
    public = dict(
        schema="phase9b.freeze.v1",
        inputs=inputs,
        environment=environment,
        selection=summary,
        layout=_layout(private),
        roster_sha256=digest(private),
        imagery_authorized=False,
        measurement_tiles_requested=0,
        scored_windows=0,
        labels_admitted=0,
        pretraining_overlap="unknown",
        false_alarms_per_water_km2=None,
    )
    return private, public


def verify(*, local: bool = False) -> str:
    """Public check needs no private data. Local replay checks both files."""
    record = json.loads(read_metadata(PUBLIC))
    public = record["plan"]
    if (
        digest(public) != record["approval_digest"]
        or public["inputs"] != commitments()
        or public["imagery_authorized"] is not False
        or public["measurement_tiles_requested"] != 0
        or public["scored_windows"] != 0
    ):
        raise ValueError("Changed public freeze")
    if local:
        private, replay = _build()
        if _json(replay) != _json(public) or read_metadata(
            PRIVATE, 64 * 1024**2
        ) != _json(private):
            raise ValueError("Offline replay differs from the freeze")
    return digest(public)


def freeze() -> str:
    if PUBLIC.exists():
        raise ValueError("Already frozen. Use verify --local.")
    private, public = _build()
    print("First offline roster SHA-256:", public["roster_sha256"], flush=True)
    second, replay = _build()
    if _json(private) != _json(second) or _json(public) != _json(replay):
        raise ValueError("Two offline selections differ")
    seal = digest(public)
    publish_once(PRIVATE, _json(private))
    publish_once(PUBLIC, _json(dict(plan=public, approval_digest=seal)))
    return verify()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    commands.add_parser("stage", help="Public metadata and ice context only")
    commands.add_parser("freeze", help="Two offline runs, then write once")
    commands.add_parser("verify").add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.mode == "stage":
        if PUBLIC.exists() or PRIVATE.exists():
            raise ValueError("Metadata selection has already closed")
        _, public = _build(online=True)
        print(public["layout"])
    elif args.mode == "freeze":
        print(freeze())
    else:
        print(verify(local=args.local))


if __name__ == "__main__":
    main()
