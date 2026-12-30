"""Acquire only frozen ranges, score once, then recount the three fixed lists."""

from __future__ import annotations

import argparse
import math
from collections import Counter
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents import phase9b, phase9d, phase9d_counts, phase9d_run, phase9d_windows
from agents import phase9d1_extension as ext
from agents import phase9d1_extension_freeze as freeze
from agents import phase9d1_margin as margin
from agents import phase9d1_passes as consistency
from agents import phase9d_acquire as acq
from agents.artifacts import digest
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
RUN = ext.RUN
MANIFEST = RUN / "acquisition.json"
START = RUN / "start.json"
SCORES = RUN / "scores"
PUBLIC = phase9b.EVIDENCE / "phase9d1_extension_results.json"
RULES = (0, 2, 20)


@contextmanager
def cache() -> Iterator[None]:
    """Use the original calibrated decoder with isolated paths in this CLI."""
    # These paths were imported by value in the frozen Phase 9D modules.
    paths = (
        (vars(acq), "RUN", RUN),
        (vars(phase9d_windows), "ROOT", ext.META),
        (vars(phase9d_run), "SCORES", SCORES),
    )
    before = [(module, key, module[key]) for module, key, _ in paths]
    with ext.staging():
        try:
            for module, key, value in paths:
                module[key] = value
            yield
        finally:
            for module, key, value in before:
                module[key] = value


def markers(entries: list[Row], start: Row) -> dict[Path, Row]:
    return {
        p: dict(r, plan_sha256=start["plan_sha256"])
        for p, r in acq.markers(entries, start["started_utc"]).items()
    }


def check(entries: list[Row], stamp: str) -> Row:
    manifest = phase9d._load(MANIFEST)
    start = phase9d._load(START)
    records = markers(entries, start)
    allowed = phase9d.requests(entries)
    states = manifest["tiles"]
    if (
        start != manifest["start"]
        or start["plan_sha256"] != stamp
        or start["ranges_sha256"] != digest(sorted(allowed))
        or start["started_utc"] > manifest["finished_utc"]
        or set(states) != set(allowed)
        or set(records) != set((RUN / "exposed").glob("*"))
        or any(phase9d._load(p) != record for p, record in records.items())
    ):
        raise ValueError("Changed range union, manifest or exposure records")
    expected = set()
    for key, state in states.items():
        if phase9d._load(RUN / "receipts" / (key + ".json")) != state:
            raise ValueError("Changed range receipt")
        if set(state) == {"sha256"}:
            acq.tile(key, allowed[key][-1], state["sha256"])
            expected.add(key + ".bin")
        elif state not in (dict(failure="short_read"), dict(failure="transport")):
            raise ValueError("Unknown range outcome")
    if {p.name for p in (RUN / "tiles").glob("*")} != expected or {
        p.name for p in (RUN / "receipts").glob("*")
    } != {k + ".json" for k in allowed}:
        raise ValueError("Unexpected cached files")
    return manifest


def fetch(key: str, request: phase9d.Request) -> Row:
    receipt = RUN / "receipts" / (key + ".json")
    if receipt.exists():
        return phase9d._load(receipt)
    if (RUN / "tiles" / (key + ".bin")).exists():
        raise ValueError("Unreceipted tile requires investigation")
    state = acq._fetch(key, request)
    publish_once(receipt, _json(state))
    return state


def acquire(entries: list[Row], stamp: str) -> None:
    allowed = phase9d.requests(entries)
    if MANIFEST.exists() or SCORES.exists():
        raise ValueError("Acquisition already closed")
    if not START.exists():
        RUN.mkdir(exist_ok=False)
        start = dict(
            plan_sha256=stamp,
            started_utc=datetime.now(UTC).isoformat(),
            ranges_sha256=digest(sorted(allowed)),
        )
        publish_once(START, _json(start))
    start = phase9d._load(START)
    if start["plan_sha256"] != stamp or start["ranges_sha256"] != digest(
        sorted(allowed)
    ):
        raise ValueError("Wrong study or ranges")
    records = markers(entries, start)
    for path, record in records.items():
        publish_once(path, _json(record))
    print("Recorded exposure before access for", len(records), "products.", flush=True)
    saved = {}
    with ThreadPoolExecutor(max_workers=4) as pool:
        jobs = {key: pool.submit(fetch, key, req) for key, req in allowed.items()}
        for key, job in jobs.items():
            saved[key] = job.result()
            if len(saved) % 100 == 0 or len(saved) == len(allowed):
                print("Range receipts", len(saved), "of", len(allowed), flush=True)
    manifest = dict(
        start=start, finished_utc=datetime.now(UTC).isoformat(), tiles=saved
    )
    publish_once(MANIFEST, _json(manifest))
    check(entries, stamp)
    print("Failed ranges", sum("failure" in v for v in saved.values()))
    print("Verified acquisition SHA-256", digest(manifest))


def case(entry: Row, item: Row) -> Row:
    row = dict(orbit=entry["orbit"], size=entry["size_bin"], failure=item["failure"])
    if item["failure"] is not None:
        return row
    x, y = entry["forecast"]["target"]
    left, top = entry["window"][:2]
    near = [
        p
        for xy, p in margin.ranked_peaks(item["ranking"])
        if math.dist(xy, (x - left, y - top)) <= 10
    ]
    if len(near) != item["result"]["priority"]["100"]:
        raise ValueError("Phase 7.5 proximity mismatch")
    hit = [any(margin.GRID[i].keep(p) for p in near) for i in RULES]
    if sorted(hit) != hit:
        raise ValueError("Lists are not nested")
    return dict(
        row,
        priority=bool(near),
        hits=hit,
        families={p.family for p in near if "single" in p.starts},
    )


def subset(rows: list[Row]) -> Row:
    valid = [r for r in rows if r["failure"] is None]
    return dict(
        planned=len(rows),
        failed=len(rows) - len(valid),
        scored=len(valid),
        priority=sum(r["priority"] for r in valid),
        retained={
            str(rule): sum(r["hits"][i] for r in valid) for i, rule in enumerate(RULES)
        },
    )


def gain(rows: list[Row], i: int, family: str) -> Row:
    """Count only additional forecasts, removing any overlap with earlier lists."""
    missed = [r for r in rows if not r["hits"][i - 1]]
    gains = Counter(r["orbit"] for r in missed if r["hits"][i])
    opportunities = {r["orbit"] for r in missed if family in r["families"]}
    if not set(gains) <= opportunities:
        raise ValueError("Inconsistent gain family")
    counts = dict(
        forecasts=gains.total(),
        passes=len(gains),
        largest=max(gains.values(), default=0),
    )
    return dict(
        **counts,
        opportunity_passes=len(opportunities),
        verdict=consistency.verdict(counts, dict(passes=len(opportunities))),
    )


def retention(rows: list[Row], i: int) -> Row:
    trials = [
        dict(
            orbit=r["orbit"],
            result={"priority": {"100": 1}, "strict": {"100": int(r["hits"][i])}},
        )
        for r in rows
    ]
    result = phase9d_counts.metric(trials, "retention")
    lower, leave = result["bootstrap_lower_95"], result["leave_one_pass_out"]
    return dict(
        result,
        fewer_than_20=len(rows) < 20,
        fewer_than_5_passes=result["passes"] < 5,
        bounds_unavailable=lower is None or leave is None,
        rate_at_least_85=result["rate"] >= 0.85 if rows else None,
        lower_at_least_75=lower >= 0.75 if lower is not None else None,
        deletion_at_least_75=leave[0] >= 0.75 if leave is not None else None,
    )


def aggregate(rows: list[Row]) -> Row:
    bins = {b: subset([r for r in rows if r["size"] == b]) for b in SIZE_BINS}
    small = [r for r in rows if r["size"] in SIZE_BINS[:2]]
    matched = [r for r in small if r["failure"] is None and r["priority"]]
    return dict(
        by_size_bin=bins,
        overall=subset(rows),
        under25=subset(small),
        retention={str(rule): retention(matched, i) for i, rule in enumerate(RULES)},
        gains=dict(
            hv_over_base=gain(matched, 1, "hv"), hh_over_hv=gain(matched, 2, "hh")
        ),
    )


def evaluate(entries: list[Row], stamp: str, *, score: bool) -> Row:
    if score and PUBLIC.exists():
        raise ValueError("Study is closed")
    manifest = check(entries, stamp)
    rows, hashes = [], []
    for entry in entries:
        path = SCORES / (entry["token"] + ".json")
        item = phase9d_run.visit(entry, manifest, score=score and not path.exists())
        hashes.append(digest(item))
        rows.append(case(entry, item))
        if len(rows) % 25 == 0 or len(rows) == len(entries):
            print("Windows accounted for", len(rows), "of", len(entries), flush=True)
    if {p.name for p in SCORES.iterdir()} != {e["token"] + ".json" for e in entries}:
        raise ValueError("Unexpected saved rankings")
    allowed = phase9d.requests(entries)
    acquired = [k for k, v in manifest["tiles"].items() if "sha256" in v]
    return dict(
        schema="phase9d1.extension.results.v1",
        plan_sha256=stamp,
        reference="phase75",
        acquisition_sha256=digest(manifest),
        scores_sha256=digest(hashes),
        attempted_ranges=len(allowed),
        acquired_ranges=len(acquired),
        acquired_bytes=sum(allowed[k][-1] for k in acquired),
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        labels_admitted=0,
        recall=None,
        precision=None,
        **aggregate(rows),
    )


def validate(report: Row, frozen: Row) -> None:
    layout = frozen["layout"]
    if (
        report["schema"] != "phase9d1.extension.results.v1"
        or report["plan_sha256"] != digest(frozen)
        or report["reference"] != "phase75"
        or report["development_only"] is not True
        or report["independent_testing"] is not False
        or report["automatic_promotion"] is not False
        or report["labels_admitted"] != 0
        or report["recall"] is not None
        or report["precision"] is not None
        or report["attempted_ranges"] != layout["ranges"]
        or not 0 <= report["acquired_ranges"] <= layout["ranges"]
        or not 0 <= report["acquired_bytes"] <= layout["compressed_bytes"]
        or (
            report["acquired_ranges"] == layout["ranges"]
            and report["acquired_bytes"] != layout["compressed_bytes"]
        )
    ):
        raise ValueError("Unexpected scope or acquisition")
    bins = report["by_size_bin"]
    if {b: v["planned"] for b, v in bins.items()} != layout["by_size_bin"]:
        raise ValueError("Changed cohort")
    for row in bins.values():
        hits = row["retained"]
        if not (
            0
            <= hits["0"]
            <= hits["2"]
            <= hits["20"]
            <= row["priority"]
            <= row["scored"]
            <= row["planned"]
            and row["planned"] == row["scored"] + row["failed"]
        ):
            raise ValueError("Inconsistent counts")
    for key, bands in (("overall", SIZE_BINS), ("under25", SIZE_BINS[:2])):
        total = report[key]
        if any(
            total[k] != sum(bins[b][k] for b in bands)
            for k in ("planned", "failed", "scored", "priority")
        ) or any(
            total["retained"][k] != sum(bins[b]["retained"][k] for b in bands)
            for k in ("0", "2", "20")
        ):
            raise ValueError("Inconsistent totals")
    small = report["under25"]
    for k, n in small["retained"].items():
        metric = report["retention"][k]
        lower = metric["bootstrap_lower_95"]
        leave = metric["leave_one_pass_out"]
        rate = n / small["priority"] if small["priority"] else None
        if (
            metric["hits"] != n
            or metric["denominator"] != small["priority"]
            or metric["rate"] != rate
            or not 0
            <= metric["passes"]
            <= min(small["priority"], layout["under25_rollup"]["distinct_orbits"])
            or metric["fewer_than_20"] != (small["priority"] < 20)
            or metric["fewer_than_5_passes"] != (metric["passes"] < 5)
            or metric["bounds_unavailable"] != (lower is None or leave is None)
            or metric["rate_at_least_85"]
            != (rate >= 0.85 if rate is not None else None)
            or metric["lower_at_least_75"]
            != (lower >= 0.75 if lower is not None else None)
            or metric["deletion_at_least_75"] != (leave[0] >= 0.75 if leave else None)
        ):
            raise ValueError("Retention mismatch")
    for key, lower, upper in (("hv_over_base", "0", "2"), ("hh_over_hv", "2", "20")):
        added = report["gains"][key]
        count = small["retained"][upper] - small["retained"][lower]
        opportunities = added["opportunity_passes"]
        if (
            added["forecasts"] != count
            or not 0
            <= added["passes"]
            <= opportunities
            <= report["retention"]["2"]["passes"]
            or not 0 <= added["largest"] <= count <= added["passes"] * added["largest"]
            or added["verdict"]
            != consistency.verdict(added, dict(passes=opportunities))
        ):
            raise ValueError("Gain mismatch")


def verify() -> Row:
    payload = phase9d._load(PUBLIC)
    report: Row = payload["report"]
    if digest(report) != payload["report_sha256"]:
        raise ValueError("Changed evidence")
    validate(report, freeze.plan())
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--acquire", metavar="FROZEN_DIGEST")
    mode.add_argument("--score", metavar="FROZEN_DIGEST")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.verify:
        print("Verified report SHA-256", digest(verify()))
        return
    frozen = freeze.plan()
    stamp = digest(frozen)
    if not args.local and (args.acquire or args.score) != stamp:
        raise ValueError("Wrong extension digest")
    entries = freeze.roster(frozen, replay=bool(args.acquire) and not START.exists())
    with cache():
        if args.acquire:
            acquire(entries, stamp)
            return
        report = evaluate(entries, stamp, score=bool(args.score))
    validate(report, frozen)
    if args.score:
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    elif phase9d._load(PUBLIC) != dict(report=report, report_sha256=digest(report)):
        raise ValueError("Offline recount differs")
    print("Report SHA-256", digest(report))
    for name in ("overall", "under25", "gains"):
        print(name, report[name])


if __name__ == "__main__":
    main()
