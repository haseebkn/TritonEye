"""Register a separate Phase 9C known-vessel pilot before opening radar."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents import phase8f, phase9b, phase9b_acquire, phase9b_test, phase9c_native
from agents import phase8f_sources as src
from agents.artifacts import REPO_ROOT, digest, sha256_file
from agents.navigation_measurements import Measurement
from agents.phase9c_ais import DAYS
from agents.phase9c_sources import ROOT
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Request = tuple[str, Measurement, int, int]
PUBLIC = phase9b.EVIDENCE / "phase9c_preregistration.json"
REPORT = phase9b.EVIDENCE / "phase9c_results.json"
PRIVATE = ROOT / "roster.json"
RUN = ROOT / "run"
PROTOCOL = REPO_ROOT / "docs/PHASE9C.md"
MODULES = """phase9c phase9c_sources phase9c_ais phase9c_cohort phase9c_exposure
phase9c_replay phase9c_prepare phase9c_native phase9c_counts phase9c_run
phase8a_amundsen phase8gd_labrador phase8gf_ais phase9b_acquire phase9b_test
phase9b_windows phase9b_counts""".split()


def load(path: Path) -> Row:
    obj: Row = json.loads(read_metadata(path, 64 * 1024**2))
    return obj


def binding() -> Row:
    return dict(
        protocol_sha256_lf=phase9b._hash(PROTOCOL),
        code_sha256_lf={
            m: phase9b._hash(REPO_ROOT / "agents" / (m + ".py")) for m in MODULES
        },
        reference=phase9b.commitments(),
        prior_survey=phase8f.lock(),
        prior_results_sha256=digest(phase9b_test.verify()),
    )


def requests(entries: list[Row]) -> dict[str, Request]:
    result: dict[str, Request] = {}
    for e in entries:
        for key, req in phase9b_acquire._requests(e).items():
            if result.setdefault(key, req) != req:
                raise ValueError("Conflicting storage range")
    return result


def outline(entries: list[Row]) -> Row:
    allowed = requests(entries)
    if not entries or len({r["token"] for r in entries}) != len(entries):
        raise ValueError("Empty or duplicate sample")
    groups = {}
    for group in ("gps", "near_prior", "ais"):
        rows = [r for r in entries if r["group"] == group]
        groups[group] = dict(
            windows=len(rows),
            tracks=len({r["ship"] for r in rows}),
            orbits=len({r["orbit"] for r in rows}),
        )
    return dict(
        groups=groups,
        windows=len(entries),
        products=len({r["candidate"]["product_id"] for r in entries}),
        reported_sizes=dict(Counter(r["size"] for r in entries if r["group"] == "ais")),
        ranges_sha256=digest(sorted(allowed)),
        ranges=len(allowed),
        compressed_bytes=sum(q[-1] for q in allowed.values()),
        storage_radius_m_max=max(
            b["bound_m"] for e in entries for b in e["plan"].values()
        ),
    )


def verify() -> str:
    public = load(PUBLIC)
    plan = public["plan"]
    stamp = digest(plan)
    if stamp != public["plan_sha256"] or plan["binding"] != binding():
        raise ValueError("Protocol, code or reference changed")
    return stamp


def roster(stamp: str) -> list[Row]:
    if verify() != stamp:
        raise ValueError("Unregistered plan")
    plan = load(PUBLIC)["plan"]
    private = load(PRIVATE)
    entries: list[Row] = private["entries"]
    if (
        digest(private) != plan["roster_sha256"]
        or outline(entries) != plan["layout"]
        or phase9b._environment() != plan["environment"]
        or ROOT.resolve() != ROOT
        or any(p.resolve() != p for p in ROOT.rglob("*"))
    ):
        raise ValueError("Changed private evidence, path or environment")
    return entries


def freeze() -> str:
    if PUBLIC.exists() or PRIVATE.exists() or RUN.exists():
        raise ValueError("Study already registered or opened")
    before = binding()
    proposal = load(ROOT / "candidates.json")
    preflight = load(ROOT / "preflight.json")
    nav = load(ROOT / "navigation-replay.json")
    rows = proposal["rows"]
    audit = proposal["audit"]
    if (
        digest(proposal) != preflight["proposal_sha256"]
        or set(nav["noaa"]) != set(DAYS)
        or preflight["inventory"]["external_matches"] != 0
        or digest([r["fixes"] for r in rows if r["source_kind"] == "reserve"])
        != nav["reserve_positions_sha256"]
        or any(
            v["subset"] != sha256_file(ROOT / (day + ".csv"))
            or v["subset"] != audit["sources"]["ais"]["hashes"][day]["subset"]
            for day, v in nav["noaa"].items()
        )
    ):
        raise ValueError("Preflight binding changed")
    entries = phase9c_native.layout(rows)
    expected = {
        src.folder(ROOT, e["candidate"])
        / "directory"
        / ("iw-" + pol.lower())
        / f"{offset}-{meta['end'] - int(offset)}.bin"
        for e in entries
        for pol, band in e["plan"].items()
        for offset, meta in band["directory"].items()
    }
    if expected != set((ROOT / "archive").rglob("*.bin")):
        raise ValueError("Unexpected TIFF directory bytes")
    if digest(entries) != preflight["layout_sha256"] or binding() != before:
        raise ValueError("Native replay or code changed")
    private = dict(entries=entries, audit=audit, preflight=preflight, navigation=nav)
    plan = dict(
        registered_utc=datetime.now(UTC).isoformat(),
        binding=before,
        environment=phase9b._environment(),
        roster_sha256=digest(private),
        layout=outline(entries),
        candidates=audit["candidates"],
        excluded=audit["exclusions"],
        inventory=preflight["inventory"],
        navigation_sha256=digest(nav),
        audit_sha256=digest(audit),
        measurements_opened=0,
        automatic_promotion=False,
    )
    publish_once(PRIVATE, _json(private))
    publish_once(PUBLIC, _json(dict(plan=plan, plan_sha256=digest(plan))))
    print("Registered windows", plan["layout"]["groups"])
    print(
        "Unique ranges",
        plan["layout"]["ranges"],
        "bytes",
        plan["layout"]["compressed_bytes"],
    )
    return verify()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify"))
    print(
        "Phase 9C plan",
        freeze() if parser.parse_args().action == "freeze" else verify(),
    )
