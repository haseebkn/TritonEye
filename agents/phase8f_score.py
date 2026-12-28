"""Automatic Phase 8F scoring. Known ship positions only, no image reviewer.

Nothing here reads files. A candidate near the ship is consistent with it and
proves no identity. Candidates elsewhere are unverified, not false alarms.
"""

import math
from collections import Counter, defaultdict
from collections.abc import Iterable
from fractions import Fraction
from typing import Any

import numpy as np

Row = dict[str, Any]
Point = tuple[float, float]
PIXEL_M = 10
LOW, HIGH = 30, 481  # Scored support, inclusive, as in the frozen detector.
RULES: Row = {
    "reference": "Phase 7.5: detector candidates not marked defer",
    "gate_m": 100,
    "descriptive_radii_m": [50, 150, 250],
    "ship_zone_m": 500,
    "alpha": "1/20",
    "minimum_rate": "3/4",
    "minimum_passes": 25,
    "minimum_ships": 5,
    "listed": "at least one 7.5 candidate within the gate, inclusive",
    "ambiguous": "more than one 7.5 candidate within the gate, still listed",
    "bound": "one-sided 95% exact binomial lower bound, passes as independent",
    "chance": (
        "share of positions over 500 m from the ship, with the whole gate inside "
        "the scored support, that have a 7.5 candidate within the gate. Exact "
        "Poisson-binomial upper tail over scored passes"
    ),
    "leave_one_ship_out": "listed share at least the minimum rate each time",
    "technical_failure": "reported, not replaced, not scored",
    "strata": {"near_shore_m": 4000, "under_way_m_s": 1.0},
    "automatic_promotion": False,
}
ALPHA = Fraction(RULES["alpha"])
MINIMUM = Fraction(RULES["minimum_rate"])


def window(rows: list[Row], target: Point) -> Row:
    """Compare one ranked window with the forecast ship position."""
    gate = RULES["gate_m"] / PIXEL_M
    zone = RULES["ship_zone_m"] / PIXEL_M
    peaks = {
        "detector": [tuple(r["xy"]) for r in rows],
        "ranked": [tuple(r["xy"]) for r in rows if r["reason"] != "defer"],
    }
    if (
        len(set(peaks["detector"])) != len(rows)
        or any(not LOW <= v <= HIGH for xy in peaks["detector"] for v in xy)
        or not all(LOW + zone <= v <= HIGH - zone for v in target)
    ):
        raise ValueError("Invalid candidates or ship outside the scored support")
    y, x = np.mgrid[LOW : HIGH + 1, LOW : HIGH + 1]
    away = np.hypot(x - target[0], y - target[1]) > zone
    inner = (np.minimum(x, y) >= LOW + gate) & (np.maximum(x, y) <= HIGH - gate) & away
    covered = np.zeros(x.shape, bool)
    for a, b in peaks["ranked"]:
        # Only pixels inside the gate's bounding square can be covered.
        near = tuple(
            slice(max(0, int(v - LOW - gate)), int(v - LOW + gate) + 1) for v in (b, a)
        )
        covered[near] |= (x[near] - a) ** 2 + (y[near] - b) ** 2 <= gate**2
    out: Row = {
        "chance": [int((covered & inner).sum()), int(inner.sum())],
        "away_km2": float(away.sum()) * PIXEL_M**2 / 1e6,
    }
    for mode, points in peaks.items():
        metres = sorted(math.dist(p, target) * PIXEL_M for p in points)
        out[mode] = {
            "candidates": len(metres),
            "away": sum(d > RULES["ship_zone_m"] for d in metres),
            "nearest_m": round(metres[0], 1) if metres else None,
            "within": {
                str(r): sum(d <= r for d in metres)
                for r in sorted([RULES["gate_m"], *RULES["descriptive_radii_m"]])
            },
        }
    return out


def at_least(n: int, k: int, p: Fraction) -> Fraction:
    """Exact P(X >= k) for a binomial count."""
    return sum(
        (math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1)),
        Fraction(0),
    )


def lower_bound(n: int, k: int) -> float:
    """Clopper-Pearson one-sided bound, rounded down to four decimals."""
    if not 0 <= k <= n or n < 1:
        raise ValueError("Invalid counts")
    steps = 10_000
    low, high = 0, steps
    while high - low > 1:
        mid = (low + high) // 2
        if at_least(n, k, Fraction(mid, steps)) <= ALPHA:
            low = mid
        else:
            high = mid
    return low / steps


def chance_tail(shares: Iterable[Fraction], k: int) -> Fraction:
    """Exact P(at least k) for independent passes with different chances."""
    mass = [Fraction(1)]
    for p in shares:
        if not 0 <= p <= 1:
            raise ValueError("Invalid chance share")
        mass = [
            (mass[i] if i < len(mass) else 0) * (1 - p) + (mass[i - 1] * p if i else 0)
            for i in range(len(mass) + 1)
        ]
    return sum(mass[k:], Fraction(0))


def _listed(case: Row, mode: str = "ranked") -> bool:
    count: int = case["result"][mode]["within"][str(RULES["gate_m"])]
    return count > 0


def _tally(cases: list[Row]) -> Row:
    return {
        "scored": len(cases),
        "listed": sum(map(_listed, cases)),
        "detected": sum(_listed(c, "detector") for c in cases),
    }


def _group(cases: list[Row], *keys: str) -> list[Row]:
    groups: dict[tuple[Any, ...], list[Row]] = defaultdict(list)
    for c in cases:
        groups[tuple(c[k] for k in keys)].append(c)
    return [
        dict(zip(keys, key, strict=True)) | _tally(rows)
        for key, rows in sorted(groups.items())
    ]


def summarize(cases: list[Row]) -> Row:
    """Apply the frozen decision rule. A case without a result failed technically."""
    if len({c["product"] for c in cases}) != len(cases) or not cases:
        raise ValueError("Missing or repeated pass")
    scored = [c for c in cases if c["result"] is not None]
    ships = sorted({c["ship"] for c in scored})
    n, k = len(scored), sum(map(_listed, scored))
    enough = n >= RULES["minimum_passes"] and len(ships) >= RULES["minimum_ships"]
    report: Row = {
        "schema": "phase8f.summary.v1",
        "passes": len(cases),
        "technical_failures": len(cases) - n,
        "ships": len(ships),
        "voyages": len({(c["ship"], c["voyage"]) for c in scored}),
        "automatic_promotion": False,
        "labels_admitted": 0,
    }
    if not scored:
        return report | {"decision": "inconclusive"}
    shares = [Fraction(*c["result"]["chance"]) for c in scored]
    tail = chance_tail(shares, k)
    left_out = {}
    for ship in ships:
        rest = [c for c in scored if c["ship"] != ship]
        left_out[ship] = Fraction(sum(map(_listed, rest)), len(rest)) if rest else None
    tests = {
        "lower_bound": at_least(n, k, MINIMUM) <= ALPHA,
        "chance": tail <= ALPHA,
        "leave_one_ship_out": all(
            v is not None and v >= MINIMUM for v in left_out.values()
        ),
    }
    limits = RULES["strata"]
    marked = [
        c
        | {
            "near_shore": c["shore_m"] < limits["near_shore_m"],
            "under_way": c["speed_m_s"] >= limits["under_way_m_s"],
        }
        for c in scored
    ]
    area = sum(c["result"]["away_km2"] for c in scored)
    away = Counter(
        {m: sum(c["result"][m]["away"] for c in scored) for m in ("detector", "ranked")}
    )
    decision = "supported" if all(tests.values()) else "not_supported"
    return report | {
        "decision": decision if enough else "inconclusive",
        "enough_data": enough,
        "tests": tests,
        **_tally(scored),
        "listed_share": round(k / n, 4),
        "lower_bound_95": lower_bound(n, k),
        "chance_expected": round(float(sum(shares)), 4),
        "chance_p": float(f"{float(tail):.3g}"),
        "leave_one_ship_out": {
            s: None if v is None else round(float(v), 4) for s, v in left_out.items()
        },
        "ambiguous": sum(
            c["result"]["ranked"]["within"][str(RULES["gate_m"])] > 1 for c in scored
        ),
        "dropped_by_ranking": sum(
            _listed(c, "detector") and not _listed(c) for c in scored
        ),
        "listed_by_radius_m": {
            r: sum(c["result"]["ranked"]["within"][r] > 0 for c in scored)
            for r in scored[0]["result"]["ranked"]["within"]
        },
        "away_km2": round(area, 2),
        "away_candidates_per_100_km2": {
            m: round(100 * v / area, 2) for m, v in away.items()
        },
        "by_ship": _group(scored, "ship"),
        "by_voyage": _group(scored, "ship", "voyage"),
        **{
            f"by_{name}": _group(marked, name)
            for name in ("ice", "near_shore", "under_way", "ship_in_v7_v8", "pass")
        },
    }
