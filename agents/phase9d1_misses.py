"""Explain the fixed Phase 9D.1 decisions, keeping every competing peak separate."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from statistics import median
from typing import Any

from agents import phase9a
from agents import phase9d1 as prior
from agents import phase9d1_margin as margin
from agents.phase8f_score import PIXEL_M
from agents.phase9d_ais import SIZE_BINS

Row = dict[str, Any]
SMALL = SIZE_BINS[:2]
RADII = (50, 100, 150, 250)


@dataclass(frozen=True)
class Peak:
    distance: float
    trigger: str
    hh: float
    hv: float
    support: int
    spread: float
    margin: float
    background: float

    def failures(self, *, extra: bool = False) -> dict[str, float]:
        """Return the unmet gates and their deficits for this peak alone.

        The strict HH comparison excludes equality. A zero gap there is
        still a failure. All the other numeric boundaries include equality.
        """
        if self.trigger == "dual":
            gap = phase9a.HH_CUTOFF_DB - self.hh
            return {"hh": gap} if gap >= 0 else {}
        if self.trigger == "hh_only":
            hh, hv, spread, signal = (8, 2, 1, -3) if extra else (10, 0, 2, None)
        elif self.trigger in prior.HV:
            hh, hv, spread, signal = 3, 5, 1, 2
        else:
            raise ValueError("Unknown priority trigger")
        gaps = {"hh": hh - self.hh, "hv": hv - self.hv, "spread": self.spread - spread}
        if signal is not None:
            gaps.update(support=3 - self.support, margin=signal - self.margin)
        return {k: v for k, v in gaps.items() if v > 0}

    def kept(self) -> tuple[bool, bool, bool]:
        """Membership in rows 0, 2, 20, including the union with prior paths."""
        candidate = not self.failures()
        old = candidate and self.trigger not in prior.HV
        both = candidate or (
            self.trigger == "hh_only" and not self.failures(extra=True)
        )
        return old, candidate, both

    def pattern(self) -> str:
        return self.trigger + "/" + "+".join(self.failures())


@dataclass(frozen=True)
class Forecast:
    orbit: str
    band: str
    raw: int
    peaks: list[Peak]

    @property
    def near(self) -> list[Peak]:
        return [p for p in self.peaks if p.distance <= 100]

    def kept(self, radius: int = 100) -> bool:
        return any(p.distance <= radius and p.kept()[1] for p in self.peaks)

    @property
    def lost(self) -> bool:
        return bool(self.near) and not self.kept()


def forecast(entry: Row, score: Row) -> Forecast:
    ranked = score["ranking"]
    x, y = entry["forecast"]["target"]
    left, top = entry["window"][:2]
    target = (x - left, y - top)
    pairs = prior.priority(ranked)
    grid = margin.ranked_peaks(ranked)
    peaks = []
    for (a, b), (xy, original) in zip(pairs, grid, strict=True):
        peak = Peak(
            math.dist(xy, target) * PIXEL_M,
            a["reason"],
            a["hh_contrast_3_db"],
            b["contrast_3_db"],
            b["support"],
            b["sector_spread_db"],
            b["hv_margin_db"],
            b["hv_background_db"],
        )
        if (
            not math.isfinite(peak.background)
            or tuple(a["xy"]) != xy
            or peak.kept() != tuple(margin.GRID[i].keep(original) for i in (0, 2, 20))
        ):
            raise ValueError("Diagnostic gates differ from frozen decisions")
        peaks.append(peak)
    raw = [math.dist(r["xy"], target) * PIXEL_M for r in ranked["rows"]]
    for radius in RADII:
        if (
            sum(d <= radius for d in raw) != score["result"]["raw"][str(radius)]
            or sum(p.distance <= radius for p in peaks)
            != score["result"]["priority"][str(radius)]
        ):
            raise ValueError("Saved proximity counts changed")
    return Forecast(
        entry["orbit"], entry["size_bin"], sum(d <= 100 for d in raw), peaks
    )


def profile(rows: list[Forecast]) -> Row:
    """Use one first-ranked in-gate priority peak per forecast for background."""
    passes = Counter(r.orbit for r in rows)
    return dict(
        matches=len(rows),
        passes=len(passes),
        largest_pass=max(passes.values(), default=0),
        multiple_peaks=sum(len(r.near) > 1 for r in rows),
        priority_within_50m=sum(any(p.distance <= 50 for p in r.near) for r in rows),
        row2_by_radius_m={str(d): sum(r.kept(d) for r in rows) for d in RADII},
        median_background_db=(
            round(median(r.near[0].background for r in rows), 2) if rows else None
        ),
    )


def summary(rows: list[Forecast]) -> Row:
    lost = [r for r in rows if r.lost]
    kept = [r for r in rows if r.kept()]
    failures = [p for r in lost for p in r.near]
    return dict(
        forecasts=len(rows),
        retained=profile(kept),
        lost=profile(lost),
        no_raw=sum(r.raw == 0 for r in rows),
        deferred_only=sum(r.raw > 0 and not r.near for r in rows),
        lost_peaks=len(failures),
        patterns=dict(Counter(p.pattern() for p in failures)),
        failed_gates=dict(Counter(k for p in failures for k in p.failures())),
        one_gate_forecasts=sum(
            any(len(p.failures()) == 1 for p in r.near) for r in lost
        ),
        diagnostic_hh_failures=dict(
            Counter(
                "+".join(p.failures(extra=True)) or "kept"
                for p in failures
                if p.trigger == "hh_only"
            )
        ),
    )


def workload(rows: list[Forecast]) -> Row:
    """Exact trigger and row 2 failure set, once per distant priority peak."""
    patterns = {p.pattern() for r in rows if r.lost for p in r.near}
    away = [(i, p) for i, r in enumerate(rows) for p in r.peaks if p.distance > 250]
    dropped = [(i, p.pattern()) for i, p in away if not p.kept()[1]]
    same = [(i, key) for i, key in dropped if key in patterns]
    counts = Counter(key for _, key in same)
    return dict(
        priority_peaks=len(away),
        excluded_by_row2=len(dropped),
        same_pattern=len(same),
        windows=len({i for i, _ in same}),
        passes=len({rows[i].orbit for i, _ in same}),
        patterns={k: counts[k] for k in sorted(patterns)},
    )


def worksheet(rows: list[Forecast]) -> str:
    """Anonymous local records in band order. No orbit, token or location."""

    def gaps(values: dict[str, float]) -> str:
        return ", ".join(f"{k} {v:.2f}" for k, v in values.items()) or "kept"

    lines = [
        "# Local review of seven lost priority matches",
        "",
        "Each letter represents one forecast. Subsequent peaks for the same",
        "forecast share its letter. Contrasts use 3 × 3 means. Signal values",
        "and deficits are in dB except support, which counts pixels out of nine.",
        "Values are rounded after the decision. Spread has an upper limit.",
        "The last column checks only the additional HH path of row 20.",
        "",
    ]
    index = 0
    for band, title in zip(SMALL, ("5–14 m", "15–24 m"), strict=True):
        lines.extend(
            [
                f"## {title}",
                "",
                "| Case | Offset (m) | Trigger | HH | HV | Support | Spread | "
                "HV margin | Row 2 shortfalls | Extra HH shortfalls |",
                "| --- | ---: | --- | ---: | ---: | ---: | ---: | ---: | --- | --- |",
            ]
        )
        for r in rows:
            if r.band != band or not r.lost:
                continue
            for p in r.near:
                extra = gaps(p.failures(extra=True)) if p.trigger == "hh_only" else "—"
                lines.append(
                    f"| {chr(65+index)} | {p.distance:.1f} | {p.trigger} | "
                    f"{p.hh:.2f} | {p.hv:.2f} | {p.support} | {p.spread:.2f} | "
                    f"{p.margin:.2f} | {gaps(p.failures())} | {extra} |"
                )
            index += 1
        lines.append("")
    return "\n".join(lines)
