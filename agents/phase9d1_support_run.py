"""Build and verify the Phase 9D.1 spatial support comparison offline."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gb, phase9b, phase9b_test, phase9d, phase9d_run
from agents import phase9d1 as prior
from agents import phase9d1_run as source
from agents import phase9d1_support as study
from agents.artifacts import digest
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_support.json"
PLAN = "47b3da0a98f23294ffb17d7c9791f1d7a8eb3b640c06b69132d4ce342cf0293b"
PRIOR = "dccca3117a82cf880287a01ad073a84f219744d55358d7ad4364478da3cde7cc"


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_SUPPORT_PLAN.md") != PLAN:
        raise ValueError("Changed development plan")
    return dict(
        schema="phase9d1.support.v1",
        plan_sha256_lf=PLAN,
        prior_report_sha256=PRIOR,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        labels_admitted=0,
        recall=None,
        precision=None,
        false_alarms_per_water_km2=None,
    )


def replay(previous: Row) -> Row:
    nl, ne = source.sources_checked()
    matches = []
    for entry, score in source.saved(ne, phase9d.PRIVATE, phase9d_run.SCORES):
        case = study.match(entry, score["ranking"])
        result = score["result"]
        peaks = case.peaks if case else []
        if (
            len(peaks) != result["priority"]["100"]
            or sum(p.strict for p in peaks) != result["strict"]["100"]
        ):
            raise ValueError("Changed Phase 9D gate or reference")
        if case is not None:
            matches.append(case)
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    water: dict[str, list[study.Peak]] = {s: [] for s in STRATA}
    for entry, score in source.saved(nl, phase9b.PRIVATE, phase9b_test.SCORES):
        points = source.water_points(entry, score, land, projected)
        added = [p for xy, p in study.ranked_peaks(score["ranking"]) if xy in points]
        if (
            len(added) != score["counts"]["priority"]["water"]
            or sum(p.strict for p in added) != score["counts"]["strict"]["water"]
        ):
            raise ValueError("Changed Phase 9B surface or reference")
        water[entry["stratum"]].extend(added)
    return dict(
        binding=binding(), **study.compare(matches, water, previous["water_km2"])
    )


def validate(report: Row, previous: Row) -> None:
    rows = report["grid"]
    original = previous["grid"]
    base = original[0]
    area = previous["water_km2"]
    if (
        digest(previous) != PRIOR
        or report["binding"] != binding()
        or len(rows) != len(study.GRID)
        or report["priority"] != previous["priority"]
        or report["water_km2"] != area
        or limit(base["water"]["coastal"] + 1, area["coastal"]) <= TARGET
    ):
        raise ValueError("Changed study scope or coastal budget")
    for i, rule in enumerate(study.GRID):
        r = rows[i]
        anchor = original[rule.anchor]
        hits, counts = r["hits"], r["water"]
        expected = study.row(i, hits, counts, area)
        if (
            any(r[k] != v for k, v in expected.items() if k != "upper_per_km2")
            or any(
                not math.isclose(
                    r["upper_per_km2"][s], expected["upper_per_km2"][s], rel_tol=1e-12
                )
                for s in STRATA
            )
            or any(
                not base["hits"][b] <= hits[b] <= anchor["hits"][b] for b in SIZE_BINS
            )
            or any(
                not base["water"][s] <= counts[s] <= anchor["water"][s] for s in STRATA
            )
            or (
                not rule.active()
                and (hits != anchor["hits"] or counts != anchor["water"])
            )
        ):
            raise ValueError("Reference, anchor or filter totals differ")
    totals = [r["under25"] for r in rows]
    best = {
        name: study.choose(rows, totals, keys) for name, keys in study.GROUPS.items()
    }
    folds = report["pass_reselection"]
    retention = report["under25_retention"]
    reference = previous["under25_retention"]
    if (
        report["best_by_features"] != best
        or retention["hits"] != totals[best["all"]]
        or retention["denominator"] != reference["denominator"]
        or retention["passes"] != reference["passes"]
        or retention["rate"] != retention["hits"] / retention["denominator"]
        or folds["denominator"] != retention["denominator"]
        or not base["under25"] <= folds["hits"] <= folds["denominator"]
        or sum(folds["choices"].values()) != retention["passes"]
        or any(
            n < 1 or not 0 <= int(i) < len(rows) or not rows[int(i)]["within_limits"]
            for i, n in folds["choices"].items()
        )
        or report["development_criteria_met"]
        != (prior.next_step(retention, folds["hits"]) == "independent_protocol")
    ):
        raise ValueError("Selection or pass summary differs")
    for a in study.ANCHORS:
        info = report["diagnostics"][str(a)]
        ceilings = info["coastal_ceiling"]
        if (
            info["missed_forecasts_with_addition"]
            != original[a]["under25"] - base["under25"]
            or any(
                sum(v["peaks"] for v in info["extra_water"][s].values())
                != original[a]["water"][s] - base["water"][s]
                for s in STRATA
            )
            or any(
                not base["under25"]
                <= ceilings[k]
                <= ceilings["all"]
                <= original[a]["under25"]
                for k in study.GROUPS
            )
            or any(
                totals[i] > ceilings[k]
                for k, features in study.GROUPS.items()
                for i, rule in enumerate(study.GRID)
                if rule.anchor == a
                and rule.active().issubset(features)
                and rows[i]["water"]["coastal"] == base["water"]["coastal"]
            )
        ):
            raise ValueError("Inconsistent peak diagnostics")


def verify(*, local: bool = False) -> Row:
    previous = source.verify()
    data = phase9d._load(PUBLIC)
    report: Row = data["report"]
    if digest(report) != data["report_sha256"]:
        raise ValueError("Changed support evidence")
    validate(report, previous)
    if local and digest(replay(previous)) != digest(report):
        raise ValueError("Private replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.build:
        if PUBLIC.exists():
            parser.error("Use --local to check existing results")
        previous = source.verify()
        if digest(previous) != PRIOR:
            raise ValueError("Changed prior comparison")
        report = replay(previous)
        validate(report, previous)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    rows = report["grid"]
    print("Phase 7.5 reference. Development only.")
    print("Within NL limits", sum(r["within_limits"] for r in rows), "of", len(rows))
    for key, i in report["best_by_features"].items():
        r = rows[i]
        print(
            key,
            i,
            "under25",
            r["under25"],
            "overall",
            r["overall"],
            "water",
            r["water"],
        )
    print("Selected", study.GRID[report["best_by_features"]["all"]])
    print("Reselection", report["pass_reselection"])
    print("Development criteria met", report["development_criteria_met"])
    print("Report SHA-256", digest(report))


if __name__ == "__main__":
    main()
