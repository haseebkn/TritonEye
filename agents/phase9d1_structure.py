"""Development-only radar structure around HH-only peaks. No operational selector."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass, field
from itertools import combinations
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from agents import phase9d1_joint as joint
from agents import phase75
from agents.phase9b_sample import STRATA
from agents.phase9d1_hh import PATTERN
from agents.phase9d1_misses import SMALL, Forecast, Peak
from agents.phase9d_counts import metric

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
NEW = (
    "concentration_hh",
    "concentration_hv",
    "prominence_hh",
    "prominence_hv",
    "fine_hh",
    "fine_hv",
    "coarse_hh",
    "coarse_hv",
    "spread_hh",
)
KNOWN = ("hh", "support", "margin")
FEATURES = (*NEW, *KNOWN)
# Lower texture is favoured. Fixed in the plan before any measurement.
SIGN = np.array([1] * 4 + [-1] * 5 + [1] * 3, dtype=float)
FAMILIES = {
    "concentration": (0, 1),
    "texture": (2, 3, 4, 5, 6, 7, 8),
    "nine": tuple(range(9)),
    "nine_and_known": tuple(range(12)),
}
SHELL = np.ones((11, 11), bool)
SHELL[3:8, 3:8] = False
# Centres of 3x3 boxes lying wholly in the ring. Guard pixels never enter.
BOXES = np.ones((59, 59), bool)
BOXES[23:36, 23:36] = False
BLOCKS = np.ones((11, 11), bool)
BLOCKS[4:7, 4:7] = False
DRAWS = 10_000
SEED = 20261230
RULES = [(g, f) for g in range(1, len(joint.GRID)) for f in range(len(NEW))]


def _db(values: Any) -> Any:
    return 10 * np.log10(values)


def _halfwidth(power: Array) -> float:
    low, high = np.quantile(_db(power), (0.16, 0.84))
    return float(high - low) / 2


def _background(patch: Array) -> tuple[Any, Any, Any]:
    """Phase 7.5 capped mean, 99th percentile and sector spread for one band.

    Keep double-precision scalars. A Python float would let the single-precision
    peak value round the margin.
    """
    sample = patch[phase75.RING]
    tail = np.quantile(sample, 0.99)
    sectors = [
        np.median(s)
        for s in (patch[:25], patch[-25:], patch[25:36, :25], patch[25:36, -25:])
    ]
    return (
        _db(np.minimum(sample, tail).mean()),
        _db(tail),
        _db(max(sectors) / min(sectors)),
    )


def structure(patch: Array) -> tuple[float, float, float, float]:
    """Concentration, prominence, fine and coarse texture of a 61x61 power patch."""
    if patch.shape != (61, 61) or not np.isfinite(patch).all() or (patch <= 0).any():
        raise ValueError("Full positive power patch required")
    core = patch[29:32, 29:32].mean()
    boxes = sliding_window_view(patch, (3, 3)).mean((2, 3))[BOXES]
    blocks = patch[3:58, 3:58].reshape(11, 5, 11, 5).mean((1, 3))[BLOCKS]
    return (
        float(_db(core / patch[25:36, 25:36][SHELL].mean())),
        float(_db(core / np.quantile(boxes, 0.99))),
        _halfwidth(patch[phase75.RING]),
        _halfwidth(blocks),
    )


def measure(image: Array, points: list[tuple[int, int]]) -> list[Row]:
    """New values beside a recalculation of every saved one, for matching."""
    power = 10 ** (image.astype(float) / 10)
    floor = float(_db(np.quantile(power[1].reshape(16, 32, 16, 32).mean((1, 3)), 0.1)))
    rows = []
    for x, y in points:
        hh, hv = power[:, y - 30 : y + 31, x - 30 : x + 31]
        values = np.array([structure(hh), structure(hv)]).T.ravel()
        hh_bg, _, hh_spread = _background(hh)
        bg, tail, spread = _background(hv)
        threshold = max(floor + 6, bg + 6, tail + 2) + min(2, spread / 2)
        core = hv[28:33, 28:33]
        rows.append(
            dict(
                new=[*map(float, values), float(hh_spread)],
                saved=dict(
                    hh=float(_db(hh[29:32, 29:32].mean()) - hh_bg),
                    hv=float(_db(core[1:4, 1:4].mean()) - bg),
                    hv5=float(_db(core.mean()) - bg),
                    support=int((core[1:4, 1:4] > 10 ** ((bg + 3) / 10)).sum()),
                    margin=float(image[1, y, x] - threshold),
                    spread=float(spread),
                    background=float(bg),
                ),
            )
        )
    return rows


@dataclass(frozen=True)
class Seen:
    window: int
    orbit: str
    peak: Peak
    scores: tuple[float, ...]


def seen(window: int, orbit: str, peak: Peak, new: list[float]) -> Seen:
    raw = np.array([*new, peak.hh, peak.support, peak.margin], dtype=float)
    if raw.shape != SIGN.shape or not np.isfinite(raw).all():
        raise ValueError("Incomplete structure")
    return Seen(window, orbit, peak, tuple(map(float, raw * SIGN)))


def matrix(peaks: list[Seen]) -> Array:
    return np.array([p.scores for p in peaks], dtype=float).reshape(-1, len(FEATURES))


@dataclass
class Sample:
    """Small-vessel forecasts only. Eligible peaks can be added to margin row 2."""

    rows: list[Forecast] = field(default_factory=list)
    cases: list[Seen] = field(default_factory=list)
    distant: list[Seen] = field(default_factory=list)
    other: list[Seen] = field(default_factory=list)
    matched: list[Seen] = field(default_factory=list)
    kept_distant: list[Seen] = field(default_factory=list)

    @property
    def pool(self) -> list[Seen]:
        return self.cases + self.distant

    @property
    def windows(self) -> list[int]:
        return [p.window for p in self.cases]


def collect(items: list[tuple[Forecast, list[list[float]]]]) -> Sample:
    sample = Sample()
    for band in SMALL:
        for row, values in items:
            if row.band != band:
                continue
            window = len(sample.rows)
            sample.rows.append(row)
            first = True
            for p, new in zip(row.peaks, values, strict=True):
                s = seen(window, row.orbit, p, new)
                if p.pattern() == PATTERN:
                    if p.distance <= 100 and row.lost:
                        sample.cases.append(s)
                    elif p.distance > 250:
                        sample.distant.append(s)
                    else:
                        sample.other.append(s)
                elif p.kept()[1]:
                    if p.distance > 250:
                        sample.kept_distant.append(s)
                    elif p.distance <= 100 and first:
                        sample.matched.append(s)
                        first = False
    return sample


# --- Question 1: separation -------------------------------------------------


def wins(a: Array, b: Array) -> Array:
    """One comparison per pair and measurement, with ties counting half."""
    x, y = a[:, None], b[None]
    result: Array = (x > y) + 0.5 * (x == y)
    return result


def ranks(cases: list[Seen], others: list[Seen], *, same_pass: bool) -> Row:
    w = wins(matrix(cases), matrix(others))
    a = np.array([p.orbit for p in cases])
    b = np.array([p.orbit for p in others])
    use = a[:, None] == b[None] if same_pass else np.ones(w.shape[:2], bool)
    if not use.any():
        return dict(pairs=0, share=None, leave_one_pass_out=None)
    deleted = []
    for orbit in sorted({*a, *b}):
        left = use & (a[:, None] != orbit) & (b[None] != orbit)
        if left.any():
            deleted.append(w[left].mean(0))
    share = w[use].mean(0)
    return dict(
        pairs=int(use.sum()),
        share=dict(zip(FEATURES, map(float, share), strict=True)),
        leave_one_pass_out=(
            {
                k: [float(min(column)), float(max(column))]
                for k, column in zip(FEATURES, np.array(deleted).T, strict=True)
            }
            if deleted
            else None
        ),
    )


def relabel(cases: list[Seen], others: list[Seen], rng: np.random.Generator) -> Array:
    """Swap case labels among peaks on the same pass. Slots keep their pass."""
    orbits = [p.orbit for p in cases + others]
    picks = np.empty((DRAWS, len(cases)), int)
    for orbit in sorted({p.orbit for p in cases}):
        slots = [i for i, p in enumerate(cases) if p.orbit == orbit]
        members = np.array([i for i, o in enumerate(orbits) if o == orbit])
        mixed = rng.permuted(np.tile(members, (DRAWS, 1)), axis=1)
        picks[:, slots] = mixed[:, : len(slots)]
    return picks


def shares(cases: list[Seen], others: list[Seen], picks: Array) -> Array:
    """Same-pass shares for each labelling, one row per draw."""
    peaks = cases + others
    orbit = np.array([p.orbit for p in peaks])
    same = orbit[:, None] == orbit[None]
    w = wins(matrix(peaks), matrix(peaks)) * same[..., None]
    total = w.sum(1)
    pairs = sum(p.orbit == q.orbit for p in cases for q in others)
    if not pairs:
        raise ValueError("No same-pass comparison")
    out = []
    for part in np.array_split(picks, max(1, len(picks) // 250)):
        inner = w[part[:, :, None], part[:, None, :]].sum((1, 2))
        out.append((total[part].sum(1) - inner) / pairs)
    return np.concatenate(out)


def at_least(null: Array, value: float) -> float:
    return float((null >= value - 1e-12).mean())


def separation(cases: list[Seen], others: list[Seen], picks: Array) -> Row:
    n = len(NEW)
    truth = shares(cases, others, np.arange(len(cases))[None])[0]
    null = shares(cases, others, picks)
    best = int(truth[:n].argmax())
    return dict(
        cases=len(cases),
        others=len(others),
        case_passes=len({p.orbit for p in cases}),
        pooled=ranks(cases, others, same_pass=False),
        same_pass=ranks(cases, others, same_pass=True),
        best_new=NEW[best],
        chance_single={
            k: at_least(null[:, i], truth[i]) for i, k in enumerate(FEATURES)
        },
        chance_best_of_nine=at_least(null[:, :n].max(1), truth[best]),
    )


def medians(groups: dict[str, list[Seen]]) -> Row:
    return {
        name: dict(
            peaks=len(peaks),
            medians=(
                dict(
                    zip(
                        FEATURES,
                        map(float, np.median(matrix(peaks), axis=0) * SIGN),
                        strict=True,
                    )
                )
                if len(peaks) >= 3
                else None
            ),
        )
        for name, peaks in groups.items()
    }


# --- Question 2: one measurement added to a starting filter -----------------


Water = dict[str, list[Seen]]


def gate(peaks: list[Seen]) -> Array:
    """Starting filters by peak, one row per joint row 1 to 48."""
    return np.array([[r.adds(p.peak) for p in peaks] for r in joint.GRID[1:]], bool)


def cutoff(scores: list[Array], room: list[int]) -> float:
    """Loosest exclusive cutoff that leaves every stratum within its room."""
    cuts = [-math.inf]
    for values, k in zip(scores, room, strict=True):
        if len(values) > k:
            cuts.append(float(np.sort(values)[::-1][k]))
    return max(cuts)


@dataclass
class Fitted:
    """Cutoffs depend on NL peaks alone. Forecasts never enter."""

    cuts: list[float]
    water: list[dict[str, int]]

    def accept(self, peaks: list[Seen]) -> Array:
        """Rule zero adds nothing. Later rows follow RULES."""
        s, g = matrix(peaks), gate(peaks).reshape(len(joint.GRID) - 1, -1)
        rows = [np.zeros(len(peaks), bool)]
        for (i, f), cut in zip(RULES, self.cuts, strict=True):
            rows.append(g[i - 1] & (s[:, f] > cut))
        return np.array(rows, bool)


def fit(water: Water, room: dict[str, int]) -> Fitted:
    s = {k: matrix(water[k]) for k in STRATA}
    g = {k: gate(water[k]).reshape(len(joint.GRID) - 1, -1) for k in STRATA}
    limits = [room[k] for k in STRATA]
    cuts, counts = [], []
    for i, f in RULES:
        values = [s[k][g[k][i - 1], f] for k in STRATA]
        cut = cutoff(values, limits)
        cuts.append(cut)
        counts.append(
            {k: int((v > cut).sum()) for k, v in zip(STRATA, values, strict=True)}
        )
    return Fitted(cuts, counts)


def refit(water: Water, room: dict[str, int], rule: int) -> dict[str, int]:
    """Added peaks in each NL window using a cutoff fitted without that window."""
    if rule == 0:
        return {s: 0 for s in STRATA}
    i, f = RULES[rule - 1]
    limits = [room[s] for s in STRATA]
    added = Counter({s: 0 for s in STRATA})
    peaks = [(s, p) for s in STRATA for p in water[s] if joint.GRID[i].adds(p.peak)]
    for window in sorted({p.window for _, p in peaks}):
        values = [
            np.array([p.scores[f] for k, p in peaks if k == s and p.window != window])
            for s in STRATA
        ]
        cut = cutoff(values, limits)
        for s, p in peaks:
            added[s] += p.window == window and p.scores[f] > cut
    return dict(added)


def outcomes(sample: Sample, fitted: Fitted) -> list[Row]:
    groups = [fitted.accept(g) for g in (sample.cases, sample.distant, sample.other)]
    rows = []
    for near, far, other in zip(*groups, strict=True):
        won = {p.window: p.orbit for p, k in zip(sample.cases, near, strict=True) if k}
        by_pass = Counter(won.values())
        rows.append(
            dict(
                gained=len(won),
                gain_passes=len(by_pass),
                largest_gain=max(by_pass.values(), default=0),
                added=int(near.sum() + far.sum() + other.sum()),
                added_distant=int(far.sum()),
            )
        )
    return rows


def rank(gained: int, distant: int, water: int, rule: int) -> tuple[int, int, int, int]:
    return -gained, distant, water, rule


def choose(rows: list[Row], water: list[int]) -> int:
    return min(
        range(len(rows)),
        key=lambda i: rank(rows[i]["gained"], rows[i]["added_distant"], water[i], i),
    )


def omitting(sample: Sample, orbit: str) -> Sample:
    """Drop every small-vessel window on a pass, matched or not."""
    return Sample(
        cases=[p for p in sample.cases if p.orbit != orbit],
        distant=[p for p in sample.distant if p.orbit != orbit],
        other=[p for p in sample.other if p.orbit != orbit],
    )


def selection(sample: Sample, fitted: Fitted, water: list[int]) -> Row:
    rows = outcomes(sample, fitted)
    best = choose(rows, water)
    small = [i for i, r in enumerate(sample.rows) if r.near]
    accept = fitted.accept(sample.cases)

    def hit(i: int, rule: int) -> bool:
        return sample.rows[i].kept() or any(
            p.window == i and accept[rule, j] for j, p in enumerate(sample.cases)
        )

    full = metric(
        [
            dict(
                orbit=sample.rows[i].orbit,
                result={
                    "priority": {"100": 1},
                    "strict": {"100": int(hit(i, best))},
                },
            )
            for i in small
        ],
        "retention",
    )
    held = 0
    for orbit in sorted({sample.rows[i].orbit for i in small}):
        fold = choose(outcomes(omitting(sample, orbit), fitted), water)
        held += sum(hit(i, fold) for i in small if sample.rows[i].orbit == orbit)
    return dict(
        rule=best,
        full=full,
        held_hits=held,
        screens=joint.screens(full, held, rows[best]),
    )


def gains(accepted: Array, windows: list[int]) -> Array:
    """Distinct forecasts. The last axis of accepted follows the case slots."""
    parts = [
        accepted[..., [i for i, w in enumerate(windows) if w == window]].any(-1)
        for window in sorted(set(windows))
    ]
    result: Array = np.sum(parts, axis=0)
    return result


def transfer_chance(
    samples: dict[str, Sample],
    fitted: Fitted,
    water: list[int],
    picks: dict[str, Array],
) -> Row:
    """Relabel both samples together, then repeat selection and transfer."""
    order = np.arange(len(RULES) + 1)[:, None]
    won, chosen = {}, {}
    for name, sample in samples.items():
        accept = fitted.accept(sample.pool)
        labelled = np.concatenate([np.arange(len(sample.cases))[None], picks[name]])
        taken = accept[:, labelled]  # rule, draw, slot
        gain = gains(taken, sample.windows)
        distant = accept.sum(1)[:, None] - taken.sum(-1)
        key = (
            (-gain * 10**4 + distant) * 10**4 + np.array(water)[:, None]
        ) * 10**4 + order
        won[name] = gain
        chosen[name] = key.argmin(0)
    out: Row = {}
    a, b = joint.NAMES
    for train, test in ((a, b), (b, a)):
        carried = won[test][chosen[train], np.arange(DRAWS + 1)]
        out[f"{train}_to_{test}"] = dict(
            rule=int(chosen[train][0]),
            gained=int(carried[0]),
            chance=at_least(carried[1:], carried[0]),
            chance_any_gain=at_least(carried[1:], 1),
        )
    for name in samples:
        top = won[name].max(0)
        out[f"best_rule_{name}"] = dict(
            gained=int(top[0]), chance=at_least(top[1:], top[0])
        )
    return out


# --- Question 3: exact bound for any upward-closed combination --------------


def dominates(peaks: Array, witnesses: Array, keys: tuple[int, ...]) -> Array:
    """Witness by peak. True where the peak is at least as strong on every key."""
    a, b = peaks[:, keys], witnesses[:, keys]
    result: Array = (a[None] >= b[:, None]).all(-1)
    return result


def bound(
    samples: dict[str, Sample],
    water: Water,
    room: dict[str, int],
    picks: dict[str, Array],
    keys: tuple[int, ...],
) -> Row:
    """Accepting a witness forces every peak that is at least as strong on all keys.

    The union is itself such a rule, so subsets of witnesses give exact
    attainable gains. Chance repeats the bound on relabelled cases.
    """
    sea = matrix([p for s in STRATA for p in water[s]])
    stratum = np.array([s for s in STRATA for _ in water[s]])
    forced = {}
    for name, sample in samples.items():
        labelled = np.concatenate([np.arange(len(sample.cases))[None], picks[name]])
        forced[name] = dominates(sea, matrix(sample.pool), keys)[labelled]

    def fits(union: Array) -> Array:
        ok = np.ones(len(union), bool)
        for s in STRATA:
            ok &= union[:, stratum == s].sum(1) <= room[s]
        return ok

    out: Row = {}
    for name, sample in samples.items():
        most = np.zeros(DRAWS + 1, int)
        n = len(sample.cases)
        for k in range(1, n + 1):
            for subset in combinations(range(n), k):
                ok = fits(forced[name][:, list(subset)].any(1))
                count = len({sample.windows[i] for i in subset})
                most = np.maximum(most, ok * count)
        out[name] = dict(gained=int(most[0]), chance=at_least(most[1:], most[0]))
    a, b = joint.NAMES
    every = forced[b].any(1)
    both = np.zeros(DRAWS + 1, bool)
    for i in range(len(samples[a].cases)):
        both |= fits(every | forced[a][:, i])
    extra = {s: int(every[0, stratum == s].sum()) for s in STRATA}
    out["both_targets"] = dict(possible=bool(both[0]), chance=float(both[1:].mean()))
    out["all_extension_minimum"] = dict(
        added_water=extra,
        within_limits=all(extra[s] <= room[s] for s in STRATA),
        added_distant=int(
            dominates(matrix(samples[b].distant), matrix(samples[b].cases), keys)
            .any(0)
            .sum()
        ),
    )
    return out


def compare(samples: dict[str, Sample], water: Water, room: dict[str, int]) -> Row:
    rng = np.random.default_rng(SEED)
    picks = {n: relabel(samples[n].cases, samples[n].distant, rng) for n in joint.NAMES}
    fitted = fit(water, room)
    totals = [0, *(sum(w.values()) for w in fitted.water)]
    results = {n: outcomes(samples[n], fitted) for n in joint.NAMES}
    choices = {n: selection(samples[n], fitted, totals) for n in joint.NAMES}
    transfer = transfer_chance(samples, fitted, totals, picks)
    a, b = joint.NAMES
    for train, test in ((a, b), (b, a)):
        row = transfer[f"{train}_to_{test}"]
        index = choices[train]["rule"]
        if row["rule"] != index or row["gained"] != results[test][index]["gained"]:
            raise ValueError("Selection differs from the relabelled calculation")
    rules: list[Row] = [
        dict(
            index=i,
            start=RULES[i - 1][0] if i else None,
            measurement=NEW[RULES[i - 1][1]] if i else None,
            active=bool(i) and math.isfinite(fitted.cuts[i - 1]),
            added_water=fitted.water[i - 1] if i else {s: 0 for s in STRATA},
            **{n: results[n][i] for n in joint.NAMES},
        )
        for i in range(len(RULES) + 1)
    ]
    needed = {
        n: math.ceil(0.85 * choices[n]["full"]["denominator"])
        - sum(r.kept() for r in samples[n].rows)
        for n in joint.NAMES
    }
    return dict(
        room=room,
        needed=needed,
        cases={
            n: separation(samples[n].cases, samples[n].distant, picks[n])
            for n in joint.NAMES
        },
        matched={
            n: separation(
                samples[n].matched,
                samples[n].kept_distant,
                relabel(samples[n].matched, samples[n].kept_distant, rng),
            )
            for n in joint.NAMES
        },
        against_water={
            s: {
                f"{n}_{group}": ranks(peaks, water[s], same_pass=False)["share"]
                for n in joint.NAMES
                for group, peaks in (
                    ("cases", samples[n].cases),
                    ("distant", samples[n].distant),
                )
            }
            for s in STRATA
        },
        medians=medians(
            {
                **{f"{n}_cases": samples[n].cases for n in joint.NAMES},
                **{f"{n}_distant": samples[n].distant for n in joint.NAMES},
                **water,
            }
        ),
        rules=rules,
        selection=choices,
        refit={n: refit(water, room, choices[n]["rule"]) for n in joint.NAMES},
        transfer=transfer,
        meets_both=[
            r["index"]
            for r in rules
            if all(r[n]["gained"] >= needed[n] for n in joint.NAMES)
        ],
        bounds={
            k: bound(samples, water, room, picks, keys) for k, keys in FAMILIES.items()
        },
    )
