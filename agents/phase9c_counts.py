"""Paired, per-forecast retention. No inference from the supplementary groups."""

from __future__ import annotations

import math
from collections import Counter
from fractions import Fraction
from typing import Any

from agents import phase8f_score as score
from agents import phase9a

Row = dict[str, Any]


def compare(peaks: list[Row], target: tuple[float, float]) -> Row:
    for p in peaks:
        hh = p["hh_contrast_3_db"]
        if not math.isfinite(hh) or p["strict"] is not (
            p["reason"] == "dual" and hh > phase9a.HH_CUTOFF_DB
        ):
            raise ValueError("Strict rule drift")
    full = score.window(peaks, target)
    subset = score.window([p for p in peaks if p["strict"]], target)
    loss = None
    if full["ranked"]["within"]["100"] and not subset["ranked"]["within"]["100"]:
        dual = any(
            p["reason"] == "dual" and math.dist(p["xy"], target) * score.PIXEL_M <= 100
            for p in peaks
        )
        loss = "contrast" if dual else "dual_trigger"
    return dict(
        raw=full["detector"]["within"],
        priority=full["ranked"]["within"],
        strict=subset["ranked"]["within"],
        loss=loss,
        strict_chance=subset["chance"],
    )


def _tally(cases: list[Row], radius: str) -> Row:
    def values(key: str) -> list[int]:
        return [r["result"][key][radius] for r in cases]

    hits = {k: sum(v > 0 for v in values(k)) for k in ("raw", "priority", "strict")}
    if any(
        not a >= b >= c >= 0
        for a, b, c in zip(
            values("raw"), values("priority"), values("strict"), strict=True
        )
    ):
        raise ValueError("Non-nested hits")
    return dict(
        **hits,
        retention=hits["strict"] / hits["priority"] if hits["priority"] else None,
        ambiguous={k: sum(v > 1 for v in values(k)) for k in hits},
    )


def summary(rows: list[Row], *, primary: bool = False) -> Row:
    valid = [r for r in rows if r["failure"] is None]
    counts = {d: _tally(valid, d) for d in ("50", "100", "150", "250")}
    hits = counts["100"]
    n, k = hits["priority"], hits["strict"]
    losses = Counter(r["result"]["loss"] for r in valid if r["result"]["loss"])
    if sum(losses.values()) != n - k or set(losses) - {"dual_trigger", "contrast"}:
        raise ValueError("Unaccounted loss")
    ships = {r["ship"] for r in valid}
    listed = {r["ship"] for r in valid if r["result"]["priority"]["100"]}
    out: Row = dict(
        planned=len(rows),
        scored=len(valid),
        unique_tracks=len(ships),
        distinct_orbits=len({r["orbit"] for r in valid}),
        distinct_voyages=len({r["voyage"] for r in valid if r.get("voyage")}),
        failures=dict(Counter(r["failure"] for r in rows if r["failure"])),
        reference_tracks=len(listed),
        by_radius_m=counts,
        priority_misses=len(valid) - n,
        strict_misses=len(valid) - k,
        losses=dict(losses),
    )
    if primary:
        leave = [
            _tally([r for r in valid if r["ship"] != h], "100")["retention"]
            for h in sorted(ships)
        ]
        p = score.chance_tail(
            (Fraction(*r["result"]["strict_chance"]) for r in valid), k
        )
        bound = score.lower_bound(n, k) if n else None
        minimum = min(leave) if leave and None not in leave else None
        outcome = "inconclusive"
        if n >= 25 and len(listed) >= 5:
            passed = bool(
                bound is not None
                and bound >= 0.75
                and minimum is not None
                and minimum >= 0.75
                and p <= score.ALPHA
            )
            outcome = "met" if passed else "not_met"
        out.update(
            lower_95_independent=bound,
            minimum_leave_one_ship_out=minimum,
            strict_chance_tail_independent=float(p) if valid else None,
            decision=outcome,
        )
    return out


def aggregate(cases: list[Row]) -> Row:
    gps = [c for c in cases if c["group"] == "gps"]
    near = [c for c in cases if c["group"] == "near_prior"]
    ais = [c for c in cases if c["group"] == "ais"]
    bins = {
        k: [c for c in ais if c["size"] == k] for k in ("under25", "25to49", "50plus")
    }
    if len(gps) + len(near) + sum(map(len, bins.values())) != len(cases):
        raise ValueError("Unregistered group")
    return dict(
        gps=summary(gps, primary=True),
        near_prior=summary(near),
        ais=summary(ais),
        ais_reported_length={k: summary(v) for k, v in bins.items()},
    )
