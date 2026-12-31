"""Frozen rule 50 on the 117 already-opened Phase 7 water-sampled windows."""

from __future__ import annotations

import argparse
import math
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from agents import phase7, phase7_v4, phase8gb, phase9a, phase9b, phase9d, phase75
from agents import phase8gb_screen as screen
from agents import phase9a_replay as archive
from agents import phase9d1 as prior
from agents import phase9d1_hh_run as previous
from agents import phase9d1_margin as margin
from agents import phase9d1_rule50 as frozen
from agents import phase9d1_structure_check as check
from agents.artifacts import digest
from agents.baseline_statistics import dependence_blocks
from agents.hh_hv_shoreline import locate
from agents.navigation_water import _LAND_SHA, _PRJ_SHA
from agents.phase9b_counts import ALPHA, TARGET, limit
from agents.phase9d1_misses import Peak
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_rule50.json"
FREEZE = "d1066231c3d0aa4da00bacedacc58f6aa527d598a33d2d2dcb43c4312c894be8"
GROUPS = dict(avalon_summer=56, avalon_winter=28, labrador_summer=33)
ZONES = ("nearshore", "coastal", "offshore")
COUNTS = (
    "water_points",
    "smooth_points",
    "raw",
    "priority",
    "baseline",
    "eligible",
    "added",
    "smooth_priority",
    "smooth_baseline",
)


def binding() -> Row:
    if digest(frozen.verify()) != FREEZE:
        raise ValueError("Different rule or cohort")
    return dict(
        schema="phase9d1.rule50.workload.v1",
        freeze_sha256=FREEZE,
        runner_sha256_lf=phase9b._hash(Path(__file__)),
        reference="phase75",
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        thresholds_changed=False,
        new_imagery=0,
        labels_admitted=0,
        precision=None,
        recall=None,
        false_alarms_per_water_km2=None,
        land_sha256=_LAND_SHA,
        projection_sha256=_PRJ_SHA,
        grid_step_px=check.STEP,
        alpha=ALPHA,
        target_per_km2=TARGET,
    )


def scope() -> list[tuple[Row, Path, Row]]:
    analysis = phase7.phase5._checked(phase7.OUT / "analysis.json", phase7_v4.ANALYSIS)
    sources = {
        r["file_sha256"]: r for r in analysis["rows"] if r["setting"] == "water_sampled"
    }
    records = [
        (r, path, sources[r["file_sha256"]])
        for r, path in phase7.records()
        if r["file_sha256"] in sources
    ]
    if (
        len(sources) != 117
        or digest(sorted(r["file_sha256"] for r, _, _ in records)) != frozen.ROSTER
        or any(
            r["window"][2:] != [512, 512]
            or r["site"] != s["site"]
            or r["group"] != s["group"]
            or r["season"] != s["season"]
            for r, _, s in records
        )
    ):
        raise ValueError("Roster drift")
    for (a, _, _), (b, _, _) in combinations(records, 2):
        if a["group"] == b["group"] and all(
            abs(x - y) < 512
            for x, y in zip(a["window"][:2], b["window"][:2], strict=True)
        ):
            raise ValueError("Overlap within a pass")
    return records


def load_annotations() -> dict[str, bytes]:
    xml = {}
    for key, meta in phase7.collect.plan()["sources"].items():
        root = (
            phase7.hh.repeats.OUTPUT
            if key in phase7.hh.repeats.SITES
            else phase7.hh.fresh.OUTPUT
        )
        name = "annotation/iw-hh.xml"
        xml[key] = phase7.load(root / key / name, meta["source_sha256"][name])
    return xml


def exposure(
    entry: Row, image: Array, xml: bytes, land: STRtree, projected: STRtree
) -> Row:
    window = entry["window"]
    left, top = window[:2]
    outer = phase8gb._grid_polygon(xml, window, 0)
    core = phase8gb._grid_polygon(xml, window, 30)
    _, m2 = phase8gb._water(outer, core, land)
    distance = screen._distance(
        projected, screen._point(*locate(xml, top + 256, left + 256))
    )
    if not 0 <= distance < math.inf:
        raise ValueError("Invalid shore distance")
    zone = ZONES[0] if distance <= 500 else ZONES[1] if distance <= 4000 else ZONES[2]
    # If no polygon even intersects the core envelope, every grid point is water.
    water = np.ones((len(check.GRID), len(check.GRID)), dtype=bool)
    if land.query(core).size:
        for iy, y in enumerate(check.GRID):
            for ix, x in enumerate(check.GRID):
                water[iy, ix] = not land.query(
                    Point(locate(xml, top + y, left + x)), predicate="within"
                ).size
    rough = check.texture(image)
    if not np.isfinite(rough).all() or not water.any():
        raise ValueError("Invalid water texture map")
    a, b = int(((rough < frozen.CUT) & water).sum()), int(water.sum())
    region = "labrador" if entry["site"] in phase7.hh._LABRADOR else "avalon"
    return dict(
        acquisition_group=entry["group"],
        geographic_group=entry["site"],
        region=region,
        group=region + "_" + entry["season"],
        zone=zone,
        water_points=b,
        smooth_points=a,
        area=m2 / 1e6,
        smooth_area=m2 / 1e6 * (a / b),
    )


def count(image: Array, ranking: Row) -> Row:
    """Apply both frozen gates at the original peak in Phase 7.5 order."""
    power = 10 ** (image[0].astype(float) / 10)
    refs = prior.priority(ranking)
    baseline = eligible = added = smooth_priority = smooth_baseline = 0
    for (a, b), (xy, original) in zip(refs, margin.ranked_peaks(ranking), strict=True):
        p = Peak(
            math.inf,
            a["reason"],
            a["hh_contrast_3_db"],
            b["contrast_3_db"],
            b["support"],
            b["sector_spread_db"],
            b["hv_margin_db"],
            b["hv_background_db"],
        )
        base = margin.GRID[2].keep(original)
        gate = frozen.START.adds(p)
        fine = frozen.texture(power, *xy)
        on = frozen.smooth(fine)
        keep = frozen.keep(p, fine)
        if (
            tuple(a["xy"]) != xy
            or base != p.kept()[1]
            or (base and gate)
            or keep != (base or (gate and on))
        ):
            raise ValueError("Companion decision mismatch")
        baseline += int(base)
        eligible += int(gate)
        added += int(keep and not base)
        smooth_priority += int(on)
        smooth_baseline += int(on and base)
    return dict(
        raw=len(ranking["rows"]),
        priority=len(refs),
        baseline=baseline,
        eligible=eligible,
        added=added,
        smooth_priority=smooth_priority,
        smooth_baseline=smooth_baseline,
    )


def measure() -> list[Row]:
    entries = scope()
    xml = load_annotations()
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    rows = []
    for e, folder, _ in entries:
        rows.append(
            exposure(e, phase7.image(e, folder), xml[e["source"]], land, projected)
        )
    print("Measured water and smooth area first for", len(rows), "windows", flush=True)
    reference = phase7.phase5._checked(phase75.OUT / "ranking.json", archive.REFERENCE)
    receipt = phase9d._load(archive.RECEIPT)
    saved = phase7.phase5._checked(archive.PRIVATE, receipt["lists_sha256"])["windows"]
    for r, (e, folder, s) in zip(rows, entries, strict=True):
        key = e["file_sha256"]
        image = phase7.image(e, folder)
        result = phase9a.rank(image, polarizations=("HH", "HV"))
        if (
            reference[key] != result["reference"]
            or archive._window(result, s) != saved[key]
        ):
            raise ValueError("Phase 7.5 or Phase 9A replay differs")
        left, top = e["window"][:2]
        for p in saved[key]["rows"]:
            x, y = p["xy"]
            point = Point(locate(xml[e["source"]], top + y, left + x))
            # The pinned 9A receipt reports all 964 raw peaks on mapped water.
            if p["surface"] != "water" or land.query(point, predicate="within").size:
                raise ValueError("Unexpected land peak or changed surface")
        r.update(count(image, result))
    return rows


def rates(k: int, area: float) -> Row:
    return dict(**check.verdict(k, area), per_km2=k / area if area else None)


def summary(rows: list[Row]) -> Row:
    c = {k: sum(r[k] for r in rows) for k in COUNTS}
    area = math.fsum(r["area"] for r in rows)
    smooth = math.fsum(r["smooth_area"] for r in rows)
    return dict(
        windows=len(rows),
        **c,
        share_smooth=smooth / area if area else None,
        full=rates(c["baseline"] + c["added"], area),
        smooth=rates(c["smooth_baseline"] + c["added"], smooth),
    )


def prior_gaps() -> Row:
    old = previous.evidence(check.PUBLIC, frozen.CHECK)["nl"]
    return {
        s: dict(
            peaks=r["peaks"],
            smooth_km2=r["water_km2"],
            minimum_km2=limit(r["peaks"], 1) / TARGET,
            gap_km2=max(0.0, limit(r["peaks"], 1) / TARGET - r["water_km2"]),
        )
        for s, r in old.items()
    }


def compare(rows: list[Row]) -> Row:
    sites = sorted({r["geographic_group"] for r in rows}, key=digest)
    by_site = {}
    omitted = []
    for i, site in enumerate(sites, 1):
        subset = [r for r in rows if r["geographic_group"] == site]
        by_site[f"site_{i:02d}"] = dict(region=subset[0]["region"], **summary(subset))
        omitted.append(summary([r for r in rows if r["geographic_group"] != site]))
    return dict(
        binding=binding(),
        total=summary(rows),
        passes=len({r["acquisition_group"] for r in rows}),
        blocks=len(dependence_blocks(rows)),
        groups={k: summary([r for r in rows if r["group"] == k]) for k in GROUPS},
        zones={k: summary([r for r in rows if r["zone"] == k]) for k in ZONES},
        sites=by_site,
        sites_adding=sum(bool(v["added"]) for v in by_site.values()),
        leave_site_out={
            k: [
                min(v[k]["upper_per_km2"] for v in omitted),
                max(v[k]["upper_per_km2"] for v in omitted),
            ]
            for k in ("full", "smooth")
        },
        previous_smooth_water=prior_gaps(),
        fresh_minimum_km2={str(i): limit(i, 1) / TARGET for i in range(3)},
    )


def validate(report: Row) -> None:
    total = report["total"]
    if (
        report["binding"] != binding()
        or report["passes"] != 4
        or report["blocks"] != 2
        or len(report["sites"]) != 9
        or report["sites_adding"]
        != sum(v["added"] > 0 for v in report["sites"].values())
        or {k: g["windows"] for k, g in report["groups"].items()} != GROUPS
        or set(report["zones"]) != set(ZONES)
        or (total["windows"], total["raw"], total["priority"]) != (117, 964, 564)
        or report["previous_smooth_water"] != prior_gaps()
        or report["fresh_minimum_km2"]
        != {str(i): limit(i, 1) / TARGET for i in range(3)}
    ):
        raise ValueError("Changed sample or evidence")
    for key in ("zones", "groups", "sites"):
        rows = list(report[key].values())
        if any(sum(g[k] for g in rows) != total[k] for k in ("windows", *COUNTS)):
            raise ValueError("Group counts differ")
        for kind in ("full", "smooth"):
            if not math.isclose(
                math.fsum(g[kind]["water_km2"] for g in rows),
                total[kind]["water_km2"],
                rel_tol=1e-12,
            ):
                raise ValueError("Group areas differ")
        for g in [total, *rows]:
            full, smooth = g["full"]["water_km2"], g["smooth"]["water_km2"]
            if (
                not 0
                <= g["smooth_points"]
                <= g["water_points"]
                <= len(check.GRID) ** 2 * g["windows"]
                or not 0 <= g["smooth_baseline"] <= g["baseline"]
                or not 0 <= g["added"] <= g["eligible"] <= g["priority"] - g["baseline"]
                or not g["added"] + g["smooth_baseline"]
                <= g["smooth_priority"]
                <= g["priority"]
                <= g["raw"]
                or not 0 <= smooth <= full
                or (full > 0) != (g["windows"] > 0)
                or g["share_smooth"] != (smooth / full if full else None)
                or g["full"] != rates(g["baseline"] + g["added"], full)
                or g["smooth"] != rates(g["smooth_baseline"] + g["added"], smooth)
            ):
                raise ValueError("Invalid exposure or count")
    for key in ("full", "smooth"):
        remaining = [
            limit(
                total[key]["peaks"] - r[key]["peaks"],
                total[key]["water_km2"] - r[key]["water_km2"],
            )
            for r in report["sites"].values()
        ]
        if not all(
            math.isclose(a, b, rel_tol=1e-12)
            for a, b in zip(
                report["leave_site_out"][key],
                [min(remaining), max(remaining)],
                strict=True,
            )
        ):
            raise ValueError("Changed site deletion range")


def replay() -> Row:
    binding()
    report = compare(measure())
    validate(report)
    return report


def verify(*, local: bool = False) -> Row:
    saved = phase9d._load(PUBLIC)
    report: Row = saved["report"]
    if digest(report) != saved["report_sha256"]:
        raise ValueError("Changed rule 50 evidence")
    validate(report)
    if local and digest(replay()) != digest(report):
        raise ValueError("Phase 7 replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--record", action="store_true", help="Write grouped results once"
    )
    modes.add_argument(
        "--verify", action="store_true", help="Verify public evidence only"
    )
    modes.add_argument(
        "--local", action="store_true", help="Repeat the 117-window replay offline"
    )
    args = parser.parse_args()
    if args.record:
        report = replay()
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("Phase 7 replay SHA-256", digest(report))
    print(
        "Passes, anchors, connected blocks",
        report["passes"],
        len(report["sites"]),
        report["blocks"],
    )
    print("Group, n, km2, smooth km2, priority, base, eligible, added, total, smooth")
    for k, r in {
        "total": report["total"],
        **report["groups"],
        **report["zones"],
    }.items():
        print(
            k,
            r["windows"],
            round(r["full"]["water_km2"], 3),
            round(r["smooth"]["water_km2"], 3),
            r["priority"],
            r["baseline"],
            r["eligible"],
            r["added"],
            r["full"]["peaks"],
            r["smooth"]["peaks"],
        )
    print("Sites with additions", report["sites_adding"])


if __name__ == "__main__":
    main()
