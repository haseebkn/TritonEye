"""Stage, freeze, or verify Phase 9D metadata before any Sentinel-1 pixel access."""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents import (
    phase8f_sources,
    phase9b,
    phase9b_acquire,
    phase9b_test,
    phase9c,
    phase9c_run,
    phase9d_ais,
    phase9d_native,
    phase9d_sources,
)
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_measurements import Measurement
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Request = tuple[str, Measurement, int, int]
PUBLIC = phase9b.EVIDENCE / "phase9d_preregistration.json"
PRIVATE = phase9d_sources.ROOT / "roster.json"
RUN = phase9d_sources.ROOT / "run"
MODULES = (
    "phase9d",
    "phase9d_sources",
    "phase9d_ais",
    "phase9d_native",
    "phase9c_ais",
    "phase9c_native",
    "phase8f_forecast",
    "phase8f_shore",
    "phase8f_geoid",
    "phase8gf_ais",
)


def _load(path: Path) -> Row:
    obj: Row = json.loads(read_metadata(path, 64 * 1024**2))
    return obj


def binding() -> Row:
    """Bind the unchanged Phase 9D protocol, code, and Phase 9A-9C commitments."""
    proto = phase9b._hash(phase9d_sources.PROTOCOL)
    if proto != phase9d_sources.PROTOCOL_SHA256_LF:
        raise ValueError("Phase 9D protocol changed")
    return dict(
        protocol_sha256_lf=proto,
        code_sha256_lf={
            m: phase9b._hash(REPO_ROOT / "agents" / f"{m}.py") for m in MODULES
        },
        reference=phase9b.commitments(),
        phase9b_results_sha256=digest(phase9b_test.verify()),
        phase9c_plan_sha256=phase9c.verify(),
        phase9c_results_sha256=digest(phase9c_run.verify()),
    )


def requests(entries: list[Row]) -> dict[str, Request]:
    result: dict[str, Request] = {}
    for entry in entries:
        for key, req in phase9b_acquire._requests(entry).items():
            if result.setdefault(key, req) != req:
                raise ValueError("Conflicting Phase 9D storage range")
    return result


def outline(entries: list[Row]) -> Row:
    if not entries:
        raise ValueError("Empty Phase 9D sample")
    if len({e["token"] for e in entries}) != len(entries):
        raise ValueError("Duplicate Phase 9D target token")
    if len({e["ship"] for e in entries}) != len(entries):
        raise ValueError("Duplicate Phase 9D transmitter across study")
    allowed = requests(entries)
    by_size = Counter(e["size_bin"] for e in entries)
    by_size_complete = {k: by_size.get(k, 0) for k in phase9d_ais.SIZE_BINS}
    by_size_orbits = {
        k: len({e["orbit"] for e in entries if e["size_bin"] == k})
        for k in phase9d_ais.SIZE_BINS
    }
    under25_rows = [e for e in entries if e["size_bin"] in ("5to14", "15to24")]
    return dict(
        windows=len(entries),
        distinct_transmitters=len({e["ship"] for e in entries}),
        distinct_orbits=len({e["orbit"] for e in entries}),
        distinct_products=len({e["candidate"]["product_id"] for e in entries}),
        by_size_bin=by_size_complete,
        orbits_by_size_bin=by_size_orbits,
        under25_rollup=dict(
            windows=len(under25_rows),
            distinct_orbits=len({e["orbit"] for e in under25_rows}),
        ),
        by_transceiver=dict(sorted(Counter(e["transceiver"] for e in entries).items())),
        by_permit_corroborated=dict(
            corroborated=sum(bool(e["permit_corroborated"]) for e in entries),
            uncorroborated=sum(not e["permit_corroborated"] for e in entries),
        ),
        by_season=dict(sorted(Counter(e["season"] for e in entries).items())),
        by_subregion=dict(sorted(Counter(e["subregion"] for e in entries).items())),
        by_platform=dict(sorted(Counter(e["platform"] for e in entries).items())),
        annotation_files=len(
            {
                (e["candidate"]["product_id"], k)
                for e in entries
                for k in e["archive"]["annotation_sha256"]
            }
        ),
        directory_ranges=len(
            {
                (e["candidate"]["product_id"], pol, off)
                for e in entries
                for pol, band in e["plan"].items()
                for off in band["directory"]
            }
        ),
        ranges=len(allowed),
        compressed_bytes=sum(q[-1] for q in allowed.values()),
        ranges_sha256=digest(sorted(allowed)),
        storage_radius_m_max=max(
            b["bound_m"] for e in entries for b in e["plan"].values()
        ),
    )


def _verify_directory_files(entries: list[Row]) -> None:
    expected = {
        phase8f_sources.folder(phase9d_sources.ROOT, e["candidate"])
        / "directory"
        / ("iw-" + pol.lower())
        / f"{offset}-{meta['end'] - int(offset)}.bin"
        for e in entries
        for pol, band in e["plan"].items()
        for offset, meta in band["directory"].items()
    }
    actual = set((phase9d_sources.ROOT / "archive").rglob("*.bin"))
    if not expected <= actual:
        raise ValueError("Missing cached TIFF directory header bytes")


def _build(*, online: bool) -> tuple[Row, Row]:
    bound = binding()
    env = phase9b._environment()
    selected_passes, reserve_orbits, guards, anchors, clearance_audit = (
        phase9d_sources.draw_passes(online=online)
    )
    extracts, ais_download_audit = phase9d_ais.stage_ais(selected_passes, online=online)
    fleet, permits_audit = phase9d_ais.load_permits(online=online)
    candidates, screening_audit = phase9d_ais.screen_candidates(
        selected_passes, extracts, fleet, guards, anchors
    )
    planner = phase9d_native.NativePlanner(online=online)
    entries, selection_dropped = phase9d_ais.greedy_select(
        candidates, validator=planner.plan_target
    )
    phase9d_sources.check_staging()
    _verify_directory_files(entries)

    private = dict(
        entries=entries,
        selected_orbits=[p["orbit"] for p in selected_passes],
        reserve_orbits=reserve_orbits,
        clearance=clearance_audit,
        ais_download=ais_download_audit,
        permits=permits_audit,
        screening=screening_audit,
        selection_dropped=selection_dropped,
    )
    plan = dict(
        schema="phase9d.preregistration.v1",
        binding=bound,
        environment=env,
        clearance=clearance_audit,
        ais=dict(
            download=ais_download_audit,
            permits=permits_audit,
            screening=screening_audit,
            selection_dropped=selection_dropped,
        ),
        layout=outline(entries),
        roster_sha256=digest(private),
        imagery_authorized=False,
        measurements_opened=0,
        scored_windows=0,
        labels_admitted=0,
        automatic_promotion=False,
        pretraining_overlap="unknown",
        recall=None,
        precision=None,
    )
    return private, plan


def verify(*, local: bool = False) -> str:
    """Verify public commitments without private files; --local replays offline."""
    published = _load(PUBLIC)
    plan = published["plan"]
    stamp = digest(plan)
    if (
        stamp != published["plan_sha256"]
        or plan["schema"] != "phase9d.preregistration.v1"
        or plan["binding"] != binding()
        or plan["imagery_authorized"] is not False
        or plan["measurements_opened"] != 0
        or plan["scored_windows"] != 0
        or plan["labels_admitted"] != 0
        or plan["automatic_promotion"] is not False
        or plan["recall"] is not None
        or plan["precision"] is not None
    ):
        raise ValueError("Changed Phase 9D preregistration or scope")
    if local:
        phase9d_sources.check_staging()
        private, replay = _build(online=False)
        # registered_utc is recorded once at freeze time, outside replay.
        replay_with_time = dict(replay, registered_utc=plan["registered_utc"])
        if (
            _json(replay_with_time) != _json(plan)
            or read_metadata(PRIVATE, 64 * 1024**2) != _json(private)
            or digest(replay_with_time) != stamp
        ):
            raise ValueError("Phase 9D offline replay differs from frozen record")
    return stamp


def freeze() -> str:
    """Run two identical offline replays and write the Gate 1 preregistration once."""
    if PUBLIC.exists() or PRIVATE.exists() or RUN.exists():
        raise ValueError("Phase 9D already frozen or opened")
    first_priv, first_plan = _build(online=False)
    print("First offline roster SHA-256:", first_plan["roster_sha256"], flush=True)
    second_priv, second_plan = _build(online=False)
    if _json(first_priv) != _json(second_priv) or _json(first_plan) != _json(
        second_plan
    ):
        raise ValueError("Two offline Phase 9D selections differ")
    plan = dict(first_plan, registered_utc=datetime.now(UTC).isoformat())
    stamp = digest(plan)
    publish_once(PRIVATE, _json(first_priv))
    publish_once(PUBLIC, _json(dict(plan=plan, plan_sha256=stamp)))
    return verify(local=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="mode", required=True)
    stage_cmd = commands.add_parser(
        "stage", help="Live clearance, AIS/permit download, and native metadata staging"
    )
    stage_cmd.add_argument(
        "--passes-only",
        action="store_true",
        help="Stop after live clearance, SAFE verification, and the 20-pass draw",
    )
    commands.add_parser("freeze", help="Two offline replays, then write Gate 1 freeze")
    verify_cmd = commands.add_parser("verify", help="Verify public or local freeze")
    verify_cmd.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.mode == "stage":
        if PUBLIC.exists() or PRIVATE.exists() or RUN.exists():
            raise ValueError("Phase 9D metadata staging has already closed")
        if args.passes_only:
            _, _, _, _, clearance = phase9d_sources.draw_passes(online=True)
            print(
                "Cleared and drew passes:",
                json.dumps(clearance, indent=2, sort_keys=True),
            )
        else:
            _, plan = _build(online=True)
            print(
                "Staged Phase 9D layout:",
                json.dumps(plan["layout"], indent=2, sort_keys=True),
            )
    elif args.mode == "freeze":
        print("Phase 9D frozen plan_sha256:", freeze())
    else:
        print("Phase 9D verified plan_sha256:", verify(local=args.local))


if __name__ == "__main__":
    main()
