"""Allocate the fixed Phase 9D.1 extension and stage only cleared development days."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from typing import Any

from shapely.geometry import shape

from agents import phase8ga, phase8gb_screen, phase9b, phase9d
from agents import phase9d_acquire as acquire
from agents import phase9d_ais as ais
from agents import phase9d_sources as sources
from agents.artifacts import REPO_ROOT, digest
from agents.phase8e_screen import _orbit
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase9d1_extension"
META = ROOT / "metadata"
RUN = ROOT / "run"
PARTITION = ROOT / "allocation.json"
PUBLIC = phase9b.EVIDENCE / "phase9d1_extension_allocation.json"
PROTOCOL = REPO_ROOT / "docs/PHASE9D1_EXTENSION_PLAN.md"
PLAN = "95d6d4dc1231e752bed0799ec68e21d892214d65af96dbe1e2e47f8f7fd0c075"


@contextmanager
def staging() -> Iterator[None]:
    """Redirect legacy readers only during this standalone CLI's metadata work."""
    previous = sources.ROOT
    if ROOT.resolve() != ROOT or any(p.resolve() != p for p in ROOT.rglob("*")):
        raise ValueError("Indirect extension path")
    try:
        sources.ROOT = META
        sources.check_staging()
        yield
    finally:
        sources.ROOT = previous


def partition(reserve: list[str], previous: list[str], days: dict[str, str]) -> Row:
    if (
        len(reserve) != 69
        or len(previous) != 20
        or len(set(reserve + previous)) != 89
        or len({days[o] for o in reserve + previous}) != 89
    ):
        raise ValueError("Unexpected reserve, overlap or repeated day")
    warm = sorted(
        (o for o in reserve if sources.season_of(days[o]) == "apr_sep"),
        key=lambda o: sources.pass_token("apr_sep", o),
    )
    if len(warm) != 56:
        raise ValueError("Season split changed")
    return dict(
        development=warm[:16],
        sealed_apr_sep=warm[16:],
        sealed_oct_mar=sorted(set(reserve) - set(warm)),
    )


def commitment(split: Row) -> Row:
    if phase9b._hash(PROTOCOL) != PLAN:
        raise ValueError("Extension plan changed")
    sealed = sorted(split["sealed_apr_sep"] + split["sealed_oct_mar"])
    return dict(
        schema="phase9d1.extension.allocation.v1",
        protocol_sha256_lf=PLAN,
        original_plan_sha256=acquire.APPROVED,
        original_reserve_sha256=digest(sorted(split["development"] + sealed)),
        development_orbits=len(split["development"]),
        development_sha256=digest(split["development"]),
        sealed_apr_sep=len(split["sealed_apr_sep"]),
        sealed_oct_mar=len(split["sealed_oct_mar"]),
        unopened_reserve_orbits=len(sealed),
        unopened_reserve_sha256=digest(sealed),
        partition_sha256=digest(split),
        replacements_allowed=False,
        independent_test_opened=False,
    )


def allocation(*, write: bool = False) -> tuple[list[Row], dict[str, str]]:
    frozen = acquire.plan()
    old = phase9d._load(phase9d.PRIVATE)
    acquire.validate(old, frozen)
    records, meta = sources.catalogue(online=False)
    if meta != frozen["clearance"]["catalogue"]:
        raise ValueError("Original catalogue changed")
    groups: dict[str, list[Row]] = {}
    aliases: dict[str, str] = {}
    for r in records:
        orbit = _orbit(phase8ga._group(r["Name"]))
        groups.setdefault(orbit, []).append(r)
        for alias in r.get("catalogue_aliases", [r]):
            aliases[alias["Id"].lower().replace("-", "")] = orbit
    days = {}
    for orbit in old["reserve_orbits"] + old["selected_orbits"]:
        dates = {r["ContentDate"]["Start"][:10] for r in groups[orbit]}
        if len(dates) != 1:
            raise ValueError("Orbit crosses dates")
        days[orbit] = dates.pop()
    split = partition(old["reserve_orbits"], old["selected_orbits"], days)
    public = commitment(split)
    if (
        public["original_reserve_sha256"]
        != frozen["clearance"]["unopened_reserve_sha256"]
    ):
        raise ValueError("Reserve changed")
    if write:
        with staging():
            publish_once(PARTITION, _json(split))
            publish_once(PUBLIC, _json(public))
    if phase9d._load(PARTITION) != split or phase9d._load(PUBLIC) != public:
        raise ValueError("Extension partition changed")
    items = [
        dict(
            orbit=o,
            platform=o.split("_")[0],
            utc_date=days[o],
            season="apr_sep",
            token=sources.pass_token("apr_sep", o),
            slices=[
                r
                for r in groups[o]
                if shape(r["GeoFootprint"]).intersects(sources.BOX_POLY)
            ],
        )
        for o in split["development"]
    ]
    return items, aliases


def clear() -> tuple[list[Row], phase8gb_screen._Guards, list[list[float]], Row]:
    items, aliases = allocation()
    with staging():
        blocked, guards, anchors, audit = sources.prior_use(aliases)
    excluded = set().union(*blocked.values())
    cleared = [
        item
        for item in items
        if item["orbit"] not in excluded
        and item["slices"]
        and not any(
            guards.scene(r) or shape(r["GeoFootprint"]).intersects(guards.held)
            for r in item["slices"]
        )
    ]
    audit["cleared"] = len(cleared)
    audit["excluded"] = len(items) - len(cleared)
    audit["cleared_sha256"] = digest([p["orbit"] for p in cleared])
    return cleared, guards, anchors, audit


def _metadata(item: Row) -> Row | None:
    ok, _, archives = sources._verify_orbit_safe(
        item["slices"], online=True, cache_checks={}
    )
    if not ok:
        return None
    ais._download_and_extract_day(item["utc_date"], item["slices"], online=True)
    return dict(item, archives=archives)


def stage() -> None:
    if RUN.exists() or (ROOT / "roster.json").exists():
        raise ValueError("Extension metadata is already frozen")
    items, _, _, audit = clear()
    print(
        "Prior use checked. Cleared",
        len(items),
        "of 16. Unresolved gaps",
        audit["remaining_access_gaps"],
        flush=True,
    )
    with staging(), ThreadPoolExecutor(max_workers=4) as pool:
        valid = [item for item in pool.map(_metadata, items) if item is not None]
        publish_once(
            ROOT / "safe.json",
            _json({r["orbit"]: digest(r["archives"]) for r in valid}),
        )
        _, summary = ais.stage_ais(valid, online=False)
        sources.check_staging()
    print(
        "SAFE verified",
        len(valid),
        "AIS verified",
        summary["acquired_days"],
        "failed",
        summary["failed_days"],
    )
    print("No radar measurements requested.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["allocate", "stage"])
    args = parser.parse_args()
    if args.command == "allocate":
        allocation(write=True)
        print("Allocated 16 development passes. 40 warm and 13 cool remain sealed.")
        print("Allocation SHA-256", digest(phase9d._load(PUBLIC)))
    else:
        stage()


if __name__ == "__main__":
    main()
