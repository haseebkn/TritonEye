"""Reproduce the Phase 9D.1 pass consistency analysis without radar measurements."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gb, phase9b, phase9b_test, phase9d, phase9d_run
from agents import phase9c_native as native
from agents import phase9d1 as prior
from agents import phase9d1_margin as margin
from agents import phase9d1_margin_run as margin_run
from agents import phase9d1_passes as study
from agents import phase9d1_run as source
from agents.artifacts import digest
from agents.phase9b_counts import limit
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_passes.json"
PLAN = "4fd0deb5ba1f7637c9623558e0e13205221861cf3272253647f6e08c274cc443"
PREVIOUS = "9b575ba9b192937f500f42f1870e2593a4f84a6456b05aed19a5a4431ea39f72"


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_PASSES_PLAN.md") != PLAN:
        raise ValueError("Changed pass consistency plan")
    return dict(
        schema="phase9d1.passes.v1",
        plan_sha256_lf=PLAN,
        margin_report_sha256=PREVIOUS,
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


def load(previous: Row) -> tuple[list[study.Case], dict[str, list[study.Window]]]:
    """Read saved rankings and reproduce every earlier margin row before use."""
    nl, ne = source.sources_checked()
    cases = []
    for entry, score in source.saved(ne, phase9d.PRIVATE, phase9d_run.SCORES):
        x, y = entry["forecast"]["target"]
        left, top = entry["window"][:2]
        near = [
            p
            for xy, p in margin.ranked_peaks(score["ranking"])
            if math.dist(xy, (x - left, y - top)) <= 10
        ]
        if len(near) != score["result"]["priority"]["100"]:
            raise ValueError("Phase 7.5 forecast gate changed")
        if near:
            level = [c["median_db"] for c in score["calibration"]["calibration"]]
            if native.BANDS != ("HH", "HV") or len(level) != 2:
                raise ValueError("Changed band order")
            match = margin.Match(entry["orbit"], entry["size_bin"], near)
            cases.append(study.Case(match, *level))
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    windows: dict[tuple[str, int], study.Window] = {}
    areas = {
        (s, b["block"]): b["evaluated_water_km2"]
        for s in STRATA
        for b in nl["strata"][s]["blocks"]
    }
    for entry, score in source.saved(nl, phase9b.PRIVATE, phase9b_test.SCORES):
        points = source.water_points(entry, score, land, projected)
        peaks = [p for xy, p in margin.ranked_peaks(score["ranking"]) if xy in points]
        key = entry["stratum"], entry["block"]
        if len(peaks) != score["counts"]["priority"]["water"] or key in windows:
            raise ValueError("Changed water count or repeated block")
        windows[key] = study.Window(areas.pop(key), len(peaks), peaks)
    if areas:
        raise ValueError("Missing NL pass")
    water = {s: [windows[k] for k in sorted(windows) if k[0] == s] for s in STRATA}
    for rule, row in zip(margin.GRID, previous["grid"], strict=True):
        hits = {
            b: sum(c.match.size == b and c.match.hit(rule) for c in cases)
            for b in SIZE_BINS
        }
        counts = {
            s: sum(rule.keep(p) for w in water[s] for p in w.peaks) for s in STRATA
        }
        if hits != row["hits"] or counts != row["water"]:
            raise ValueError("Margin comparison drift")
    return cases, water


def replay(previous: Row) -> Row:
    cases, water = load(previous)
    return dict(binding=binding(), **study.analyse(cases, water, previous["grid"]))


def _close(a: Any, b: Any) -> bool:
    """Compare nested results, allowing platform rounding in floats."""
    if isinstance(a, dict) and isinstance(b, dict):
        return a.keys() == b.keys() and all(_close(a[k], b[k]) for k in a)
    if isinstance(a, list) and isinstance(b, list):
        return len(a) == len(b) and all(map(_close, a, b))
    if type(a) is float and type(b) is float:
        return math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-12)
    return type(a) is type(b) and bool(a == b)


def validate(report: Row, previous: Row, nl: Row) -> None:
    """Reconcile the aggregates with earlier public evidence."""
    if digest(previous) != PREVIOUS or report["binding"] != binding():
        raise ValueError("Changed study scope")
    grid = previous["grid"]
    for name, key in (("under25", "under25"), ("all", "overall")):
        for i in study.ROWS:
            r = report["retention"][name][str(i)]
            if (
                r["hits"] != grid[i][key]
                or r["denominator"]
                != sum(
                    n
                    for b, n in previous["priority"].items()
                    if name == "all" or b in prior.SMALL
                )
                or r["pooled"] != r["hits"] / r["denominator"]
                or any(
                    r[k] != r["largest"][k] + r["others"][k]
                    for k in ("hits", "denominator", "passes")
                )
                or not 0 <= r["common_rate_p"] <= 1
            ):
                raise ValueError("Retention by pass differs")
    for family, i in study.PATHS.items():
        p = report["paths"][family]
        if (
            p["gains"]["forecasts"] != grid[i]["under25"] - grid[0]["under25"]
            or p["verdict"] != study.verdict(p["gains"], p["any_single_band"])
            or any(
                not a[k] >= b[k] >= c[k]
                for a, b, c in [(p["any_single_band"], p["support_row_85"], p["gains"])]
                for k in ("forecasts", "passes", "largest")
            )
        ):
            raise ValueError("Path gains or verdict differ")
    folds, passes = previous["pass_reselection"], study.CONTRIBUTING
    small = report["retention"]["under25"]["0"]["denominator"]
    for count in range(1, passes):
        r = report["stability"][str(count)]
        splits = math.comb(passes, count)
        if (
            r["splits"] != splits
            or sum(r["choices"].values()) != splits
            or r["denominator"] != small * math.comb(passes - 1, count)
            or any(
                k != grid[int(i)]["under25"] * math.comb(passes - 1, count)
                for i, k in r["fixed_hits"].items()
            )
        ):
            raise ValueError("Incomplete pass subsets")
    last = report["stability"][str(passes - 1)]
    if last["hits"] != folds["hits"] or last["choices"] != folds["choices"]:
        raise ValueError("Leave-one-pass-out selection differs")
    for s in STRATA:
        public = nl["strata"][s]
        for i in study.ROWS:
            r = report["workload"][s][str(i)]
            area = public["evaluated_water_km2"]
            if r["count"] != grid[i]["water"][s] or not _close(
                r["limit_per_km2"], limit(r["count"], area)
            ):
                raise ValueError("Workload differs")
        base = report["workload"][s]["0"]
        if not _close(
            [base["deletion_density"], base["bootstrap"]],
            [public["leave_one_block_out_range"], public["bootstrap"]["interval"]],
        ):
            raise ValueError("Row 0 does not reproduce Phase 9B")
    expected = {
        s: study.density_design(
            grid[20]["water"][s],
            nl["strata"][s]["processed_blocks"],
            nl["strata"][s]["evaluated_water_km2"],
        )
        for s in STRATA
        if grid[20]["water"][s]
    }
    design = report["design"]
    results = [
        *(r for group in design["retention"]["model"].values() for r in group.values()),
        *design["retention"]["observed_passes"].values(),
    ]
    if (
        not _close(design["density"], expected)
        or any(study.settled(study.PASSES, r["power"]) != r["passes"] for r in results)
        or not _close(
            report["decision"],
            study.decide(report["paths"], report["workload"], design["retention"]),
        )
    ):
        raise ValueError("Design or decision differs")


def verify(*, local: bool = False) -> Row:
    previous = margin_run.verify()
    data = phase9d._load(PUBLIC)
    report: Row = data["report"]
    if digest(report) != data["report_sha256"]:
        raise ValueError("Changed pass consistency evidence")
    validate(report, previous, source.sources_checked()[0])
    if local and not _close(replay(previous), report):
        raise ValueError("Private pass consistency replay differs")
    return report


def show(report: Row) -> None:
    print("Phase 7.5 reference. Development only.")
    for name, group in report["retention"].items():
        for i, r in group.items():
            rest = r["others"]
            print(
                f"{name} row {i}: {r['hits']}/{r['denominator']}",
                f"outside largest pass {rest['hits']}/{rest['denominator']}",
                f"mean of passes {r['mean_of_passes']:.3f}",
                f"common rate p {r['common_rate_p']:.3f}",
            )
    for k, p in report["paths"].items():
        print(k, p["verdict"], {a: b for a, b in p.items() if a != "verdict"})
    for k, r in report["stability"].items():
        print(f"train {k}: held out {r['hits'] / r['denominator']:.3f}", r["choices"])
    for s in STRATA:
        r = report["workload"][s]["20"]
        spread = report["workload"][s]["priority"]["dispersion"]
        print(
            f"{s}: count {r['count']}",
            f"on {r['passes_with_candidates']} of {r['passes']} passes,",
            f"limits above target {r['limits_above_target']},",
            f"consistent {r['consistent']}, priority dispersion {spread:.1f}",
        )
    print("Decision", report["decision"])
    print("Report SHA-256", digest(report))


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
        previous = margin_run.verify()
        report = replay(previous)
        validate(report, previous, source.sources_checked()[0])
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    show(report)


if __name__ == "__main__":
    main()
