"""Score Phase 9D exactly once, or verify saved rankings without redetection."""

from __future__ import annotations

import argparse
from typing import Any

from agents import phase9b, phase9d
from agents import phase9d_acquire as acq
from agents import phase9d_counts as stats
from agents import phase9d_windows as windows
from agents.artifacts import digest
from agents.phase9b_windows import WindowError, rank
from agents.phase9d import RUN
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
SCORES = RUN / "scores"
REPORT = phase9b.EVIDENCE / "phase9d_results.json"


def visit(entry: Row, manifest: Row, *, score: bool) -> Row:
    path = SCORES / (entry["token"] + ".json")
    previous = {} if score else phase9d._load(path)
    try:
        image, calibration = windows.decode(entry, manifest)
        ranked = rank(image) if score else previous["ranking"]
        item: Row = dict(
            failure=None,
            ranking=ranked,
            calibration=calibration,
            result=windows.compare(entry, ranked),
        )
    except WindowError as exc:
        item = dict(failure=str(exc), result=None)
    item["token"] = entry["token"]
    if score:
        publish_once(path, _json(item))
    if read_metadata(path, 64 * 1024**2) != _json(item):
        raise ValueError("Saved Phase 9D record differs")
    return item


def evaluate(stamp: str, *, score: bool) -> Row:
    if stamp != acq.APPROVED or (score and (SCORES.exists() or REPORT.exists())):
        raise ValueError("Wrong digest or already scored")
    entries = acq.roster()
    manifest = acq.check(entries)
    if score:
        SCORES.mkdir(exist_ok=False)
    cases = []
    hashes = []
    for entry in entries:
        item = visit(entry, manifest, score=score)
        hashes.append(digest(item))
        case = {
            k: entry[k]
            for k in ("ship", "orbit", "size_bin", "season", "subregion", "transceiver")
        }
        case["permit_corroborated"] = (
            "corroborated" if entry["permit_corroborated"] else "uncorroborated"
        )
        cases.append(dict(case, failure=item["failure"], result=item["result"]))
        if len(cases) % 20 == 0 or len(cases) == len(entries):
            print("Windows accounted for", len(cases), "of", len(entries), flush=True)
    if {p.name for p in SCORES.iterdir()} != {r["token"] + ".json" for r in entries}:
        raise ValueError("Unexpected score files")
    requests = phase9d.requests(entries)
    acquired = {k for k, v in manifest["tiles"].items() if "sha256" in v}
    report = dict(
        schema="phase9d.results.v1",
        plan_sha256=stamp,
        roster_sha256=acq.plan()["roster_sha256"],
        analysis_sha256_lf=manifest["start"]["analysis_sha256_lf"],
        acquisition_sha256=digest(manifest),
        scores_sha256=digest(hashes),
        exposed_orbits=len({r["orbit"] for r in entries}),
        exposed_windows=len(entries),
        exposed_products=len({r["candidate"]["product_id"] for r in entries}),
        attempted_ranges=len(requests),
        acquired_ranges=len(acquired),
        acquired_bytes=sum(requests[k][-1] for k in acquired),
        gate_m=100,
        labels_admitted=0,
        automatic_promotion=False,
        recall=None,
        precision=None,
        **stats.aggregate(cases),
    )
    if score:
        validate(report, acq.plan())
        publish_once(REPORT, _json(dict(report=report, report_sha256=digest(report))))
    return report


def validate(report: Row, plan: Row) -> None:
    layout = plan["layout"]
    if (
        report["schema"] != "phase9d.results.v1"
        or report["plan_sha256"] != acq.APPROVED
        or report["roster_sha256"] != plan["roster_sha256"]
        or report["analysis_sha256_lf"] != acq.analysis()
        or report["gate_m"] != 100
        or report["automatic_promotion"] is not False
        or report["labels_admitted"] != 0
        or report["recall"] is not None
        or report["precision"] is not None
        or report["exposed_orbits"] != layout["distinct_orbits"]
        or report["exposed_products"] != layout["distinct_products"]
        or report["exposed_windows"] != layout["windows"]
        or report["attempted_ranges"] != layout["ranges"]
        or not 0 <= report["acquired_ranges"] <= layout["ranges"]
        or not 0 <= report["acquired_bytes"] <= layout["compressed_bytes"]
        or (report["acquired_ranges"] == layout["ranges"])
        != (report["acquired_bytes"] == layout["compressed_bytes"])
        or report["bootstrap"]
        != dict(unit="orbit", seed=stats.SEED, resamples=stats.DRAWS)
    ):
        raise ValueError("Changed scope or acquisition")
    sizes = dict(
        layout["by_size_bin"],
        under25=layout["under25_rollup"]["windows"],
        all=layout["windows"],
    )
    if set(report["bins"]) != set(sizes):
        raise ValueError("Incomplete size groups")
    for label, count in sizes.items():
        group = report["bins"][label]
        metrics = group["metrics"]
        primary = group["primary"]
        retention = metrics["retention"]
        outcome = stats.decision(
            retention, group["chance"]["strict"]["independent_tail"]
        )
        if (
            group["planned"] != count
            or group["scored"] + sum(group["failures"].values()) != count
            or group["distinct_transmitters"] != group["scored"]
            or primary != group["by_radius_m"]["100"]
            or outcome != group["decision"]
            or retention["denominator"] != primary["hits"]["priority"]
            or retention["hits"] != primary["hits"]["strict"]
            or sum(group["losses"].values())
            != retention["denominator"] - retention["hits"]
        ):
            raise ValueError("Inconsistent bin or decision")


def verify(*, local: bool = False) -> Row:
    public = phase9d._load(REPORT)
    report: Row = public["report"]
    if digest(report) != public["report_sha256"]:
        raise ValueError("Changed report digest")
    validate(report, acq.plan())
    if local and _json(evaluate(acq.APPROVED, score=False)) != _json(report):
        raise ValueError("Private Phase 9D replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--score", metavar="APPROVED_DIGEST")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.score:
        evaluate(args.score, score=True)
    report = verify(local=args.local)
    print("Report SHA-256", digest(report))
    for key in (*SIZE_BINS, "under25", "all"):
        group = report["bins"][key]
        m = group["metrics"]["retention"]
        print(
            key,
            "scored",
            group["scored"],
            "retained",
            m["hits"],
            "of",
            m["denominator"],
            "priority passes",
            m["passes"],
            group["decision"],
        )


if __name__ == "__main__":
    main()
