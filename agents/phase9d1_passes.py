"""Pass-to-pass consistency of the fixed Phase 9D.1 candidates, development only."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass
from itertools import combinations, permutations
from typing import Any

import numpy as np
from scipy.stats import chi2, nbinom, poisson, rankdata

from agents import baseline_statistics as stats
from agents import phase9d1 as prior
from agents import phase9d1_margin as margin
from agents.phase9b_counts import ALPHA, TARGET, limit
from agents.phase9b_sample import STRATA
from agents.phase9d_counts import DRAWS, SEED

Row = dict[str, Any]
Array = np.ndarray[Any, np.dtype[Any]]
Pairs = list[tuple[int, int]]

ROWS = (0, 2, 18, 20)
PATHS = {"hh": 18, "hv": 2}
# April-September passes drawn in 9D, those with a small priority match, reserve.
DRAWN, CONTRIBUTING, RESERVE = 16, 7, 56
RATES = (0.75, 0.80, 0.85, 0.90, 0.95)
CORRELATIONS = (0.0, 0.1, 0.2)
PASSES = (5, 7, 10, 15, 20, 25, 30, 40, 50)
TRIALS = 4000
VARIATIONS = (0.0, 0.5, 1.0)
WINDOWS = range(6, 61)
POWER = 0.8


@dataclass(frozen=True)
class Case:
    """One priority match, with the median calibrated level of its window."""

    match: margin.Match
    hh_db: float
    hv_db: float


@dataclass(frozen=True)
class Window:
    """Water peaks on one NL pass."""

    area: float
    priority: int
    peaks: list[margin.Peak]


def allocations(total: int, caps: Sequence[int]) -> Iterator[tuple[int, ...]]:
    if not caps:
        if total == 0:
            yield ()
        return
    for k in range(max(0, total - sum(caps[1:])), min(total, caps[0]) + 1):
        for rest in allocations(total - k, caps[1:]):
            yield (k, *rest)


def common_rate_p(pairs: Pairs) -> float:
    """Exact p-value for one shared rate, given the pass sizes and total hits."""
    sizes = [n for _, n in pairs]
    # Hits and misses order allocations identically, so enumerate the smaller.
    part = min([h for h, _ in pairs], [n - h for h, n in pairs], key=sum)
    scale = math.lcm(*sizes)

    def spread(v: Sequence[int]) -> int:
        return sum(k * k * (scale // n) for k, n in zip(v, sizes, strict=True))

    observed = spread(part)
    extreme = sum(
        math.prod(math.comb(n, k) for k, n in zip(v, sizes, strict=True))
        for v in allocations(sum(part), sizes)
        if spread(v) >= observed
    )
    return extreme / math.comb(sum(sizes), sum(part))


def exposure_p(counts: Sequence[int], areas: Sequence[float]) -> float | None:
    """Exact p-value for candidates falling in proportion to water area."""
    total = sum(counts)
    if not total:
        return None
    whole = math.fsum(areas)

    def spread(v: Sequence[int]) -> float:
        return math.fsum(k * k / a for k, a in zip(v, areas, strict=True))

    observed = spread(counts) * (1 - 1e-12)
    return min(
        1.0,
        math.fsum(
            math.factorial(total)
            * math.prod(
                (a / whole) ** k / math.factorial(k)
                for k, a in zip(v, areas, strict=True)
            )
            for v in allocations(total, [total] * len(areas))
            if spread(v) >= observed
        ),
    )


def by_pass(matches: list[margin.Match], i: int) -> Pairs:
    rule = margin.GRID[i]
    totals = Counter(m.orbit for m in matches)
    hits = Counter(m.orbit for m in matches if m.hit(rule))
    return [(hits[o], totals[o]) for o in sorted(totals)]


def retention(pairs: Pairs) -> Row:
    hits, n = sum(h for h, _ in pairs), sum(n for _, n in pairs)
    top = max(n for _, n in pairs)
    big = [p for p in pairs if p[1] == top]
    rest = [p for p in pairs if p[1] < top]
    return dict(
        hits=hits,
        denominator=n,
        passes=len(pairs),
        effective_passes=n * n / sum(k * k for _, k in pairs),
        pooled=hits / n,
        mean_of_passes=math.fsum(h / k for h, k in pairs) / len(pairs),
        largest=dict(
            passes=len(big), hits=sum(h for h, _ in big), denominator=top * len(big)
        ),
        others=dict(
            passes=len(rest),
            hits=sum(h for h, _ in rest),
            denominator=sum(k for _, k in rest),
        ),
        passes_keeping_all=sum(h == k for h, k in pairs),
        common_rate_p=common_rate_p(pairs),
    )


def verdict(gains: Row, opportunities: Row) -> str:
    if gains["passes"] >= 3 and 2 * gains["largest"] <= gains["forecasts"]:
        return "repeats"
    return "untested" if opportunities["passes"] < 3 else "did_not_repeat"


def path(small: list[margin.Match], family: str) -> Row:
    """Count missed forecasts this family could recover, then those it did."""
    rule = margin.GRID[PATHS[family]]
    cut = rule.hh if family == "hh" else rule.hv
    missed = [m for m in small if not m.hit(margin.GRID[0])]

    def tally(keep: Callable[[margin.Peak], bool]) -> Row:
        found = Counter(
            m.orbit
            for m in missed
            if any(p.family == family and keep(p) for p in m.peaks)
        )
        return dict(
            forecasts=found.total(),
            passes=len(found),
            largest=max(found.values(), default=0),
        )

    single = tally(lambda p: "single" in p.starts)
    gains = tally(lambda p: rule.start in p.starts and margin.passes(p.margin, cut))
    return dict(
        any_single_band=single,
        support_row_85=tally(lambda p: rule.start in p.starts),
        gains=gains,
        verdict=verdict(gains, single),
    )


def stability(small: list[margin.Match], rows: list[Row]) -> Row:
    """Repeat the recorded selection on every proper subset of passes."""
    orbits = sorted({m.orbit for m in small})
    size = [sum(m.orbit == o for m in small) for o in orbits]
    table = [
        [sum(m.orbit == o and m.hit(rule) for m in small) for rule in margin.GRID]
        for o in orbits
    ]
    everything = set(range(len(orbits)))
    result = {}
    for count in range(1, len(orbits)):
        picks: Counter[str] = Counter()
        fixed = dict.fromkeys((0, 2, 20), 0)
        hits = trials = 0
        rates = []
        for training in combinations(range(len(orbits)), count):
            held = everything - set(training)
            totals = [sum(col) for col in zip(*(table[j] for j in training))]
            pick = margin.choose(rows, totals)
            picks[str(pick)] += 1
            n, h = sum(size[j] for j in held), sum(table[j][pick] for j in held)
            trials += n
            hits += h
            rates.append(h / n)
            for i in fixed:
                fixed[i] += sum(table[j][i] for j in held)
        result[str(count)] = dict(
            splits=len(rates),
            hits=hits,
            denominator=trials,
            choices=dict(sorted(picks.items(), key=lambda kv: (-kv[1], int(kv[0])))),
            lowest_split=min(rates),
            splits_at_target=sum(r >= 0.85 for r in rates),
            fixed_hits={str(i): k for i, k in fixed.items()},
        )
    return result


def workload(counts: list[int], areas: list[float]) -> Row:
    """Phase 9B density checks on whole passes, plus the limit after deletion."""
    total, whole = sum(counts), math.fsum(areas)
    pairs = [
        dict(acquisition_group=i, geographic_group=i, k=k, area=a)
        for i, (k, a) in enumerate(zip(counts, areas, strict=True))
    ]
    rates = []
    above = []
    for i, k in enumerate(counts):
        area = math.fsum(areas[:i] + areas[i + 1 :])
        rates.append((total - k) / area)
        if limit(total - k, area) > TARGET:
            above.append(k)
    interval = stats.block_interval(
        pairs, "k", "area", seed=SEED, resamples=DRAWS, alpha=2 * ALPHA
    )["interval"]
    worst = max([*rates, *([interval[1]] if interval else [])])
    return dict(
        count=total,
        passes=len(counts),
        passes_with_candidates=sum(k > 0 for k in counts),
        largest=max(counts),
        density=total / whole,
        deletion_density=[min(rates), max(rates)],
        bootstrap=interval,
        consistent=worst <= TARGET,
        limit_per_km2=limit(total, whole),
        limits_above_target=len(above),
        limits_above_after_removing_empty_pass=sum(k == 0 for k in above),
        area_p=exposure_p(counts, areas),
    )


def dispersion(counts: list[int], areas: list[float]) -> Row:
    whole, total = math.fsum(areas), sum(counts)
    expected = [total * a / whole for a in areas]
    x2 = math.fsum((k - e) ** 2 / e for k, e in zip(counts, expected, strict=True))
    df = len(counts) - 1
    return dict(count=total, dispersion=x2 / df, tail=float(chi2.sf(x2, df)))


def conditions(cases: list[Case]) -> Row:
    """Compare median window levels with row 0 retention by pass."""
    groups: dict[str, list[Case]] = {}
    for c in cases:
        groups.setdefault(c.match.orbit, []).append(c)
    orbits = sorted(groups)
    base, extra = margin.GRID[0], margin.GRID[PATHS["hh"]]
    kept = [sum(c.match.hit(base) for c in groups[o]) / len(groups[o]) for o in orbits]
    gained = [
        any(c.match.hit(extra) and not c.match.hit(base) for c in groups[o])
        for o in orbits
    ]
    y = rankdata(kept)
    result = {}
    for key in ("hh_db", "hv_db"):
        level = [float(np.median([getattr(c, key) for c in groups[o]])) for o in orbits]
        x = rankdata(level)
        rho, p = spearman(x, y)
        result[key] = dict(
            range_db=[min(level), max(level)],
            spearman=rho,
            exact_p=p,
            hh_gain_ranks=[float(r) for r, g in zip(x, gained, strict=True) if g],
        )
    return result


def spearman(x: Array, y: Array) -> tuple[float | None, float | None]:
    a, b = x - x.mean(), y - y.mean()
    norm = math.sqrt(float(a @ a) * float(b @ b))
    if not norm:
        return None, None
    orders = np.array(list(permutations(range(len(b)))))
    values = b[orders] @ a / norm
    rho = float(a @ b) / norm
    return rho, float(np.mean(np.abs(values) >= abs(rho) - 1e-12))


def resample_weights(passes: int) -> Array:
    """How often the registered bootstrap draws each pass, in block order."""
    drawn = np.random.default_rng(SEED).integers(0, passes, (DRAWS, passes))
    return np.stack([(drawn == j).sum(axis=1) for j in range(passes)], axis=1)


def criteria(hits: Array, sizes: Array, weights: Array) -> tuple[Array, Array]:
    """Registered retention criteria for each simulated study, one per row.

    Integer comparisons avoid storing resampled ratios. The second result marks
    studies whose bound is unavailable because every pass has the same rate.
    """
    h, n = hits.sum(axis=1), sizes.sum(axis=1)
    flat = (hits * sizes[:, :1] == hits[:, :1] * sizes).all(axis=1)
    left = 4 * (h[:, None] - hits) - 3 * (n[:, None] - sizes)
    ready = (n >= 20) & (20 * h >= 17 * n) & (left >= 0).all(axis=1)
    ok = np.zeros(len(hits), dtype=bool)
    position = 0.05 * (len(weights) - 1)
    lower = math.floor(position)
    pending = np.flatnonzero(ready & ~flat)
    for part in np.array_split(pending, len(pending) // 500 + 1):
        # Small integers stay exact in float32, which allows a fast product.
        excess = (4 * hits[part] - 3 * sizes[part]).T.astype(np.float32)
        below = (weights.astype(np.float32) @ excess < 0).sum(axis=0)
        ok[part] = below <= lower
        for i in part[below == lower + 1]:
            # The 5th percentile interpolates across the 75% boundary.
            values = (weights @ hits[i]) / (weights @ sizes[i])
            ok[i] = np.quantile(values, 0.05) >= 0.75
    return ok, ready & flat


def settled(points: Sequence[int], power: Sequence[float]) -> int | None:
    """Smallest size from which every larger tabulated size keeps the power."""
    first = None
    for n, value in zip(points, power, strict=True):
        if value < POWER:
            first = None
        elif first is None:
            first = n
    return first


def retention_design(small: list[margin.Match]) -> Row:
    sizes = np.array([n for _, n in by_pass(small, 0)])
    observed = {i: np.array(by_pass(small, i)) for i in (2, 20)}
    weights = {k: resample_weights(k) for k in PASSES}

    def run(seed: tuple[int, ...], draw: Callable[..., tuple[Array, Array]]) -> Row:
        power, unavailable = [], []
        for k in PASSES:
            h, n = draw(np.random.default_rng((SEED, *seed, k)), (TRIALS, k))
            ok, flat = criteria(h, n, weights[k])
            power.append(float(ok.mean()))
            unavailable.append(float(flat.mean()))
        return dict(power=power, unavailable=unavailable, passes=settled(PASSES, power))

    def model(rate: float, rho: float) -> Callable[..., tuple[Array, Array]]:
        def draw(rng: np.random.Generator, shape: tuple[int, int]) -> Any:
            n = rng.choice(sizes, shape)
            p: Any = rate
            if rho:
                scale = (1 - rho) / rho
                p = rng.beta(rate * scale, (1 - rate) * scale, shape)
            return rng.binomial(n, p), n

        return draw

    def empirical(pairs: Array) -> Callable[..., tuple[Array, Array]]:
        def draw(rng: np.random.Generator, shape: tuple[int, int]) -> Any:
            chosen = pairs[rng.integers(0, len(pairs), shape)]
            return chosen[..., 0], chosen[..., 1]

        return draw

    return dict(
        contributing_passes=list(PASSES),
        trials=TRIALS,
        model={
            f"{rate:.2f}": {
                f"{rho:.1f}": run((a, b), model(rate, rho))
                for b, rho in enumerate(CORRELATIONS)
            }
            for a, rate in enumerate(RATES)
        },
        observed_passes={
            str(i): run((100 + i,), empirical(pairs)) for i, pairs in observed.items()
        },
    )


def cap(area: float) -> int:
    """Largest count whose adjusted Poisson limit meets the density target."""
    k = -1
    while limit(k + 1, area) <= TARGET:
        k += 1
    return k


def density_design(count: int, windows: int, area: float) -> Row:
    """Exact chance of meeting the limit again at the same true density."""
    each, density = area / windows, count / area
    result = {}
    for cv in VARIATIONS:
        power = []
        for n in WINDOWS:
            mean, most = density * each * n, cap(each * n)
            if cv:
                shape = n / cv**2
                chance = nbinom.cdf(most, shape, shape / (shape + mean))
            else:
                chance = poisson.cdf(most, mean)
            power.append(float(chance))
        result[f"{cv:.1f}"] = dict(
            at_current_size=power[WINDOWS.index(windows)],
            windows=settled(WINDOWS, power),
        )
    return dict(density=density, km2_per_window=each, variation=result)


def decide(paths: Row, load: Row, design: Row) -> Row:
    carried = [k for k in PATHS if paths[k]["verdict"] == "repeats"]
    row = {(): 0, ("hh",): 18, ("hv",): 2, ("hh", "hv"): 20}[tuple(carried)]
    needed = design["model"]["0.90"]["0.1"]["passes"]
    span = stats.binomial_interval(CONTRIBUTING, DRAWN)
    assert span is not None
    rate = CONTRIBUTING / DRAWN
    return dict(
        development_row=row,
        carried=carried,
        held=[k for k in PATHS if k not in carried],
        workload_consistent=all(load[s][str(row)]["consistent"] for s in STRATA),
        contributing_passes_needed=needed,
        passes_to_draw=None if needed is None else math.ceil(needed / rate),
        yield_interval=span,
        reserve_contributing=dict(
            expected=RESERVE * rate, interval=[RESERVE * p for p in span]
        ),
        reserve_sufficient=needed is not None and needed <= RESERVE * rate,
        opens_independent_test=False,
    )


def analyse(cases: list[Case], water: dict[str, list[Window]], rows: list[Row]) -> Row:
    matches = [c.match for c in cases]
    chosen = [c for c in cases if c.match.size in prior.SMALL]
    small = [c.match for c in chosen]
    load: Row = {}
    for s in STRATA:
        areas = [w.area for w in water[s]]
        load[s] = {
            str(i): workload(
                [sum(margin.GRID[i].keep(p) for p in w.peaks) for w in water[s]], areas
            )
            for i in ROWS
        }
        load[s]["priority"] = dispersion([w.priority for w in water[s]], areas)
    paths = {k: path(small, k) for k in PATHS}
    design = retention_design(small)
    return dict(
        retention={
            name: {str(i): retention(by_pass(group, i)) for i in ROWS}
            for name, group in (("under25", small), ("all", matches))
        },
        passes_with_missed_forecasts=len(
            {m.orbit for m in small if not m.hit(margin.GRID[0])}
        ),
        paths=paths,
        stability=stability(small, rows),
        workload=load,
        conditions=conditions(chosen),
        design=dict(
            retention=design,
            density={
                s: density_design(
                    load[s]["20"]["count"],
                    len(water[s]),
                    math.fsum(w.area for w in water[s]),
                )
                for s in STRATA
                if load[s]["20"]["count"]
            },
        ),
        decision=decide(paths, load, design),
    )
