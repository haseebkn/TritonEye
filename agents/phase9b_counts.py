"""Registered ratios of sums, conditional limit and block diagnostics for 9B."""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from scipy.stats import chi2

from agents.baseline_statistics import block_interval

Row = dict[str, Any]
LISTS = ("raw", "priority", "strict")
TARGET = 0.1
ALPHA = 0.05 / 3


def limit(k: int, area: float) -> float:
    if k < 0 or not 0 < area < math.inf:
        raise ValueError("Invalid exposure or count")
    return float(chi2.ppf(1 - ALPHA, 2 * (k + 1))) / (2 * area)


def _totals(rows: list[Row]) -> Row:
    return {
        name: {
            surface: sum(r["counts"][name][surface] for r in rows)
            for surface in ("water", "land", "water_within_500m")
        }
        for name in LISTS
    }


def breakdown(rows: list[Row]) -> Row:
    ok = [r for r in rows if r["failure"] is None]
    planned = math.fsum(r["core_m2"] for r in rows)
    full = math.fsum(r["full_m2"] for r in rows)
    evaluated = math.fsum(r["core_m2"] for r in ok)
    counts = _totals(ok) if ok else None
    return dict(
        planned_visits=len(rows),
        processed_visits=len(ok),
        planned_blocks=len({r["block"] for r in rows}),
        processed_blocks=len({r["block"] for r in ok}),
        failures=dict(Counter(r["failure"] for r in rows if r["failure"])),
        full_water_km2=full / 1e6,
        planned_core_km2=planned / 1e6,
        core_fraction_of_full=planned / full,
        evaluated_water_km2=evaluated / 1e6,
        processing_coverage=evaluated / planned,
        counts=counts,
        per_water_km2={
            name: counts[name]["water"] / (evaluated / 1e6) if counts else None
            for name in LISTS
        },
    )


def summarize(rows: list[Row]) -> Row:
    """Block membership stays fixed, including when some visits fail."""
    for row in rows:
        if not 0 < row["core_m2"] <= row["full_m2"] < math.inf or (
            row["failure"] is None
        ) != (row["counts"] is not None):
            raise ValueError("Inconsistent paired coverage")
    total = breakdown(rows)
    blocks = []
    pairs = []
    for block in sorted({r["block"] for r in rows}):
        item = breakdown([r for r in rows if r["block"] == block])
        blocks.append(dict(block=block, **item))
        if item["processed_visits"]:
            pairs.append(
                dict(
                    acquisition_group=block,
                    geographic_group=block,
                    k=item["counts"]["strict"]["water"],
                    area=item["evaluated_water_km2"],
                )
            )
    area = total["evaluated_water_km2"]
    observed = total["per_water_km2"]["strict"]
    upper = None
    outcome = "insufficient_coverage"
    if len(pairs) >= 5 and area > 0 and total["processing_coverage"] >= 0.90:
        upper = limit(total["counts"]["strict"]["water"], area)
        if upper <= TARGET:
            outcome = "conditional_screen_met"
        elif observed <= TARGET:
            outcome = "observed_ceiling_only"
        else:
            outcome = "unresolved_without_labels"
    rates = []
    if len(pairs) >= 2:
        for i in range(len(pairs)):
            keep = pairs[:i] + pairs[i + 1 :]
            rates.append(sum(p["k"] for p in keep) / math.fsum(p["area"] for p in keep))
    bootstrap = block_interval(
        pairs, "k", "area", seed=20261230, resamples=10000, alpha=2 * ALPHA
    )
    diagnostics = rates.copy()
    if bootstrap["interval"] is not None:
        diagnostics.append(bootstrap["interval"][1])
    return dict(
        **total,
        blocks=blocks,
        strict_observed_ceiling=observed,
        strict_poisson_upper=upper,
        outcome=outcome,
        leave_one_block_out_range=[min(rates), max(rates)] if rates else None,
        bootstrap=bootstrap,
        sensitivity_flag=max(diagnostics) > TARGET if diagnostics else None,
    )
