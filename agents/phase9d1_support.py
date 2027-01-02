"""Offline Phase 9D.1 comparison of HV structure on single-band additions."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import asdict, dataclass
from itertools import product
from statistics import median
from typing import Any

from agents import phase9d1 as prior
from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.phase9d_counts import metric

Row = dict[str, Any]
ANCHORS = (90, 70, 55, 25)
FEATURES = ("support", "spread", "concentration")
GROUPS = {
    "support": ("support",),
    "spread": ("spread",),
    "concentration": ("concentration",),
    "spatial": ("support", "concentration"),
    "all": FEATURES,
}


@dataclass(frozen=True)
class Peak:
    """Radar evidence only, without coordinates or forecast attributes."""

    strict: bool
    family: str
    anchors: frozenset[int]
    support: int
    spread: float
    concentration: float

    @classmethod
    def from_pair(cls, p: Row, ref: Row) -> Peak:
        support, spread = ref["support"], ref["sector_spread_db"]
        concentration = ref["contrast_3_db"] - ref["contrast_5_db"]
        if (
            type(support) is not int
            or not 0 <= support <= 9
            or not 0 <= spread < math.inf
            or not math.isfinite(concentration)
        ):
            raise ValueError("Invalid HV structure")
        family = "hv" if p["reason"] in prior.HV else p["reason"]
        anchors = frozenset(
            a for a in ANCHORS if not p["strict"] and prior.GRID[a].keep(p, ref)
        )
        return cls(p["strict"], family, anchors, support, spread, concentration)


@dataclass(frozen=True)
class Rule:
    anchor: int
    min_support: int = 0
    max_spread: float | None = None
    min_concentration: float | None = None

    def keep(self, p: Peak) -> bool:
        return p.strict or (
            self.anchor in p.anchors
            and p.support >= self.min_support
            and (self.max_spread is None or p.spread <= self.max_spread)
            and (
                self.min_concentration is None
                or p.concentration >= self.min_concentration
            )
        )

    def active(self) -> set[str]:
        return {
            key
            for key, on in zip(
                FEATURES,
                (
                    self.min_support > 0,
                    self.max_spread is not None,
                    self.min_concentration is not None,
                ),
                strict=True,
            )
            if on
        }


GRID = [Rule(0)] + [
    Rule(*args) for args in product(ANCHORS, (0, 1, 3, 5), (None, 2, 1, 0.5), (None, 1))
]


def ranked_peaks(ranked: Row) -> list[tuple[tuple[int, int], Peak]]:
    return [
        ((p["xy"][0], p["xy"][1]), Peak.from_pair(p, ref))
        for p, ref in prior.priority(ranked)
    ]


def select(ranked: Row, rule: Rule) -> list[list[int]]:
    """Filter in Phase 7.5 order without modifying either original list."""
    return [list(xy) for xy, p in ranked_peaks(ranked) if rule.keep(p)]


@dataclass
class Match:
    orbit: str
    size: str
    peaks: list[Peak]


def match(entry: Row, ranked: Row) -> Match | None:
    x, y = entry["forecast"]["target"]
    left, top = entry["window"][:2]
    target = (x - left, y - top)
    near = [p for xy, p in ranked_peaks(ranked) if math.dist(xy, target) <= 10]
    return Match(entry["orbit"], entry["size_bin"], near) if near else None


def _describe(peaks: list[Peak]) -> Row:
    out = {}
    for family in ("hh_only", "hv"):
        part = [p for p in peaks if p.family == family]
        medians = (
            {k: median(getattr(p, k) for p in part) for k in FEATURES}
            if len(part) >= 3
            else None
        )
        out[family] = dict(peaks=len(part), medians=medians)
    return out


def _dominates(coastal: Peak, target: Peak, features: tuple[str, ...]) -> bool:
    """A monotone filter accepting the target would also accept this peak."""
    return (
        coastal.family == target.family
        and ("support" not in features or coastal.support >= target.support)
        and ("spread" not in features or coastal.spread <= target.spread)
        and (
            "concentration" not in features
            or coastal.concentration >= target.concentration
        )
    )


def diagnostic(anchor: int, small: list[Match], water: dict[str, list[Peak]]) -> Row:
    lost = [m for m in small if not any(p.strict for p in m.peaks)]
    candidates = [[p for p in m.peaks if anchor in p.anchors] for m in lost]
    extra = {s: [p for p in water[s] if anchor in p.anchors] for s in STRATA}
    ceilings = {}
    for name, features in GROUPS.items():
        possible = sum(
            any(
                not any(_dominates(c, p, features) for c in extra["coastal"])
                for p in peaks
            )
            for peaks in candidates
        )
        ceilings[name] = len(small) - len(lost) + possible
    return dict(
        missed_forecasts_with_addition=sum(bool(peaks) for peaks in candidates),
        in_gate=_describe([p for peaks in candidates for p in peaks]),
        extra_water={s: _describe(extra[s]) for s in STRATA},
        coastal_ceiling=ceilings,
    )


def row(
    i: int, hits: dict[str, int], water: dict[str, int], area: dict[str, float]
) -> Row:
    upper = {s: limit(water[s], area[s]) for s in STRATA}
    return dict(
        rule=asdict(GRID[i]),
        hits=hits,
        under25=sum(hits[b] for b in prior.SMALL),
        overall=sum(hits.values()),
        water=water,
        upper_per_km2=upper,
        within_limits=max(upper.values()) <= TARGET,
    )


def choose(
    rows: list[Row], hits: list[int], features: tuple[str, ...] = FEATURES
) -> int:
    """Use only supplied training hits, with the NL screen fixed across folds."""
    eligible = [
        i
        for i, r in enumerate(rows)
        if r["within_limits"] and GRID[i].active().issubset(features)
    ]
    if not eligible:
        raise ValueError("No eligible rule")
    return min(
        eligible,
        key=lambda i: (
            -hits[i],
            sum(rows[i]["water"].values()),
            len(GRID[i].active()),
            i,
        ),
    )


def compare(
    matches: list[Match], water: dict[str, list[Peak]], area: dict[str, float]
) -> Row:
    small = [m for m in matches if m.size in prior.SMALL]
    passes = sorted({m.orbit for m in small})
    if len(passes) < 2:
        raise ValueError("Need multiple contributing passes")
    rows = []
    pass_hits: dict[str, list[int]] = {o: [] for o in passes}
    for i, rule in enumerate(GRID):
        kept = [m for m in matches if any(rule.keep(p) for p in m.peaks)]
        hits = {b: sum(m.size == b for m in kept) for b in SIZE_BINS}
        counts = {s: sum(rule.keep(p) for p in water[s]) for s in STRATA}
        rows.append(row(i, hits, counts, area))
        by_pass = Counter(m.orbit for m in kept if m.size in prior.SMALL)
        for orbit in passes:
            pass_hits[orbit].append(by_pass[orbit])

    totals = [r["under25"] for r in rows]
    best = {name: choose(rows, totals, keys) for name, keys in GROUPS.items()}
    winner = GRID[best["all"]]
    held_hits = 0
    choices: Counter[str] = Counter()
    for held in pass_hits.values():
        train = [n - k for n, k in zip(totals, held, strict=True)]
        index = choose(rows, train)
        choices[str(index)] += 1
        held_hits += held[index]
    trials = [
        dict(
            orbit=m.orbit,
            result={
                "priority": {"100": 1},
                "strict": {"100": int(any(winner.keep(p) for p in m.peaks))},
            },
        )
        for m in small
    ]
    retention = metric(trials, "retention")
    return dict(
        priority={b: sum(m.size == b for m in matches) for b in SIZE_BINS},
        water_km2=area,
        grid=rows,
        best_by_features=best,
        under25_retention=retention,
        pass_reselection=dict(
            hits=held_hits, denominator=len(small), choices=dict(choices)
        ),
        diagnostics={str(a): diagnostic(a, small, water) for a in ANCHORS},
        development_criteria_met=prior.next_step(retention, held_hits)
        == "independent_protocol",
    )
