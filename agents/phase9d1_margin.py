"""HV signal relative to the frozen Phase 7.5 threshold, for development only."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import product
from statistics import median
from typing import Any, Literal

from agents import phase9d1 as prior
from agents import phase9d1_support as spatial
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.phase9d_counts import metric

Row = dict[str, Any]
Cut = Literal["off", "any"] | float
STARTS = ("85", "67", "71", "65", "single")
CUTS: dict[str, tuple[Cut, ...]] = {
    "hh": ("off", "any", -6, -3, 0),
    "hv": ("off", "any", 2, 4, 6, 8),
}
GROUPS = ("unrestricted", "hh", "hv", "all")


@dataclass(frozen=True)
class Peak:
    base: bool
    starts: frozenset[str]
    family: str
    margin: float


def ranked_peaks(ranking: Row) -> list[tuple[tuple[int, int], Peak]]:
    """Retain the validated priority order and discard coordinates before filtering."""
    result = []
    for p, ref in prior.priority(ranking):
        structure = spatial.Peak.from_pair(p, ref)
        margin = ref["hv_margin_db"]
        if (
            not math.isfinite(margin)
            or (p["reason"] == "strong_hv" and margin < 4)
            or (p["reason"] == "supported_hv" and not 0 <= margin < 4)
        ):
            raise ValueError("Inconsistent HV margin")
        starts = {a for a in STARTS[:-1] if spatial.GRID[int(a)].keep(structure)}
        if p["strict"] or p["reason"] != "dual":
            starts.add("single")
        family = "hh" if p["reason"] == "hh_only" else structure.family
        peak = Peak(spatial.GRID[35].keep(structure), frozenset(starts), family, margin)
        result.append(((p["xy"][0], p["xy"][1]), peak))
    return result


def passes(value: float, cut: Cut) -> bool:
    return cut == "any" or (cut != "off" and value >= cut)


@dataclass(frozen=True)
class Rule:
    start: str
    hh: Cut
    hv: Cut

    def keep(self, peak: Peak) -> bool:
        if peak.base:
            return True
        if self.start not in peak.starts or peak.family not in CUTS:
            return False
        return passes(peak.margin, self.hh if peak.family == "hh" else self.hv)

    def eligible(self, group: str) -> bool:
        if group == "unrestricted":
            return self.hh in ("off", "any") and self.hv in ("off", "any")
        if group == "hh":
            return self.hv == "off"
        if group == "hv":
            return self.hh == "off"
        return group == "all"


GRID = [Rule("base", "off", "off")] + [
    Rule(a, hh, hv)
    for a, hh, hv in product(STARTS, CUTS["hh"], CUTS["hv"])
    if (hh, hv) != ("off", "off")
]


def select(ranking: Row, rule: Rule) -> list[list[int]]:
    return [list(xy) for xy, peak in ranked_peaks(ranking) if rule.keep(peak)]


@dataclass
class Match:
    orbit: str
    size: str
    peaks: list[Peak]

    def hit(self, rule: Rule) -> bool:
        return any(rule.keep(p) for p in self.peaks)


Water = dict[str, list[list[Peak]]]


def _margins(peaks: list[Peak], start: str, family: str) -> list[float]:
    return [
        p.margin
        for p in peaks
        if not p.base and p.family == family and start in p.starts
    ]


def _profile(values: list[float], family: str) -> Row:
    return dict(
        count=len(values),
        median_db=median(values) if len(values) >= 3 else None,
        survivors={str(c): sum(passes(v, c) for v in values) for c in CUTS[family][1:]},
    )


def diagnostics(
    start: str, missed: list[Match], water: Water, budget: dict[str, int]
) -> Row:
    """Count unions at all attainable forecast breakpoints, outside selection."""
    profiles = {}
    options: dict[str, list[tuple[set[int], dict[str, int]]]] = {}
    for family in CUTS:
        maxima = {
            i: max(values)
            for i, m in enumerate(missed)
            if (values := _margins(m.peaks, start, family))
        }
        groups = {
            s: [_margins(window, start, family) for window in water[s]] for s in STRATA
        }
        values_by_sea = {s: [v for group in groups[s] for v in group] for s in STRATA}
        profiles[family] = dict(
            missed=_profile(list(maxima.values()), family),
            water={s: _profile(values_by_sea[s], family) for s in STRATA},
            winter_passes={
                str(c): sum(
                    any(passes(v, c) for v in group) for group in groups["ice_context"]
                )
                for c in CUTS[family][1:]
            },
        )
        # Tightening to the lowest accepted forecast maximum preserves its
        # matches and cannot add water peaks. Infinity disables this family.
        options[family] = [
            (
                {i for i, v in maxima.items() if v >= t},
                {s: sum(v >= t for v in values_by_sea[s]) for s in STRATA},
            )
            for t in set(maxima.values()) | {math.inf}
        ]
    ceiling = max(
        len(a | b)
        for (a, left), (b, right) in product(options["hh"], options["hv"])
        if all(left[s] + right[s] <= budget[s] for s in STRATA)
    )
    return dict(profiles=profiles, maximum_additional_matches=ceiling)


def headroom(counts: dict[str, int], area: dict[str, float]) -> dict[str, int]:
    room = {}
    for s in STRATA:
        k = counts[s]
        if limit(k, area[s]) > TARGET:
            raise ValueError("Prior companion exceeds budget")
        while limit(k + 1, area[s]) <= TARGET:
            k += 1
        room[s] = k - counts[s]
    return room


def row(
    i: int, hits: dict[str, int], counts: dict[str, int], area: dict[str, float]
) -> Row:
    upper = {s: limit(counts[s], area[s]) for s in STRATA}
    return dict(
        rule=asdict(GRID[i]),
        hits=hits,
        under25=sum(hits[b] for b in prior.SMALL),
        overall=sum(hits.values()),
        water=counts,
        upper_per_km2=upper,
        within_limits=max(upper.values()) <= TARGET,
    )


def choose(rows: list[Row], hits: list[int], group: str = "all") -> int:
    eligible = (
        i for i, r in enumerate(rows) if r["within_limits"] and GRID[i].eligible(group)
    )
    return min(
        eligible,
        key=lambda i: (
            -hits[i],
            sum(rows[i]["water"].values()),
            int(GRID[i].hh != "off") + int(GRID[i].hv != "off"),
            i,
        ),
    )


def compare(matches: list[Match], water: Water, area: dict[str, float]) -> Row:
    small = [m for m in matches if m.size in prior.SMALL]
    missed = [m for m in small if not m.hit(GRID[0])]
    flat = {s: [p for window in water[s] for p in window] for s in STRATA}
    rows = []
    by_pass: dict[str, list[int]] = {m.orbit: [] for m in small}
    for i, rule in enumerate(GRID):
        kept = [m for m in matches if m.hit(rule)]
        sizes = Counter(m.size for m in kept)
        counts = {s: sum(rule.keep(p) for p in flat[s]) for s in STRATA}
        rows.append(row(i, {b: sizes[b] for b in SIZE_BINS}, counts, area))
        orbits = Counter(m.orbit for m in kept if m.size in prior.SMALL)
        for orbit, results in by_pass.items():
            results.append(orbits[orbit])
    totals = [r["under25"] for r in rows]
    best = {k: choose(rows, totals, k) for k in GROUPS}
    winner = best["all"]
    choices: Counter[str] = Counter()
    held_hits = 0
    for held in by_pass.values():
        train = [n - k for n, k in zip(totals, held, strict=True)]
        pick = choose(rows, train)
        choices[str(pick)] += 1
        held_hits += held[pick]
    retention = metric(
        [
            dict(
                orbit=m.orbit,
                result={
                    "priority": {"100": 1},
                    "strict": {"100": int(m.hit(GRID[winner]))},
                },
            )
            for m in small
        ],
        "retention",
    )
    gains = [hits[winner] - hits[0] for hits in by_pass.values()]
    budget = headroom(rows[0]["water"], area)
    return dict(
        priority={b: sum(m.size == b for m in matches) for b in SIZE_BINS},
        water_km2=area,
        grid=rows,
        best=best,
        under25_retention=retention,
        pass_reselection=dict(
            hits=held_hits, denominator=len(small), choices=dict(choices)
        ),
        additional_gains=dict(passes=sum(g > 0 for g in gains), largest=max(gains)),
        headroom=budget,
        diagnostics={a: diagnostics(a, missed, water, budget) for a in STARTS},
        development_criteria_met=prior.next_step(retention, held_hits)
        == "independent_protocol",
    )
