"""Grouped evidence for the fixed Phase 9D.1 winter diagnostic."""

from __future__ import annotations

import argparse
import math
from collections import Counter
from pathlib import Path
from statistics import correlation, median
from typing import Any

import numpy as np

from agents import phase9b, phase9d
from agents import phase9d1_rule50 as rule
from agents import phase9d1_winter as winter
from agents.artifacts import digest
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
Rows = list[Row]


def active(w: Row) -> Rows:
    return [p for p in w["peaks"] if p["baseline"]]


def others(w: Row) -> Rows:
    return [p for p in w["peaks"] if not p["baseline"] and not p["added"]]


def total(rows: Rows) -> Row:
    area = math.fsum(w["area"] for w in rows)
    count = sum(len(active(w)) for w in rows)
    return dict(windows=len(rows), water_km2=area, existing=count, rate=count / area)


def share(rows: Rows) -> Row:
    """No cross-window pairs can lie within 60 pixels on the same pass."""
    paired = 0
    for w in rows:
        xy = [p["xy"] for p in active(w)]
        if len({tuple(pt) for pt in xy}) != len(xy):
            raise ValueError("Duplicate peak")
        paired += sum(any(q != p and math.dist(p, q) <= 60 for q in xy) for p in xy)
    return dict(with_neighbour=paired, **total(rows))


def groups(rows: Rows) -> dict[int, Rows]:
    by_pass: dict[int, Rows] = {}
    for w in rows:
        by_pass.setdefault(w["block"], []).append(w)
    return by_pass


def workload(rows: Rows) -> Row:
    by_pass = groups(rows)
    counts = [len(active(w)) for w in rows]
    peaks = [p for w in rows for p in active(w)]
    ordered = sorted(rows, key=lambda w: -len(active(w)))
    busiest = max(by_pass, key=lambda i: total(by_pass[i])["existing"])
    rest = [w for w in rows if w["block"] != busiest]
    rates = [total([w for w in rows if w["block"] != i])["rate"] for i in by_pass]
    return dict(
        **share(rows),
        passes=len(by_pass),
        with_peaks=sum(bool(n) for n in counts),
        passes_with_peaks=sum(
            any(active(w) for w in part) for part in by_pass.values()
        ),
        priority=sum(len(w["peaks"]) for w in rows),
        other_priority=sum(len(others(w)) for w in rows),
        added=sum(p["added"] for w in rows for p in w["peaks"]),
        by_reason=dict(Counter(p["reason"] for p in peaks)),
        near=sum(p["near"] for p in peaks),
        smooth=sum(rule.smooth(p["fine_hh"]) for p in peaks),
        largest=max(counts),
        leading_three=total(ordered[:3]),
        remaining_windows=total(ordered[3:]),
        busiest_pass=share(by_pass[busiest]),
        other_passes=share(rest),
        leave_one_rate=[min(rates), max(rates)],
        by_zone={
            z: total([w for w in rows if w["zone"] == z])
            for z in ("coastal", "offshore")
        },
        grid_points=sum(w["grid"]["points"] for w in rows),
        smooth_points=sum(w["grid"]["smooth"] for w in rows),
    )


def quartiles(values: list[float]) -> list[float]:
    return [float(v) for v in np.quantile(values, [0.25, 0.5, 0.75])]


def density_context(rows: Rows, key: str) -> Row:
    def rho(sample: Rows) -> float | None:
        values = [w["grid"]["median"][key] for w in sample]
        rates = [len(active(w)) / w["area"] for w in sample]
        if len(set(values)) < 2 or len(set(rates)) < 2:
            return None
        return correlation(values, rates, method="ranked")

    deleted = [rho([w for w in rows if w["block"] != b]) for b in groups(rows)]
    valid = [x for x in deleted if x is not None]
    return dict(
        occupied=median(w["grid"]["median"][key] for w in rows if active(w)),
        empty=median(w["grid"]["median"][key] for w in rows if not active(w)),
        rho=rho(rows),
        omissions=len(valid),
        rho_range=[min(valid), max(valid)] if valid else None,
    )


def contrasts(rows: Rows, grid: bool) -> Row:
    """Each difference uses only comparator observations in the same window."""
    keys = winter.CONTEXT if grid else (*winter.CONTEXT, *winter.CORE)
    pairs = []
    by_pass = groups(rows)
    busiest = max(by_pass, key=lambda i: total(by_pass[i])["existing"])
    for w in rows:
        if grid:
            reference = w["grid"]["median"]
        else:
            other = others(w)
            if not other:
                continue
            reference = {k: median(p[k] for p in other) for k in keys}
        for p in active(w):
            pairs.append(
                dict(
                    block=w["block"],
                    near=p["near"],
                    delta={k: p[k] - reference[k] for k in keys},
                )
            )

    def summary(sample: Rows) -> Row:
        return dict(
            peaks=len(sample),
            medians=(
                {k: median(p["delta"][k] for p in sample) for k in keys}
                if sample
                else {}
            ),
        )

    represented = groups(pairs)
    return dict(
        **summary(pairs),
        missing=total(rows)["existing"] - len(pairs),
        passes=len(represented),
        equal_pass=(
            {
                k: median(
                    median(p["delta"][k] for p in part) for part in represented.values()
                )
                for k in keys
            }
            if pairs
            else {}
        ),
        far=summary([p for p in pairs if not p["near"]]),
        without_busiest=summary([p for p in pairs if p["block"] != busiest]),
    )


def identity() -> Row:
    return dict(**winter.binding(), summary_sha256_lf=phase9b._hash(Path(__file__)))


def validate(report: Row) -> None:
    info = report["workload"]
    if (
        report["binding"] != identity()
        or (
            info["windows"],
            info["passes"],
            info["priority"],
            info["existing"],
            info["added"],
            info["other_priority"],
            info["smooth"],
            info["near"],
        )
        != (26, 7, 2056, 115, 1, 1940, 0, 5)
        or sum(info["by_reason"].values()) != 115
        or not math.isclose(info["water_km2"], 529.3853171790457, abs_tol=1e-9)
        or info["busiest_pass"]["existing"] + info["other_passes"]["existing"] != 115
        or not 0 <= info["with_neighbour"] <= 115
    ):
        raise ValueError("Different winter workload")
    for key in ("vs_grid", "vs_priority"):
        c = report[key]
        if (
            c["peaks"] + c["missing"] != 115
            or (key == "vs_grid" and (c["peaks"] != 115 or c["far"]["peaks"] != 110))
            or c["without_busiest"]["peaks"] > info["other_passes"]["existing"]
        ):
            raise ValueError("Incorrect paired counts")


def summarize(data: Row) -> Row:
    if data["binding"] != winter.binding():
        raise ValueError("Different winter protocol")
    rows = data["windows"]
    peaks = [p for w in rows for p in active(w)]
    if any(p["added"] for p in peaks):
        raise ValueError("Addition mixed with existing list")
    report = dict(
        binding=identity(),
        measurements_sha256=digest(data),
        workload=workload(rows),
        peak_quartiles={
            k: quartiles([p[k] for p in peaks]) for k in (*winter.CONTEXT, *winter.CORE)
        },
        density={k: density_context(rows, k) for k in winter.CONTEXT},
        vs_grid=contrasts(rows, True),
        vs_priority=contrasts(rows, False),
        prominence=dict(
            hh_above=sum(p["prominence_hh"] > 0 for p in peaks),
            hv_above=sum(p["prominence_hv"] > 0 for p in peaks),
            both_above=sum(
                min(p["prominence_hh"], p["prominence_hv"]) > 0 for p in peaks
            ),
        ),
    )
    validate(report)
    return report


def verify(*, local: bool = False) -> Row:
    saved = phase9d._load(winter.PUBLIC)
    report: Row = saved["report"]
    if digest(report) != saved["report_sha256"]:
        raise ValueError("Winter report changed")
    validate(report)
    if local:
        data = winter.measure()
        if digest(phase9d._load(winter.PRIVATE)) != digest(data) or digest(
            summarize(data)
        ) != digest(report):
            raise ValueError("Winter replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--record", metavar="MEASUREMENTS_SHA256")
    modes.add_argument("--local", action="store_true")
    modes.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    if args.record is not None:
        data = phase9d._load(winter.PRIVATE)
        if args.record != digest(data):
            raise ValueError("Different winter measurements")
        report = summarize(data)
        publish_once(
            winter.PUBLIC, _json(dict(report=report, report_sha256=digest(report)))
        )
    else:
        report = verify(local=args.local)
    print("Winter evidence SHA-256", digest(report))
    info = report["workload"]
    print(
        info["existing"],
        "existing peaks in",
        info["with_peaks"],
        "windows on",
        info["passes_with_peaks"],
        "passes",
    )
    print(info["by_reason"])
    print(
        "Top three windows",
        info["leading_three"]["existing"],
        "Largest pass",
        info["busiest_pass"]["existing"],
    )
    print("Within 60 pixels of another existing peak", info["with_neighbour"])
    print(
        "Comparisons with water grid and other priority peaks",
        report["vs_grid"]["peaks"],
        report["vs_priority"]["peaks"],
    )


if __name__ == "__main__":
    main()
