"""Descriptive HH-only comparison on two separate saved development samples."""

from __future__ import annotations

import math
from collections import Counter
from dataclasses import dataclass
from statistics import median
from typing import Any

from agents import phase9d1 as prior
from agents import phase9d1_misses as missed

Row = dict[str, Any]
PATTERN = "hh_only/hh"
FIVE = ("hh", "hv", "support", "margin", "spread")
FEATURES = (*FIVE, "hv5", "concentration", "background")


@dataclass(frozen=True)
class Observation:
    window: int
    orbit: str
    peak: missed.Peak
    hv5: float
    letter: str = ""

    def value(self, feature: str) -> float:
        if feature == "hv5":
            return self.hv5
        if feature == "concentration":
            return self.peak.hv - self.hv5
        return float(getattr(self.peak, feature))

    def score(self, feature: str) -> float:
        value = self.value(feature)
        return -value if feature == "spread" else value


@dataclass
class Sample:
    forecasts: list[missed.Forecast]
    cases: list[Observation]
    distant: list[Observation]

    def accounting(self) -> Row:
        return dict(
            windows=len(self.forecasts),
            priority=sum(bool(r.near) for r in self.forecasts),
            retained={
                str(k): sum(any(p.kept()[i] for p in r.near) for r in self.forecasts)
                for i, k in enumerate((0, 2, 20))
            },
            distant_row2=sum(
                p.distance > 250 and p.kept()[1]
                for r in self.forecasts
                for p in r.peaks
            ),
        )


def collect(pairs: list[tuple[Row, Row]]) -> Sample:
    """Preserve worksheet order. Exclude in-gate peaks on retained forecasts."""
    sample = Sample([], [], [])
    losses = 0
    for band in missed.SMALL:
        for entry, score in pairs:
            if entry["size_bin"] != band:
                continue
            row = missed.forecast(entry, score)
            window = len(sample.forecasts)
            sample.forecasts.append(row)
            letter = chr(65 + losses) if row.lost else ""
            losses += int(row.lost)
            refs = prior.priority(score["ranking"])
            for p, (_, ref) in zip(row.peaks, refs, strict=True):
                if p.pattern() != PATTERN:
                    continue
                hv5 = ref["contrast_5_db"]
                if not math.isfinite(hv5):
                    raise ValueError("Nonfinite HV contrast")
                if p.distance <= 100 and letter:
                    sample.cases.append(Observation(window, row.orbit, p, hv5, letter))
                elif p.distance > 250:
                    sample.distant.append(Observation(window, row.orbit, p, hv5))
    return sample


def group(peaks: list[Observation]) -> Row:
    counts = Counter(p.orbit for p in peaks)
    return dict(
        peaks=len(peaks),
        windows=len({p.window for p in peaks}),
        passes=len(counts),
        largest_pass=max(counts.values(), default=0),
        four_non_hh=sum(not (set(p.peak.failures(extra=True)) - {"hh"}) for p in peaks),
        full_row20=sum(p.peak.kept()[2] for p in peaks),
    )


def distribution(peaks: list[Observation], feature: str) -> Row | None:
    if not peaks:
        return None
    values = [p.value(feature) for p in peaks]
    return dict(minimum=min(values), median=median(values), maximum=max(values))


def ranks(
    cases: list[Observation],
    distant: list[Observation],
    feature: str,
    *,
    same_pass: bool,
) -> Row:
    """Each eligible pair contributes one comparison. Delete both sides of a pass."""
    pairs = []
    for c in cases:
        for p in distant:
            if same_pass and c.orbit != p.orbit:
                continue
            a, b = c.score(feature), p.score(feature)
            pairs.append((c.orbit, p.orbit, 1 if a > b else 0.5 if a == b else 0))
    orbits = {p.orbit for p in (*cases, *distant)}
    deleted = []
    for orbit in sorted(orbits):
        remaining = [v for a, b, v in pairs if a != orbit and b != orbit]
        if remaining:
            deleted.append(sum(remaining) / len(remaining))
    return dict(
        pairs=len(pairs),
        share=sum(v for _, _, v in pairs) / len(pairs) if pairs else None,
        leave_one_pass_out=[min(deleted), max(deleted)] if deleted else None,
        undefined_deletions=len(orbits) - len(deleted),
    )


def overlap(cases: list[Observation], distant: list[Observation], scope: str) -> Row:
    """Count each comparison peak once, even when it dominates multiple cases."""
    if scope not in ("all", "pass", "window"):
        raise ValueError("Unknown comparison scope")
    n = hh = joint = 0
    for p in distant:
        eligible = [
            c
            for c in cases
            if scope == "all"
            or (scope == "pass" and c.orbit == p.orbit)
            or (scope == "window" and c.window == p.window)
        ]
        if eligible:
            n += 1
            hh += any(p.peak.hh >= c.peak.hh for c in eligible)
            joint += any(all(p.score(k) >= c.score(k) for k in FIVE) for c in eligible)
    return dict(eligible=n, hh_at_least=hh, all_five_at_least=joint)


def compare(sample: Sample) -> Row:
    a, b = sample.cases, sample.distant
    features = {
        k: dict(
            cases=distribution(a, k),
            distant=distribution(b, k),
            pooled=ranks(a, b, k, same_pass=False),
            within_pass=ranks(a, b, k, same_pass=True),
        )
        for k in FEATURES
    }
    return dict(
        accounting=sample.accounting(),
        cases=group(a),
        distant=group(b),
        shared_passes=len({p.orbit for p in a} & {p.orbit for p in b}),
        features=features,
        overlap={s: overlap(a, b, s) for s in ("all", "pass", "window")},
    )


def worksheet(sample: Sample) -> str:
    """Anonymous local measurements, with no identifiers, coordinates or pass labels."""
    lines = [
        "# HH-only matches and comparison peaks",
        "",
        "A, C and G refer to the original local worksheet. Each fraction counts",
        "distant peaks at least as strong as that case among the eligible peaks.",
        "The five checks compare HH and HV contrast, support and margin upward,",
        "and sector spread downward. A dash means no comparison was available.",
        "",
        "| Case | HH | All five | HH on same pass | Five on same pass | "
        "HH in same window | Five in same window |",
        "| --- | ---: | ---: | ---: | ---: | ---: | ---: |",
    ]
    for case in sample.cases:
        cells = [case.letter]
        for scope in ("all", "pass", "window"):
            summary = overlap([case], sample.distant, scope)
            n = summary["eligible"]
            cells.extend(
                f"{summary[k]}/{n}" if n else "—"
                for k in ("hh_at_least", "all_five_at_least")
            )
        lines.append("| " + " | ".join(cells) + " |")
    lines.extend(
        [
            "",
            "## Radar measurements",
            "",
            "Distant peaks are sorted by decreasing HH contrast. All values are in",
            "dB except support, which counts pixels out of nine. Concentration is",
            "HV3 minus HV5. Decisions use unrounded measurements. The last two",
            "columns count failed non-HH checks in the extra HH path and show",
            "whether that path would keep the peak. Distant peaks are unlabelled.",
            "",
            "| Peak | HH3 | HV3 | Support | Margin | Spread | HV5 | "
            "Concentration | Background | Failed non-HH | Row 20 |",
            "| --- | ---: | ---: | ---: | ---: | ---: | "
            "---: | ---: | ---: | ---: | --- |",
        ]
    )
    distant = sorted(sample.distant, key=lambda p: p.peak.hh, reverse=True)
    for i, p in enumerate(sample.cases + distant):
        label = p.letter or f"Distant {i-len(sample.cases)+1}"
        cells = [label] + [
            str(p.peak.support) if k == "support" else f"{p.value(k):.2f}"
            for k in FEATURES
        ]
        cells.extend(
            [
                str(len(set(p.peak.failures(extra=True)) - {"hh"})),
                "yes" if p.peak.kept()[2] else "no",
            ]
        )
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines) + "\n"
