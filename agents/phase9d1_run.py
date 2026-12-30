"""Compare the fixed development grid on saved 9B and 9D rankings offline."""

from __future__ import annotations

import argparse
import hashlib
import math
from dataclasses import asdict
from pathlib import Path
from typing import Any

from shapely import STRtree
from shapely.geometry import Point

from agents import phase8f_sources as sources
from agents import phase8gb, phase9b, phase9b_test, phase9d, phase9d_run
from agents import phase8gb_screen as screen
from agents import phase9d1 as dev
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_inventory import ROOT as NL_ROOT
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_development.json"
NL = "c274058a70806758b7ac68bb0771540995d30c62441c84e04d70b33ffff336f2"
NE = "dee7bf1aee6c4a6e1b74e63e7b67e1d5d0090c0d5b0c67ff9b4cd920e33faf42"


def sources_checked() -> tuple[Row, Row]:
    nl, ne = phase9b_test.verify(), phase9d_run.verify()
    if digest(nl) != NL or digest(ne) != NE:
        raise ValueError("Development inputs changed")
    return nl, ne


def binding() -> Row:
    return dict(
        schema="phase9d1.development.v1",
        phase9b_sha256=NL,
        phase9d_sha256=NE,
        sha256_lf={
            path.name: phase9b._hash(path)
            for path in (
                phase9b.EVIDENCE.parent / "PHASE9D1_PLAN.md",
                Path(__file__),
                Path(dev.__file__),
            )
        },
        rules=[asdict(r) for r in dev.GRID],
        automatic_promotion=False,
        labels_admitted=0,
        recall=None,
        precision=None,
        false_alarms_per_water_km2=None,
    )


def saved(report: Row, roster: Path, folder: Path) -> list[tuple[Row, Row]]:
    private = phase9d._load(roster)
    if digest(private) != report["roster_sha256"]:
        raise ValueError("Changed development roster")
    entries = private["entries"]
    scores = [phase9d._load(folder / (e["token"] + ".json")) for e in entries]
    if folder == phase9d_run.SCORES:
        valid = digest([digest(s) for s in scores]) == report["scores_sha256"]
    else:
        valid = digest(scores) == report["private_results_sha256"]
    pairs = list(zip(entries, scores, strict=True))
    if not valid or any(
        s["failure"] is not None or s["token"] != e["token"] for e, s in pairs
    ):
        raise ValueError("Missing or changed development scores")
    return pairs


def water_points(
    entry: Row, score: Row, land: STRtree, projected: STRtree
) -> set[tuple[int, int]]:
    """Reconstruct 9B land membership from annotations and verify every surface."""
    folder = sources.folder(NL_ROOT, sources.candidate(entry["product"]))
    key = "annotation/iw-hh.xml"
    xml = read_metadata(folder / key)
    if hashlib.sha256(xml).hexdigest() != entry["archive"]["annotation_sha256"][key]:
        raise ValueError("Changed geolocation")
    left, top = entry["window"][:2]
    labels = []
    water = set()
    for p in score["ranking"]["rows"]:
        x, y = p["xy"]
        xy = locate(xml, top + y, left + x)
        gap = screen._distance(projected, screen._point(*xy))
        if not math.isfinite(gap):
            raise ValueError("Nonfinite shore distance")
        if land.query(Point(xy), predicate="within").size:
            labels.append("land")
        else:
            labels.append("near" if gap <= 500 else "far")
            water.add((x, y))
    if digest(labels) != score["surface_sha256"]:
        raise ValueError("Surface replay differs")
    return water


def replay(nl: Row, ne: Row) -> Row:
    matches = []
    for entry, score in saved(ne, phase9d.PRIVATE, phase9d_run.SCORES):
        case = dev.match(entry, score["ranking"])
        if case is not None:
            matches.append(case)
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    counts = [
        dict.fromkeys(STRATA, 0) for _ in range(len(dev.GRID) + len(dev.CONTROLS))
    ]
    for entry, score in saved(nl, phase9b.PRIVATE, phase9b_test.SCORES):
        water = water_points(entry, score, land, projected)
        for p, ref in dev.priority(score["ranking"]):
            if tuple(p["xy"]) in water:
                for i in dev.choices(p, ref):
                    counts[i][entry["stratum"]] += 1
    area = {s: nl["strata"][s]["evaluated_water_km2"] for s in STRATA}
    return dict(binding=binding(), **dev.compare(matches, counts, area))


def validate(report: Row, nl: Row, ne: Row) -> None:
    rows = report["grid"]
    priority = {b: ne["bins"][b]["primary"]["hits"]["priority"] for b in SIZE_BINS}
    strict = {b: ne["bins"][b]["primary"]["hits"]["strict"] for b in SIZE_BINS}
    area = {s: nl["strata"][s]["evaluated_water_km2"] for s in STRATA}
    if (
        digest(report["binding"]) != digest(binding())
        or len(rows) != len(dev.GRID)
        or report["controls"].keys() != dev.CONTROLS.keys()
        or report["priority"] != priority
        or rows[0]["hits"] != strict
        or report["water_km2"] != area
        or rows[0]["water"]
        != {s: nl["strata"][s]["counts"]["strict"]["water"] for s in STRATA}
    ):
        raise ValueError("Changed development scope or strict baseline")
    for row in [*rows, *report["controls"].values()]:
        upper = {s: limit(row["water"][s], area[s]) for s in STRATA}
        if (
            any(
                not math.isclose(row["upper_per_km2"][s], upper[s], rel_tol=1e-12)
                for s in STRATA
            )
            or row["within_limits"] != (max(upper.values()) <= TARGET)
            or row["overall"] != sum(row["hits"].values())
            or row["under25"] != sum(row["hits"][b] for b in dev.SMALL)
            or any(not strict[b] <= row["hits"][b] <= priority[b] for b in SIZE_BINS)
            or any(
                not rows[0]["water"][s]
                <= row["water"][s]
                <= nl["strata"][s]["counts"]["priority"]["water"]
                for s in STRATA
            )
        ):
            raise ValueError("Invalid development counts")
    best = dev.choose(rows, [r["under25"] for r in rows])
    retention, folds = report["under25_retention"], report["pass_reselection"]
    if (
        report["chosen_index"] != best
        or retention["hits"] != rows[best]["under25"]
        or retention["denominator"] != sum(priority[b] for b in dev.SMALL)
        or retention["denominator"] != folds["denominator"]
        or retention["passes"]
        != ne["bins"]["under25"]["metrics"]["retention"]["passes"]
        or retention["rate"] != retention["hits"] / retention["denominator"]
        or sum(folds["choices"].values()) != retention["passes"]
        or any(
            not 0 <= int(i) < len(rows) or not rows[int(i)]["within_limits"] or n < 1
            for i, n in folds["choices"].items()
        )
        or not 0 <= folds["hits"] <= folds["denominator"]
        or report["next_step"] != dev.next_step(retention, folds["hits"])
    ):
        raise ValueError("Invalid selection or pass totals")


def verify(*, local: bool = False) -> Row:
    nl, ne = sources_checked()
    record = phase9d._load(PUBLIC)
    report: Row = record["report"]
    if digest(report) != record["report_sha256"]:
        raise ValueError("Changed development evidence")
    validate(report, nl, ne)
    if local and digest(replay(nl, ne)) != digest(report):
        raise ValueError("Development replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--build", action="store_true")
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.build:
        if PUBLIC.exists():
            parser.error("Already built. Use --local to replay.")
        nl, ne = sources_checked()
        report = replay(nl, ne)
        validate(report, nl, ne)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    rows = report["grid"]
    i = report["chosen_index"]
    print("Within NL limits", sum(r["within_limits"] for r in rows), "of", len(rows))
    print("Development choice", i, dev.GRID[i])
    for name, row in dict(strict=rows[0], choice=rows[i], **report["controls"]).items():
        print(
            name,
            "under25",
            row["under25"],
            "overall",
            row["overall"],
            "water",
            row["water"],
        )
    print("Pass reselection", report["pass_reselection"])
    print("Development only", report["next_step"])
    print("Report SHA-256", digest(report))


if __name__ == "__main__":
    main()
