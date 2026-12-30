"""Aggregate the preregistered Phase 9D comparisons by whole satellite pass."""

from __future__ import annotations

from collections import Counter
from fractions import Fraction
from typing import Any

import numpy as np

from agents import baseline_statistics as stats
from agents import phase8f_score as score
from agents.phase9d_ais import SIZE_BINS

Row = dict[str, Any]
MODES = ("raw", "priority", "strict")
SEED = 20261230
DRAWS = 10000
RADII = ("50", "100", "150", "250")
GROUPS = {
    "transceiver": ("A", "B"),
    "season": ("apr_sep", "oct_mar"),
    "permit_corroborated": ("corroborated", "uncorroborated"),
    "subregion": ("gulf_of_maine", "south_of_new_england", "other_in_box"),
}


def _trials(rows: list[Row], mode: str) -> list[Row]:
    # A pass with no denominator for this metric cannot contribute to it.
    trials = []
    for row in rows:
        result = row["result"]
        if mode == "retention" and not result["priority"]["100"]:
            continue
        key = "strict" if mode == "retention" else mode
        trials.append(
            dict(
                acquisition_group=row["orbit"],
                geographic_group=row["orbit"],
                hit=int(result[key]["100"] > 0),
                total=1,
            )
        )
    return trials


def metric(rows: list[Row], mode: str) -> Row:
    trials = _trials(rows, mode)
    n = len(trials)
    k = sum(t["hit"] for t in trials)
    counts = Counter(t["acquisition_group"] for t in trials)
    hits = Counter(t["acquisition_group"] for t in trials if t["hit"])
    leave = [(k - hits[g]) / (n - counts[g]) for g in counts if n > counts[g]]
    interval = stats.block_interval(trials, "hit", "total", seed=SEED, resamples=DRAWS)
    # The lower endpoint of a central 90% interval is the 5th percentile.
    central = stats.block_interval(
        trials, "hit", "total", seed=SEED, resamples=DRAWS, alpha=0.1
    )
    iid = stats.binomial_interval(k, n, alpha=0.1)
    return dict(
        hits=k,
        denominator=n,
        rate=k / n if n else None,
        passes=len(counts),
        bootstrap_95=interval["interval"],
        bootstrap_lower_95=central["interval"][0] if central["interval"] else None,
        unavailable_reason=interval["reason"],
        leave_one_pass_out=[min(leave), max(leave)] if leave else None,
        naive_independent_lower_95=iid[0] if iid else None,
    )


def _chance(rows: list[Row], mode: str, k: int) -> Row:
    shares = [Fraction(*r["result"]["chance"][mode]) for r in rows]
    return dict(
        expected_hits=float(sum(shares)),
        zero_coverage=sum(p == 0 for p in shares),
        independent_tail=float(score.chance_tail(shares, k)) if shares else None,
    )


def _contrast(rows: list[Row], kept: bool) -> Row:
    points = [
        r["result"]["contrast"]
        for r in rows
        if r["result"]["contrast"] is not None
        and bool(r["result"]["strict"]["100"]) == kept
    ]
    quantiles = {
        k: (
            np.quantile([p[k] for p in points], [0, 0.25, 0.5, 0.75, 1]).tolist()
            if points
            else None
        )
        for k in ("hh_3_db", "hv_peak_db")
    }
    return dict(matches=len(points), **quantiles)


def _counts(rows: list[Row], radius: str) -> Row:
    hits = {}
    ambiguous = {}
    for mode in MODES:
        counts = [r["result"][mode][radius] for r in rows]
        hits[mode] = sum(c > 0 for c in counts)
        ambiguous[mode] = sum(c > 1 for c in counts)
    return dict(
        hits=hits,
        misses={k: len(rows) - v for k, v in hits.items()},
        ambiguous=ambiguous,
        rates={k: v / len(rows) if rows else None for k, v in hits.items()},
        retention=hits["strict"] / hits["priority"] if hits["priority"] else None,
    )


def describe(cases: list[Row]) -> Row:
    rows = [r for r in cases if r["failure"] is None]
    loss = Counter(r["result"]["loss"] for r in rows if r["result"]["loss"])
    reasons = Counter(
        "+".join(r["result"]["trigger_types"])
        for r in rows
        if r["result"]["loss"] == "dual_trigger"
    )
    primary = _counts(rows, "100")
    hits = primary["hits"]
    if (
        sum(loss.values()) != hits["priority"] - hits["strict"]
        or set(loss) - {"dual_trigger", "contrast"}
        or "" in reasons
    ):
        raise ValueError("Unaccounted priority loss")
    return dict(
        planned=len(cases),
        scored=len(rows),
        failures=dict(Counter(r["failure"] for r in cases if r["failure"] is not None)),
        planned_orbits=len({r["orbit"] for r in cases}),
        distinct_orbits=len({r["orbit"] for r in rows}),
        distinct_transmitters=len({r["ship"] for r in rows}),
        primary=primary,
        losses=dict(dual_trigger=loss["dual_trigger"], contrast=loss["contrast"]),
        trigger_combinations=dict(reasons),
    )


def decision(retention: Row, tail: float | None) -> str:
    if retention["denominator"] < 20 or retention["passes"] < 5:
        return "underpowered"
    lower = retention["bootstrap_lower_95"]
    leave = retention["leave_one_pass_out"]
    if (
        retention["rate"] < 0.85
        or (lower is not None and lower < 0.75)
        or (leave is not None and leave[0] < 0.75)
    ):
        return "material_loss"
    if lower is not None and leave is not None and tail is not None and tail <= 0.05:
        return "high_retention"
    return "inconclusive"


def group(cases: list[Row]) -> Row:
    rows = [r for r in cases if r["failure"] is None]
    out = describe(cases)
    metrics = {mode: metric(rows, mode) for mode in (*MODES, "retention")}
    chance = {mode: _chance(rows, mode, metrics[mode]["hits"]) for mode in MODES}
    result = decision(metrics["retention"], chance["strict"]["independent_tail"])
    out.update(
        by_radius_m={r: _counts(rows, r) for r in RADII},
        metrics=metrics,
        chance=chance,
        contrasts=dict(retained=_contrast(rows, True), dropped=_contrast(rows, False)),
        adequacy="underpowered" if result == "underpowered" else "adequately_powered",
        decision=result,
    )
    return out


def aggregate(cases: list[Row]) -> Row:
    if len({r["ship"] for r in cases}) != len(cases):
        raise ValueError("Repeated transmitter")
    for case in cases:
        if case["size_bin"] not in SIZE_BINS:
            raise ValueError("Unknown length band")
        if case["failure"] is not None:
            if case["result"] is not None:
                raise ValueError("Scored failed window")
            continue
        result = case["result"]
        for radius in RADII:
            if (
                not result["raw"][radius]
                >= result["priority"][radius]
                >= result["strict"][radius]
                >= 0
            ):
                raise ValueError("Non-nested counts")
    bins = {k: group([r for r in cases if r["size_bin"] == k]) for k in SIZE_BINS}
    bins["under25"] = group([r for r in cases if r["size_bin"] in ("5to14", "15to24")])
    bins["all"] = group(cases)
    diagnostics = {}
    for key, values in GROUPS.items():
        parts = {v: describe([r for r in cases if r[key] == v]) for v in values}
        if sum(p["planned"] for p in parts.values()) != len(cases):
            raise ValueError("Missing diagnostic group")
        diagnostics[key] = parts
    return dict(
        bins=bins,
        diagnostics=diagnostics,
        bootstrap=dict(unit="orbit", seed=SEED, resamples=DRAWS),
        quantiles=["min", "p25", "median", "p75", "max"],
    )
