"""Development-only single-band additions to the Phase 9A companion list."""

from __future__ import annotations

import math
from dataclasses import dataclass
from itertools import product
from typing import Any

from agents import phase9a
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.phase9d_counts import metric

Row = dict[str, Any]
Cut = tuple[int, int]
SMALL = SIZE_BINS[:2]
HV = ("strong_hv", "supported_hv")


@dataclass(frozen=True)
class Rule:
    hh_only: Cut | None = None
    hv_only: Cut | None = None

    def keep(self, peak: Row, ref: Row) -> bool:
        """Only radar features enter the rule. Both minima are inclusive."""
        reason = peak["reason"]
        if reason == "dual":
            return bool(peak["strict"])
        if reason == "defer":
            return False
        if reason not in ("hh_only", *HV):
            raise ValueError("Unknown trigger")
        cut = self.hh_only if reason == "hh_only" else self.hv_only
        return (
            cut is not None
            and peak["hh_contrast_3_db"] >= cut[0]
            and ref["contrast_3_db"] >= cut[1]
        )


GRID = [
    Rule(hh, hv)
    for hh in (None, *product((6, 8, 10), (0, 2, 4)))
    for hv in (None, *product((0, 3, 6), (3, 5, 7)))
]
CONTROLS = {"all_hh": ("hh_only",), "all_hv": HV, "both": ("hh_only", *HV)}


def priority(ranked: Row) -> list[tuple[Row, Row]]:
    rows = ranked["rows"]
    pairs = list(zip(rows, ranked["reference"]["rows"], strict=True))
    if (
        ranked["rule"] != phase9a.RULE
        or ranked["hh_cutoff_db"] != phase9a.HH_CUTOFF_DB
        or len({tuple(p["xy"]) for p in rows}) != len(rows)
        or ranked["strict_xy"] != [p["xy"] for p in rows if p["strict"]]
        or ranked["priority_xy"] != [p["xy"] for p in rows if p["reason"] != "defer"]
    ):
        raise ValueError("Changed reference lists")
    for p, ref in pairs:
        hh = p["hh_contrast_3_db"]
        if (
            p["xy"] != ref["xy"]
            or p["reason"] != ref["reason"]
            or not math.isfinite(hh)
            or not math.isfinite(ref["contrast_3_db"])
            or p["strict"] is not (p["reason"] == "dual" and hh > phase9a.HH_CUTOFF_DB)
        ):
            raise ValueError("Changed peak or strict decision")
    return [(p, ref) for p, ref in pairs if p["reason"] != "defer"]


def select(ranked: Row, rule: Rule) -> list[list[int]]:
    """Ordered companion list for an already ranked window."""
    return [p["xy"] for p, ref in priority(ranked) if rule.keep(p, ref)]


def choices(p: Row, ref: Row) -> set[int]:
    """Indices of grid rows and unfiltered controls retaining a priority peak."""
    selected = {i for i, rule in enumerate(GRID) if rule.keep(p, ref)}
    for i, reasons in enumerate(CONTROLS.values(), len(GRID)):
        if p["strict"] or p["reason"] in reasons:
            selected.add(i)
    return selected


@dataclass(frozen=True)
class Match:
    orbit: str
    size: str
    retained: set[int]


def match(entry: Row, ranked: Row) -> Match | None:
    """Union across in-gate peaks. No priority hit means no denominator."""
    x, y = entry["forecast"]["target"]
    left, top = entry["window"][:2]
    target = (x - left, y - top)
    near = [
        choices(p, ref)
        for p, ref in priority(ranked)
        if math.dist(p["xy"], target) <= 10
    ]
    if not near:
        return None
    return Match(entry["orbit"], entry["size_bin"], set.union(*near))


def choose(rows: list[Row], hits: list[int]) -> int:
    """Choose on the supplied training passes only. Controls never compete."""

    def key(i: int) -> tuple[int, int, int, int]:
        rule = GRID[i]
        return (
            -hits[i],
            sum(rows[i]["water"].values()),
            int(rule.hh_only is not None) + int(rule.hv_only is not None),
            i,
        )

    eligible = [i for i in range(len(GRID)) if rows[i]["within_limits"]]
    if not eligible:
        raise ValueError("No eligible development row")
    return min(eligible, key=key)


def next_step(retention: Row, held_hits: int) -> str:
    lower = retention["bootstrap_lower_95"]
    leave = retention["leave_one_pass_out"]
    ready = (
        min(retention["hits"], held_hits) / retention["denominator"] >= 0.85
        and lower is not None
        and lower >= 0.75
        and leave is not None
        and leave[0] >= 0.75
    )
    return "independent_protocol" if ready else "continue_development"


def compare(
    matches: list[Match], water: list[dict[str, int]], area: dict[str, float]
) -> Row:
    small = [m for m in matches if m.size in SMALL]
    passes = {m.orbit for m in small}
    if len(passes) < 2 or len(water) != len(GRID) + len(CONTROLS):
        raise ValueError("Incomplete comparison")
    rows: list[Row] = []
    for i, counts in enumerate(water):
        upper = {s: limit(counts[s], area[s]) for s in STRATA}
        rows.append(
            dict(
                water=counts,
                upper_per_km2=upper,
                within_limits=max(upper.values()) <= TARGET,
                hits={
                    b: sum(m.size == b and i in m.retained for m in matches)
                    for b in SIZE_BINS
                },
                under25=sum(i in m.retained for m in small),
                overall=sum(i in m.retained for m in matches),
            )
        )
    winner = choose(rows, [r["under25"] for r in rows])
    held_hits = 0
    selections: dict[str, int] = {}
    for orbit in sorted(passes):
        training = [m for m in small if m.orbit != orbit]
        fold = choose(
            rows, [sum(i in m.retained for m in training) for i in range(len(GRID))]
        )
        selections[str(fold)] = selections.get(str(fold), 0) + 1
        held_hits += sum(fold in m.retained for m in small if m.orbit == orbit)
    trials = [
        dict(
            orbit=m.orbit,
            result={
                "priority": {"100": 1},
                "strict": {"100": int(winner in m.retained)},
            },
        )
        for m in small
    ]
    retention = metric(trials, "retention")
    return dict(
        grid=rows[: len(GRID)],
        controls=dict(zip(CONTROLS, rows[len(GRID) :], strict=True)),
        priority={b: sum(m.size == b for m in matches) for b in SIZE_BINS},
        water_km2=area,
        chosen_index=winner,
        under25_retention=retention,
        pass_reselection=dict(
            hits=held_hits, denominator=len(small), choices=selections
        ),
        next_step=next_step(retention, held_hits),
    )
