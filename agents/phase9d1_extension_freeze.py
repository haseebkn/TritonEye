"""Plan or replay the exact development-only Phase 9D.1 measurement allowlist."""

from __future__ import annotations

import argparse
from collections import Counter
from typing import Any

from agents import phase9b, phase9d, phase9d_native
from agents import phase9d1_extension as ext
from agents import phase9d1_passes_run as passes
from agents import phase9d_acquire as acq
from agents import phase9d_ais as ais
from agents import phase9d_sources as sources
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
ALLOCATION = "d04c30c4dbdb3280b85b46b2b73e2a51562e6d2d19bddca92c3134ea7959cf81"
PREVIOUS = "79de2467f054f6baa86f62f22b728a0b4889cb5ce2a6a50edd19fd6e76f3d7cf"
PRIVATE = ext.ROOT / "roster.json"
PUBLIC = phase9b.EVIDENCE / "phase9d1_extension_freeze.json"
STAGED = ext.ROOT / "staged.json"


def binding() -> Row:
    if (
        digest(phase9d._load(ext.PUBLIC)) != ALLOCATION
        or phase9b._hash(ext.PROTOCOL) != ext.PLAN
        or digest(passes.verify()) != PREVIOUS
    ):
        raise ValueError("Earlier commitments changed")
    modules = (
        "phase9d1_extension",
        "phase9d1_extension_freeze",
        "phase9d1_extension_run",
    )
    return dict(
        schema="phase9d1.extension.freeze.v1",
        allocation_sha256=ALLOCATION,
        previous_report_sha256=PREVIOUS,
        code_sha256_lf={
            **acq.analysis(),
            **{m: phase9b._hash(REPO_ROOT / "agents" / (m + ".py")) for m in modules},
        },
        reference="phase75",
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        labels_admitted=0,
        rows=[0, 2, 20],
        gate_m=100,
    )


def layout(entries: list[Row]) -> Row:
    summary = phase9d.outline(entries)
    for name in (
        "by_transceiver",
        "by_permit_corroborated",
        "by_subregion",
        "by_platform",
        "by_season",
    ):
        del summary[name]
    return summary


def check_entries(entries: list[Row], previous: list[Row], allowed: set[str]) -> None:
    old_ships = {e["ship"] for e in previous}
    counts = Counter(e["orbit"] for e in entries)
    if (
        not set(counts) <= allowed
        or max(counts.values(), default=0) > ais.PER_PASS_CAP
        or any(e["ship"] in old_ships for e in entries)
        or phase9d.requests(entries).keys() & phase9d.requests(previous).keys()
    ):
        raise ValueError(
            "Unallocated pass, repeated transmitter, cap or range violation"
        )


def build(*, online: bool) -> Row:
    if digest(phase9d._load(ext.PUBLIC)) != ALLOCATION or ext.RUN.exists():
        raise ValueError("Allowlist planning requires the fixed, unopened extension")
    cleared, guards, anchors, clearance = ext.clear()
    previous = phase9d._load(phase9d.PRIVATE)["entries"]
    fleet, permits = ais.load_permits(online=False)
    original = phase9d._load(phase9d.PUBLIC)["plan"]
    if (
        permits != original["ais"]["permits"]
        or phase9b._environment() != original["environment"]
    ):
        raise ValueError("Changed permit snapshot or environment")
    safe = phase9d._load(ext.ROOT / "safe.json")
    items = []
    with ext.staging():
        for item in cleared:
            if item["orbit"] not in safe:
                continue
            ok, _, archives = sources._verify_orbit_safe(
                item["slices"], online=False, cache_checks={}
            )
            if not ok or digest(archives) != safe[item["orbit"]]:
                raise ValueError("SAFE replay failed")
            items.append(dict(item, archives=archives))
        if len(items) != len(safe):
            raise ValueError("Changed clearance")
        extracts, download = ais.stage_ais(items, online=False)
        candidates, screen = ais.screen_candidates(
            items, extracts, fleet, guards, anchors
        )
        old_ships = {e["ship"] for e in previous}
        fresh = [c for c in candidates if c["ship"] not in old_ships]
        planner = phase9d_native.NativePlanner(online=online)
        entries, dropped = ais.greedy_select(fresh, validator=planner.plan_target)
        sources.check_staging()
        phase9d._verify_directory_files(entries)
    check_entries(entries, previous, set(safe))
    return dict(
        entries=entries,
        clearance=clearance,
        safe_passes=len(items),
        safe_sha256=digest(safe),
        ais=download,
        permits=permits,
        screening=screen,
        prior_transmitter_exclusions=len(candidates) - len(fresh),
        dropped=dropped,
    )


def freeze() -> str:
    private = build(online=False)
    if digest(private) != digest(phase9d._load(STAGED)):
        raise ValueError("Offline replay differs from staged allowlist")
    stamp = dict(
        binding=binding(),
        environment=phase9b._environment(),
        roster_sha256=digest(private),
        layout=layout(private["entries"]),
        cleared=private["clearance"]["cleared"],
        inventory_gaps=private["clearance"]["remaining_access_gaps"],
        safe_passes=private["safe_passes"],
        ais=private["ais"],
        qualified=private["screening"]["qualified_pre_cap"],
        excluded_prior_candidates=private["prior_transmitter_exclusions"],
        dropped=private["dropped"],
        measurements_at_freeze=0,
    )
    publish_once(PRIVATE, _json(private))
    publish_once(PUBLIC, _json(dict(plan=stamp, plan_sha256=digest(stamp))))
    return digest(stamp)


def plan() -> Row:
    record = phase9d._load(PUBLIC)
    frozen: Row = record["plan"]
    if (
        digest(frozen) != record["plan_sha256"]
        or frozen["binding"] != binding()
        or frozen["measurements_at_freeze"] != 0
        or frozen["inventory_gaps"] != 0
        or not 0
        <= frozen["layout"]["distinct_orbits"]
        <= frozen["ais"]["acquired_days"]
        <= frozen["safe_passes"]
        <= frozen["cleared"]
        <= 16
    ):
        raise ValueError("Changed freeze or scope")
    return frozen


def roster(frozen: Row, *, replay: bool) -> list[Row]:
    items, _ = ext.allocation()
    private = phase9d._load(PRIVATE)
    entries: list[Row] = private["entries"]
    if (
        digest(private) != frozen["roster_sha256"]
        or layout(entries) != frozen["layout"]
        or frozen["environment"] != phase9b._environment()
        or (replay and digest(private) != digest(build(online=False)))
    ):
        raise ValueError("Changed roster or offline replay")
    check_entries(
        entries, phase9d._load(phase9d.PRIVATE)["entries"], {r["orbit"] for r in items}
    )
    return entries


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=["prepare", "freeze", "verify"])
    args = parser.parse_args()
    if args.command == "prepare":
        private = build(online=True)
        summary = layout(private["entries"])
        publish_once(STAGED, _json(private))
        print(
            "Qualified candidates",
            private["screening"]["qualified_pre_cap"],
            "prior exclusions",
            private["prior_transmitter_exclusions"],
        )
        print(
            "Planned windows",
            summary["windows"],
            "passes",
            summary["distinct_orbits"],
            "by length",
            summary["by_size_bin"],
        )
        print(
            "Ranges",
            summary["ranges"],
            "bytes",
            summary["compressed_bytes"],
            "measurements opened 0",
        )
        print("Staged roster SHA-256", digest(private))
    else:
        print(
            "Freeze SHA-256", freeze() if args.command == "freeze" else digest(plan())
        )


if __name__ == "__main__":
    main()
