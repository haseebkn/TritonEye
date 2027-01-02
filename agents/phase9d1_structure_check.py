"""Follow-up on the selected structure rule. Written after seeing it selected.

The rule adds weak HH-only peaks where HH fine texture is below a cutoff set by
the NL windows. It can meet the NL limits by staying switched off there. This
check fixes its reading before running:

1. Map fine texture every 200 m. Water below the cutoff is where the rule is on.
2. In each NL stratum, count margin row 2 and added peaks only in that water and
   apply the registered limit to that area. Even zero peaks need 40.9 km2 to
   meet 0.1 per km2 at this confidence. With less, the workload is untested.
3. In New England count distant peaks before and after the rule. Core area
   includes any land, so the density is a lower bound.
4. Tighten the cutoff slightly and recount matches.

The rule supports an independent test only if every NL stratum passes step 2.
"""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from agents import phase8f_sources as sources
from agents import phase8gb, phase9b, phase9d, phase75
from agents import phase9d1 as prior
from agents import phase9d1_joint as joint
from agents import phase9d1_joint_run as base
from agents import phase9d1_margin as margin
from agents import phase9d1_run as source
from agents import phase9d1_structure as study
from agents import phase9d1_structure_run as run
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.phase9b_counts import ALPHA, TARGET, limit
from agents.phase9b_inventory import ROOT as NL_ROOT
from agents.phase9b_sample import STRATA
from agents.phase9d1_misses import SMALL, Peak
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_structure_check.json"
STRUCTURE = "9c08595c2e63a6b95ac2c7587b3af21f5d0448c8f478242185e2b538f277e41e"
FINE = study.NEW.index("fine_hh")
STEP = 20
GRID = range(30, 482, STEP)
CORE_KM2 = (452 * 10) ** 2 / 1e6
MINIMUM_KM2 = -math.log(ALPHA) / TARGET
TIGHTER = (0.0, 0.02, 0.05, 0.1)


def binding() -> Row:
    return dict(
        schema="phase9d1.structure.check.v1",
        structure_sha256=STRUCTURE,
        code_sha256_lf=phase9b._hash(Path(__file__)),
        after_selection=True,
        development_only=True,
        automatic_promotion=False,
        labels_admitted=0,
        measurements_opened=0,
        precision=None,
        recall=None,
        false_alarms_per_water_km2=None,
    )


def texture(image: Array) -> Array:
    """HH fine texture at each grid point, indexed by row then column."""
    power = 10 ** (image[0].astype(float) / 10)
    return np.array(
        [
            [
                study._halfwidth(power[y - 30 : y + 31, x - 30 : x + 31][phase75.RING])
                for x in GRID
            ]
            for y in GRID
        ]
    )


def on_water(entry: Row, land: STRtree) -> Array:
    folder = sources.folder(NL_ROOT, sources.candidate(entry["product"]))
    xml = read_metadata(folder / "annotation/iw-hh.xml")
    left, top = entry["window"][:2]
    return np.array(
        [
            [
                not land.query(
                    Point(locate(xml, top + y, left + x)), predicate="within"
                ).size
                for x in GRID
            ]
            for y in GRID
        ]
    )


def verdict(peaks: int, area: float) -> Row:
    upper = limit(peaks, area) if area else math.inf
    return dict(
        peaks=peaks,
        water_km2=area,
        upper_per_km2=upper if math.isfinite(upper) else None,
        within_limit=upper <= TARGET,
        testable=area >= MINIMUM_KM2,
    )


def nl(maps: list[Array], pairs: Any, rows: list[Row], rule: Any, area: Row) -> Row:
    """Count kept and added water peaks only where the rule is switched on."""
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    start, cut = rule
    kept, added, total = ({s: 0 for s in STRATA} for _ in range(3))
    on: Row = {s: [] for s in STRATA}
    for (entry, score), new, grid in zip(pairs, rows, maps, strict=True):
        s = entry["stratum"]
        water = on_water(entry, land)
        on[s].append((int((water & (grid < cut)).sum()), int(water.sum())))
        points = source.water_points(entry, score, land, projected)
        refs = prior.priority(score["ranking"])
        ranked = margin.ranked_peaks(score["ranking"])
        for (a, b), (xy, original), values in zip(
            refs, ranked, new["new"], strict=True
        ):
            if xy not in points:
                continue
            total[s] += 1
            peak = Peak(
                math.inf,
                a["reason"],
                a["hh_contrast_3_db"],
                b["contrast_3_db"],
                b["support"],
                b["sector_spread_db"],
                b["hv_margin_db"],
                b["hv_background_db"],
            )
            if values[FINE] < cut:
                kept[s] += margin.GRID[2].keep(original)
                added[s] += joint.GRID[start].adds(peak)
    out: Row = {}
    for s in STRATA:
        a, b = (sum(v[i] for v in on[s]) for i in (0, 1))
        out[s] = dict(
            share_of_water=a / b,
            windows=len(on[s]),
            windows_mostly_on=sum(2 * i >= j for i, j in on[s]),
            priority_peaks=total[s],
            row2_peaks=kept[s],
            added_peaks=added[s],
            **verdict(kept[s] + added[s], area[s] * a / b),
        )
    return out


def new_england(sample: study.Sample, maps: list[Array], rule: Any) -> Row:
    start, cut = rule
    windows = len(sample.rows)
    if windows != len(maps):
        raise ValueError("Changed small-vessel windows")
    accept = [
        p
        for p in sample.distant
        if joint.GRID[start].adds(p.peak) and -p.scores[FINE] < cut
    ]
    loose = [p for p in sample.distant if joint.GRID[start].adds(p.peak)]
    near = [p for p in sample.cases if joint.GRID[start].adds(p.peak)]
    case_passes = {p.orbit for p in sample.cases}
    share = float(np.mean([(m < cut).mean() for m in maps]))
    core = windows * CORE_KM2
    before, after = len(sample.kept_distant), len(sample.kept_distant) + len(accept)
    return dict(
        windows=windows,
        share_of_core=share,
        windows_mostly_on=sum(bool((m < cut).mean() >= 0.5) for m in maps),
        distant_before=before,
        distant_after=after,
        upper_before=limit(before, core),
        upper_after=limit(after, core),
        start_distant=len(loose),
        start_distant_case_passes=sum(p.orbit in case_passes for p in loose),
        kept_distant_case_passes=sum(p.orbit in case_passes for p in accept),
        matches_when_tighter={
            f"{d:.2f}": len({p.window for p in near if -p.scores[FINE] < cut - d})
            for d in TIGHTER
        },
    )


def replay() -> Row:
    report = run.verify()
    if digest(report) != STRUCTURE:
        raise ValueError("Changed structure report")
    index = report["selection"]["earlier"]["rule"]
    chosen = report["rules"][index]
    if chosen["measurement"] != "fine_hh" or index != (
        report["selection"]["extension"]["rule"]
    ):
        raise ValueError("Unexpected selection")
    measured = phase9d._load(run.PRIVATE)
    if digest(measured) != report["measurements"]["sha256"]:
        raise ValueError("Changed measurements")
    pairs = run.saved()
    samples = run.samples(pairs, measured)
    rows = measured["windows"]["workload"]
    fitted = study.fit(run.workload(pairs["workload"], rows), report["room"])
    # Scores are negated for texture, so the exclusive bound flips sign.
    rule = (chosen["start"], -fitted.cuts[index - 1])
    bands = {n: [e["size_bin"] for e, _ in pairs[n]] for n in ("earlier", "extension")}
    maps: dict[str, list[Array]] = {k: [] for k in run.WINDOWS}
    seen = dict.fromkeys(run.WINDOWS, 0)
    for name, _, image in run.images(pairs):
        i = seen[name]
        seen[name] += 1
        if name == "workload" or bands[name][i] in SMALL:
            maps[name].append(texture(image))
    area = phase9d._load(base.PUBLIC)["report"]["water_km2"]
    water = nl(maps["workload"], pairs["workload"], rows, rule, area)
    return dict(
        binding=binding(),
        rule=index,
        minimum_testable_km2=MINIMUM_KM2,
        nl=water,
        supports_independent_test=all(r["within_limit"] for r in water.values()),
        **{n: new_england(samples[n], maps[n], rule) for n in joint.NAMES},
    )


def validate(report: Row) -> None:
    main = run.verify()
    rule = main["rules"][report["rule"]]
    if report["binding"] != binding() or digest(main) != STRUCTURE:
        raise ValueError("Changed scope")
    for s, row in report["nl"].items():
        check = verdict(row["row2_peaks"] + row["added_peaks"], row["water_km2"])
        if row["added_peaks"] != rule["added_water"][s] or any(
            row[k] != v for k, v in check.items() if k != "upper_per_km2"
        ):
            raise ValueError("Inconsistent NL result")
    if report["supports_independent_test"] != all(
        r["within_limit"] for r in report["nl"].values()
    ):
        raise ValueError("Changed reading")
    for n in joint.NAMES:
        r = report[n]
        if (
            r["distant_after"] - r["distant_before"] != rule[n]["added_distant"]
            or r["matches_when_tighter"]["0.00"] != rule[n]["gained"]
            or r["distant_before"] != main["matched"][n]["others"]
        ):
            raise ValueError("Inconsistent New England result")


def verify(*, local: bool = False) -> Row:
    payload = phase9d._load(PUBLIC)
    report: Row = payload["report"]
    if digest(report) != payload["report_sha256"]:
        raise ValueError("Changed check")
    validate(report)
    if local and digest(replay()) != digest(report):
        raise ValueError("Offline check differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    for name in ("record", "verify", "local"):
        modes.add_argument(f"--{name}", action="store_true")
    args = parser.parse_args()
    if args.record:
        report = replay()
        validate(report)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("Check SHA-256", digest(report))
    print("Smallest testable area", round(report["minimum_testable_km2"], 1), "km2")
    for s, row in report["nl"].items():
        print(s, row)
    for n in joint.NAMES:
        print(n, report[n])
    print("Supports an independent test:", report["supports_independent_test"])


if __name__ == "__main__":
    main()
