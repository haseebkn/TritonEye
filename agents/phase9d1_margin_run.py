"""Reproduce the Phase 9D.1 HV margin comparison without reading measurements."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gb, phase9b, phase9b_test, phase9d, phase9d_run
from agents import phase9d1 as prior
from agents import phase9d1_margin as study
from agents import phase9d1_run as source
from agents import phase9d1_support_run as support
from agents.artifacts import digest
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_margin.json"
PLAN = "b69b886649102acd95b1b48835b681cc38a953b281ac5c3daec3dbbf8302a546"
PREVIOUS = "397f35c0ff1e96182cafe4647095ca4abcad414f72ddb9f8871b0fd5aaef7c8f"


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_MARGIN_PLAN.md") != PLAN:
        raise ValueError("Changed margin comparison plan")
    return dict(
        schema="phase9d1.margin.v1",
        plan_sha256_lf=PLAN,
        support_report_sha256=PREVIOUS,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        labels_admitted=0,
        precision=None,
        recall=None,
        false_alarms_per_water_km2=None,
    )


def _starts(previous: Row, matches: list[study.Match], water: study.Water) -> None:
    """Check each starting list before taking its union with support row 35."""
    for a in study.STARTS:
        expected = (
            source.verify()["controls"]["both"]
            if a == "single"
            else previous["grid"][int(a)]
        )
        hits = {
            b: sum(m.size == b and any(a in p.starts for p in m.peaks) for m in matches)
            for b in SIZE_BINS
        }
        counts = {
            s: sum(a in p.starts for window in water[s] for p in window) for s in STRATA
        }
        if hits != expected["hits"] or counts != expected["water"]:
            raise ValueError("Starting list drift")


def replay(previous: Row) -> Row:
    if digest(previous) != PREVIOUS:
        raise ValueError("Changed support evidence")
    nl, ne = source.sources_checked()
    matches = []
    for entry, score in source.saved(ne, phase9d.PRIVATE, phase9d_run.SCORES):
        x, y = entry["forecast"]["target"]
        left, top = entry["window"][:2]
        near = [
            p
            for xy, p in study.ranked_peaks(score["ranking"])
            if math.dist(xy, (x - left, y - top)) <= 10
        ]
        if len(near) != score["result"]["priority"]["100"]:
            raise ValueError("Phase 7.5 forecast gate changed")
        if near:
            matches.append(study.Match(entry["orbit"], entry["size_bin"], near))
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    water: study.Water = {s: [] for s in STRATA}
    for entry, score in source.saved(nl, phase9b.PRIVATE, phase9b_test.SCORES):
        points = source.water_points(entry, score, land, projected)
        peaks = [p for xy, p in study.ranked_peaks(score["ranking"]) if xy in points]
        if len(peaks) != score["counts"]["priority"]["water"]:
            raise ValueError("Phase 7.5 water count changed")
        water[entry["stratum"]].append(peaks)
    _starts(previous, matches, water)
    return dict(
        binding=binding(), **study.compare(matches, water, previous["water_km2"])
    )


def validate(report: Row, previous: Row) -> None:
    base = previous["grid"][35]
    rows = report["grid"]
    area = previous["water_km2"]
    if (
        digest(previous) != PREVIOUS
        or report["binding"] != binding()
        or report["priority"] != previous["priority"]
        or report["water_km2"] != area
        or report["headroom"] != study.headroom(base["water"], area)
        or len(rows) != len(study.GRID)
        or rows[0]["hits"] != base["hits"]
        or rows[0]["water"] != base["water"]
    ):
        raise ValueError("Changed reference or study scope")
    for i, r in enumerate(rows):
        hits, counts = r["hits"], r["water"]
        expected = study.row(i, hits, counts, area)
        if (
            set(hits) != set(SIZE_BINS)
            or set(counts) != set(STRATA)
            or any(r[k] != v for k, v in expected.items() if k != "upper_per_km2")
            or any(
                not math.isclose(
                    r["upper_per_km2"][s], expected["upper_per_km2"][s], rel_tol=1e-12
                )
                for s in STRATA
            )
            or any(
                not base["hits"][b] <= hits[b] <= report["priority"][b]
                for b in SIZE_BINS
            )
        ):
            raise ValueError("Invalid margin comparison row")
        if i:
            _check_additions(r, study.GRID[i], report, base)
    totals = [r["under25"] for r in rows]
    best = {k: study.choose(rows, totals, k) for k in study.GROUPS}
    retention, folds = report["under25_retention"], report["pass_reselection"]
    reference = previous["under25_retention"]
    if (
        report["best"] != best
        or retention["hits"] != totals[best["all"]]
        or retention["denominator"] != reference["denominator"]
        or retention["passes"] != reference["passes"]
        or retention["rate"] != retention["hits"] / retention["denominator"]
        or folds["denominator"] != retention["denominator"]
        or not totals[0] <= folds["hits"] <= folds["denominator"]
        or sum(folds["choices"].values()) != retention["passes"]
        or any(
            n < 1 or not 0 <= int(i) < len(rows) or not rows[int(i)]["within_limits"]
            for i, n in folds["choices"].items()
        )
        or report["development_criteria_met"]
        != (prior.next_step(retention, folds["hits"]) == "independent_protocol")
    ):
        raise ValueError("Invalid selection or pass summary")


def _check_additions(r: Row, rule: study.Rule, report: Row, base: Row) -> None:
    """Reconcile grid rows against the separately counted family profiles."""
    info = report["diagnostics"][rule.start]
    profiles = info["profiles"]
    ceiling = info["maximum_additional_matches"]
    missed = report["under25_retention"]["denominator"] - base["under25"]
    gains = r["under25"] - base["under25"]
    possible = []
    counts = base["water"].copy()
    for family, cut in (("hh", rule.hh), ("hv", rule.hv)):
        if cut == "off":
            continue
        group = profiles[family]
        possible.append(group["missed"]["survivors"][str(cut)])
        for s in STRATA:
            counts[s] += group["water"][s]["survivors"][str(cut)]
    if (
        counts != r["water"]
        or not max(possible) <= gains <= sum(possible)
        or not 0 <= ceiling <= missed
        or (r["within_limits"] and gains > ceiling)
    ):
        raise ValueError("Inconsistent trigger counts or retention ceiling")


def verify(*, local: bool = False) -> Row:
    previous = support.verify()
    data = phase9d._load(PUBLIC)
    report: Row = data["report"]
    if digest(report) != data["report_sha256"]:
        raise ValueError("Changed margin evidence")
    validate(report, previous)
    if local and digest(replay(previous)) != digest(report):
        raise ValueError("Private margin replay differs")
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
        previous = support.verify()
        report = replay(previous)
        validate(report, previous)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    rows = report["grid"]
    print("Phase 7.5 reference. Development only.")
    print("Within NL limits", sum(r["within_limits"] for r in rows), "of", len(rows))
    for k, i in report["best"].items():
        r = rows[i]
        print(
            k, i, "under25", r["under25"], "overall", r["overall"], "water", r["water"]
        )
    print("Selected", study.GRID[report["best"]["all"]])
    print("Pass reselection", report["pass_reselection"])
    print(
        "Maximum additional matches",
        {a: d["maximum_additional_matches"] for a, d in report["diagnostics"].items()},
    )
    print("Development criteria met", report["development_criteria_met"])
    print("Report SHA-256", digest(report))


if __name__ == "__main__":
    main()
