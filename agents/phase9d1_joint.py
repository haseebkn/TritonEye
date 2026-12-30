"""Development-only HH additions to margin row 2. No operational selector."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, dataclass
from itertools import product
from typing import Any

from agents.phase9b_counts import TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d1_hh import PATTERN
from agents.phase9d1_margin import headroom
from agents.phase9d1_misses import SMALL, Forecast, Peak
from agents.phase9d_ais import SIZE_BINS
from agents.phase9d_counts import metric

Row = dict[str, Any]
Counts = dict[str, int]
Water = dict[str, list[Peak]]
Samples = dict[str, list[Forecast]]
NAMES = ("earlier", "extension")
FAMILIES = ("neither", "margin", "support", "both")


@dataclass(frozen=True)
class Rule:
    hh: int | None = None
    margin: int | None = None
    support: int = 0
    enabled: bool = True

    @property
    def family(self) -> str:
        if not self.enabled:
            return "baseline"
        if self.margin is None:
            return "support" if self.support else "neither"
        return "both" if self.support else "margin"

    def adds(self, p: Peak) -> bool:
        return (
            self.enabled
            and p.pattern() == PATTERN
            and (self.hh is None or p.hh >= self.hh)
            and (self.margin is None or p.margin >= self.margin)
            and p.support >= self.support
        )


GRID = [Rule(enabled=False)] + [
    Rule(h, m, k) for h, m, k in product((None, 6, 8), (None, -6, -3, 0), (0, 1, 3, 5))
]


def workload(water: Counts, area: dict[str, float]) -> Row:
    upper = {s: limit(water[s], area[s]) for s in STRATA}
    return dict(
        water=water, upper_per_km2=upper, within_limits=max(upper.values()) <= TARGET
    )


@dataclass
class Outcome:
    """Keep pass membership local for the training-only tie-break."""

    hits: list[bool]
    added: int
    distant: Counter[str]

    def summary(self, rows: list[Forecast]) -> Row:
        bands = Counter(r.band for r, hit in zip(rows, self.hits, strict=True) if hit)
        gains = Counter(
            r.orbit
            for r, hit in zip(rows, self.hits, strict=True)
            if hit and r.band in SMALL and r.lost
        )
        return dict(
            hits={b: bands[b] for b in SIZE_BINS},
            under25=sum(bands[b] for b in SMALL),
            overall=sum(bands.values()),
            added=self.added,
            added_distant=sum(self.distant.values()),
            gained=sum(gains.values()),
            gain_passes=len(gains),
            largest_gain=max(gains.values(), default=0),
        )


def evaluate(rows: list[Forecast], rule: Rule) -> Outcome:
    hits = []
    added = 0
    distant: Counter[str] = Counter()
    for r in rows:
        # Only priority peaks can enter the union. A second peak never
        # scores a second hit, but it still adds a review.
        extra = [p for p in r.peaks if rule.adds(p)]
        hits.append(r.kept() or any(p.distance <= 100 for p in extra))
        if r.band in SMALL:
            added += len(extra)
            distant[r.orbit] += sum(p.distance > 250 for p in extra)
    return Outcome(hits, added, distant)


def choose(
    grid: list[Row],
    rows: list[Forecast],
    outcomes: list[Outcome],
    family: str = "all",
    omit: str | None = None,
) -> int:
    train = [i for i, r in enumerate(rows) if r.band in SMALL and r.orbit != omit]

    def rank(i: int) -> tuple[int, int, int, int, int]:
        result = outcomes[i]
        return (
            -sum(result.hits[j] for j in train),
            sum(grid[i]["water"].values()),
            sum(v for g, v in result.distant.items() if g != omit),
            int(GRID[i].margin is not None) + int(GRID[i].support > 0),
            i,
        )

    return min(
        (
            i
            for i, r in enumerate(grid)
            if r["within_limits"]
            and (i == 0 or family == "all" or GRID[i].family == family)
        ),
        key=rank,
    )


def selection(
    grid: list[Row], name: str, rows: list[Forecast], outcomes: list[Outcome]
) -> Row:
    best = {f: choose(grid, rows, outcomes, f) for f in (*FAMILIES, "all")}
    index = best["all"]
    stats = grid[index][name]
    small = [i for i, r in enumerate(rows) if r.band in SMALL and r.near]
    full = metric(
        [
            dict(
                orbit=rows[i].orbit,
                result={
                    "priority": {"100": 1},
                    "strict": {"100": int(outcomes[index].hits[i])},
                },
            )
            for i in small
        ],
        "retention",
    )
    # Reselect once per contributing pass. An unmatched forecast still
    # contributes distant work, so omit all windows on that pass in choose().
    held = 0
    for g in {rows[i].orbit for i in small}:
        fold = choose(grid, rows, outcomes, omit=g)
        held += sum(outcomes[fold].hits[i] for i in small if rows[i].orbit == g)
    return dict(
        best=best, full=full, held_hits=held, screens=screens(full, held, stats)
    )


def screens(full: Row, held: int, stats: Row) -> Row:
    lower, deletion = full["bootstrap_lower_95"], full["leave_one_pass_out"]
    return dict(
        point=full["rate"] is not None and full["rate"] >= 0.85,
        reselection=full["denominator"] > 0 and held >= 0.85 * full["denominator"],
        bootstrap=lower is not None and lower >= 0.75,
        deletion=deletion is not None and deletion[0] >= 0.75,
        repetition=stats["gain_passes"] >= 3
        and 2 * stats["largest_gain"] <= stats["gained"],
    )


def closure(
    samples: Samples,
    water: Water,
    base: Counts,
    area: dict[str, float],
    *,
    with_hh: bool,
) -> Row:
    """Exact minimum upward-closed union for every subset of eligible witnesses.

    A bit identifies one witness, not one forecast. Multiple witnesses can
    recover the same forecast or dominate the same water peak. Count each once.
    """
    witnesses = [
        (name, j, p)
        for name in NAMES
        for j, r in enumerate(samples[name])
        if r.band in SMALL and r.lost
        for p in r.near
        if p.pattern() == PATTERN
    ]
    if len(witnesses) > 8:
        raise ValueError("Unexpected witness count")

    def mask(p: Peak) -> int:
        if p.pattern() != PATTERN:
            return 0
        return sum(
            1 << i
            for i, (_, _, w) in enumerate(witnesses)
            if p.margin >= w.margin
            and p.support >= w.support
            and (not with_hh or p.hh >= w.hh)
        )

    cases = [(n, j, mask(p)) for n, j, p in witnesses]
    distant = {
        n: [
            mask(p)
            for r in samples[n]
            if r.band in SMALL
            for p in r.peaks
            if p.distance > 250
        ]
        for n in NAMES
    }
    sea = {s: [mask(p) for p in water[s]] for s in STRATA}
    room = headroom(base, area)
    pairs = set()
    # Each extension loss has one eligible witness. Recovering all of
    # them necessarily accepts their union, even without any earlier gains.
    extension = [j for n, j, _ in cases if n == "extension"]
    if len(extension) != len(set(extension)):
        raise ValueError("Extension minimum requires unique witnesses")
    required = sum(1 << i for i, (n, _, _) in enumerate(cases) if n == "extension")
    minimum: Row = {}
    for subset in range(1 << len(cases)):
        gains = {
            n: len({j for name, j, m in cases if name == n and m & subset})
            for n in NAMES
        }
        extra = {s: sum(bool(m & subset) for m in sea[s]) for s in STRATA}
        far = {n: sum(bool(m & subset) for m in distant[n]) for n in NAMES}
        if all(extra[s] <= room[s] for s in STRATA):
            pairs.add(tuple(gains[n] for n in NAMES))
        if subset == required:
            minimum = dict(
                gains=gains,
                added_distant=far,
                added_water=extra,
                **workload({s: base[s] + extra[s] for s in STRATA}, area),
            )
    return dict(
        subsets=1 << len(cases),
        gain_pairs=[list(pair) for pair in sorted(pairs)],
        all_extension_minimum=minimum,
    )


def compare(samples: Samples, water: Water, area: dict[str, float]) -> Row:
    base = {s: sum(p.kept()[1] for p in water[s]) for s in STRATA}
    grid = []
    outcomes = {n: [evaluate(samples[n], rule) for rule in GRID] for n in NAMES}
    for i, rule in enumerate(GRID):
        counts = {s: base[s] + sum(rule.adds(p) for p in water[s]) for s in STRATA}
        grid.append(
            dict(
                index=i,
                rule=asdict(rule),
                family=rule.family,
                **workload(counts, area),
                **{n: outcomes[n][i].summary(samples[n]) for n in NAMES},
            )
        )
    choices = {n: selection(grid, n, samples[n], outcomes[n]) for n in NAMES}
    transfer = choices["earlier"]["best"]["all"]
    return dict(
        water_km2=area,
        headroom=headroom(base, area),
        grid=grid,
        selection=choices,
        transfer=dict(index=transfer, **grid[transfer]["extension"]),
        both_targets=[
            r["index"]
            for r in grid
            if r["within_limits"]
            and all(
                r[n]["under25"] >= 0.85 * choices[n]["full"]["denominator"]
                for n in NAMES
            )
        ],
        ceilings={
            k: closure(samples, water, base, area, with_hh=hh)
            for k, hh in (("margin_support", False), ("margin_support_hh", True))
        },
    )
