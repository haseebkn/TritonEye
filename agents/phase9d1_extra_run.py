"""Frozen rule 50 workload check. All metadata and tile access is offline."""

from __future__ import annotations

import argparse
import hashlib
import math
from collections import Counter
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from agents import navigation_intake as intake
from agents import phase8gb, phase9b, phase9b_windows, phase9d
from agents import phase8gb_screen as screen
from agents import phase8gd_plan as spans
from agents import phase9d1 as prior
from agents import phase9d1_extra as plan
from agents import phase9d1_margin as margin
from agents import phase9d1_rule50 as rule
from agents import phase9d1_structure_check as check
from agents.artifacts import digest
from agents.baseline_statistics import block_interval
from agents.hh_hv_shoreline import locate
from agents.navigation_measurements import Measurement
from agents.phase9b_acquire import ROOT as CACHE
from agents.phase9b_counts import ALPHA, TARGET, limit
from agents.phase9d1_misses import Peak
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_extra.json"
TRACE = plan.ROOT / "measurements.json"
KEYS = (
    "raw",
    "priority",
    "baseline",
    "eligible",
    "added",
    "smooth_priority",
    "smooth_baseline",
    "near_priority",
    "near_baseline",
    "near_added",
    "land_raw",
    "land_priority",
    "land_baseline",
    "land_added",
)


def decode(p: plan.Parent, r: Row) -> Array:
    """Check original object identity, byte range and SHA before each local read."""
    if p.orbit != r["orbit"] or p.source != r["source"]:
        raise ValueError("Different parent")
    repeat = r["group"] == plan.REPEAT
    window = p.original if repeat else r["window"]
    if not repeat and plan.overlap(window, p.original):
        raise ValueError("Previously scored input")
    x, y = window[:2]

    def read(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        key = spans.key(prefix, item, offset, length)
        if key not in p.hashes:
            raise ValueError("Tile outside original plan")
        root = spans.ROOT if p.source == "8gd" else CACHE
        path = root / "tiles" / (key + ".bin")
        if path.resolve() != path:
            raise ValueError("Indirect tile path")
        body = read_metadata(path, length)
        if len(body) != length or hashlib.sha256(body).hexdigest() != p.hashes[key]:
            raise ValueError("Changed radar tile")
        return body

    bands = []
    for tif, cal, allowed in p.bands:
        tiles, _ = intake._plan(tif, cal, window, p.doc)
        if not tiles <= allowed:
            raise ValueError("Unapproved range")
        dn = np.ascontiguousarray(tif.decode(read, window, tiles), dtype="<u2")
        if not dn.all():
            raise phase9b_windows.WindowError("invalid_sample")
        if repeat:
            bands.append(cal.to_sigma0_db(dn, y, x))
        else:
            bands.append(intake._calibrate(dn, cal, x, y)[0])
    image = np.ascontiguousarray(bands, dtype="<f4")
    if repeat:
        if hashlib.sha256(image.tobytes()).hexdigest() != p.sigma:
            raise ValueError("Prior calibrated centre differs")
        image = np.ascontiguousarray(image[:, 30:-30, 30:-30])
    if (
        image.shape != (2, 512, 512)
        or not np.isfinite(image).all()
        or (image <= -60).any()
    ):
        raise phase9b_windows.WindowError("incomplete_support")
    return image


def exposure(xml: bytes, r: Row, image: Array, land: STRtree) -> Row:
    left, top = r["window"][:2]
    water = np.ones((len(check.GRID), len(check.GRID)), dtype=bool)
    if land.query(phase8gb._grid_polygon(xml, r["window"], 30)).size:
        for j, y in enumerate(check.GRID):
            for i, x in enumerate(check.GRID):
                water[j, i] = not land.query(
                    Point(locate(xml, top + y, left + x)), predicate="within"
                ).size
    rough = check.texture(image)
    if not water.any() or not np.isfinite(rough).all():
        raise phase9b_windows.WindowError("invalid_texture_map")
    return dict(
        water_points=int(water.sum()),
        smooth_points=int(((rough < rule.CUT) & water).sum()),
    )


def score(p: plan.Parent, r: Row, land: STRtree, projected: STRtree) -> Row:
    image = decode(p, r)
    coverage = exposure(p.xml, r, image, land)
    ranking = phase9b_windows.rank(image)
    surfaces = phase9b_windows.count(ranking, p.xml, r["window"], land, projected)
    left, top = r["window"][:2]
    power = 10 ** (image[0].astype(float) / 10)
    peaks = []
    for (a, b), (xy, original) in zip(
        prior.priority(ranking), margin.ranked_peaks(ranking), strict=True
    ):
        x, y = xy
        point = locate(p.xml, top + y, left + x)
        if land.query(Point(point), predicate="within").size:
            surface = "land"
        else:
            surface = (
                "near"
                if screen._distance(projected, screen._point(*point)) <= 500
                else "far"
            )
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
        base = margin.GRID[2].keep(original)
        eligible = rule.START.adds(peak)
        fine = rule.texture(power, x, y)
        on = rule.smooth(fine)
        added = rule.keep(peak, fine) and not base
        if (
            tuple(a["xy"]) != xy
            or base != peak.kept()[1]
            or (base and eligible)
            or added != (eligible and on)
        ):
            raise ValueError("Frozen gate drift")
        peaks.append(
            dict(
                surface=surface,
                baseline=base,
                eligible=eligible,
                added=added,
                fine=fine,
                reason=a["reason"],
                hh=peak.hh,
                hv=peak.hv,
                margin=peak.margin,
                spread=peak.spread,
                support=peak.support,
            )
        )
    return dict(
        **coverage,
        peaks=peaks,
        counts=surfaces["counts"],
        ranking_sha256=digest(ranking),
        sigma_sha256=hashlib.sha256(image.tobytes()).hexdigest(),
    )


def count(measured: Row) -> Row:
    water = [p for p in measured["peaks"] if p["surface"] != "land"]
    land = [p for p in measured["peaks"] if p["surface"] == "land"]
    near = [p for p in water if p["surface"] == "near"]
    smooth = [p for p in water if rule.smooth(p["fine"])]
    ref = measured["counts"]["priority"]
    raw = measured["counts"]["raw"]
    if (len(water), len(land), len(near)) != (
        ref["water"],
        ref["land"],
        ref["water_within_500m"],
    ):
        raise ValueError("Surface classification drift")
    return dict(
        raw=raw["water"],
        priority=len(water),
        baseline=sum(p["baseline"] for p in water),
        eligible=sum(p["eligible"] for p in water),
        added=sum(p["added"] for p in water),
        smooth_priority=len(smooth),
        smooth_baseline=sum(p["baseline"] for p in smooth),
        near_priority=len(near),
        near_baseline=sum(p["baseline"] for p in near),
        near_added=sum(p["added"] for p in near),
        land_raw=raw["land"],
        land_priority=len(land),
        land_baseline=sum(p["baseline"] for p in land),
        land_added=sum(p["added"] for p in land),
    )


def measure(
    private: Row, pool: list[plan.Parent], land: STRtree, projected: STRtree
) -> list[Row]:
    results = []
    for r in private["rows"]:
        try:
            item = score(pool[r["parent"]], r, land, projected)
        except phase9b_windows.WindowError as exc:
            item = dict(failure=str(exc))
        results.append(item)
        if len(results) % 20 == 0:
            print(
                "Processed",
                len(results),
                "of",
                len(private["rows"]),
                "planned windows",
                flush=True,
            )
    return results


def span(values: list[float]) -> list[float] | None:
    return [min(values), max(values)] if values else None


def domain(ok: list[Row], coverage: float, smooth: bool) -> Row:
    key = "smooth_area" if smooth else "area"
    base = "smooth_baseline" if smooth else "baseline"
    ref = "smooth_priority" if smooth else "priority"
    k = sum(r["added"] + r[base] for r in ok)
    area = math.fsum(r[key] for r in ok)
    if any(not r[key] and (r["added"] + r[base]) for r in ok):
        # Keep peaks even where a coarse grid missed a smooth patch.
        # Such a group cannot earn a pass from this exposure estimate.
        missing = True
    else:
        missing = False
    upper = limit(k, area) if area else None
    blocks = {r["block"] for r in ok if r[key] or r["added"] + r[base]}
    positive = len({r["block"] for r in ok if r[key] > 0})
    pairs = [
        dict(
            acquisition_group=r["block"],
            geographic_group=r["block"],
            k=r[base] + r["added"],
            a=r[key],
        )
        for r in ok
        if r["block"] in blocks
    ]
    boot = block_interval(
        pairs, "k", "a", seed=20261230, resamples=10000, alpha=2 * ALPHA
    )
    rates, limits = [], []
    for b in sorted(blocks):
        rem = [p for p in pairs if p["acquisition_group"] != b]
        a = math.fsum(p["a"] for p in rem)
        if a:
            n = sum(p["k"] for p in rem)
            rates.append(n / a)
            limits.append(limit(n, a))
    if coverage < 0.9 or positive < 5:
        status = "insufficient_coverage"
    elif area < check.MINIMUM_KM2:
        status = "insufficient_area"
    elif missing:
        status = "grid_missed_exposure"
    elif upper is not None and upper <= TARGET:
        status = "conditional_screen_met"
    elif k / area <= TARGET:
        status = "observed_only"
    else:
        status = "above_target"
    diagnostics = rates + (
        [boot["interval"][1]] if boot["interval"] is not None else []
    )
    parent_rates = []
    for parent in sorted({r["parent"] for r in ok}):
        remaining = [r for r in ok if r["parent"] != parent]
        remaining_area = math.fsum(r[key] for r in remaining)
        if remaining_area:
            parent_rates.append(
                sum(r[base] + r["added"] for r in remaining) / remaining_area
            )
    return dict(
        water_km2=area,
        blocks=positive,
        priority=sum(r[ref] for r in ok),
        baseline=sum(r[base] for r in ok),
        added=sum(r["added"] for r in ok),
        peaks=k,
        rate=k / area if area else None,
        upper=upper,
        status=status,
        grid_missed_exposure=missing,
        gap_at_fixed_count_km2=max(0.0, limit(k, 1) / TARGET - area),
        leave_block_rate=span(rates),
        leave_parent_rate=span(parent_rates),
        leave_block_upper=span(limits),
        deletion_robust=bool(limits)
        and len(limits) == len(blocks)
        and max(limits) <= TARGET,
        bootstrap=boot,
        sensitive=max(diagnostics) > TARGET if diagnostics else None,
    )


def group(rows: list[Row]) -> Row:
    planned = math.fsum(r["core_m2"] for r in rows) / 1e6
    ok = [r for r in rows if "failure" not in r]
    coverage = math.fsum(r["area"] for r in ok) / planned
    totals = {k: sum(r[k] for r in ok) for k in KEYS}
    gains: Counter[int] = Counter()
    for r in ok:
        if r["added"]:
            gains[r["parent"]] += r["added"]
    full = domain(ok, coverage, False)
    smooth = domain(ok, coverage, True)
    return dict(
        planned=len(rows),
        processed=len(ok),
        planned_km2=planned,
        coverage=coverage,
        failures=dict(Counter(r["failure"] for r in rows if "failure" in r)),
        counts=totals,
        full=full,
        smooth=smooth,
        passes_adding=len(gains),
        largest_pass_additions=max(gains.values(), default=0),
        both_met=all(d["status"] == "conditional_screen_met" for d in (full, smooth)),
    )


def summarize(private: Row, measurements: list[Row]) -> Row:
    rows = []
    for r, m in zip(private["rows"], measurements, strict=True):
        if "failure" in m:
            rows.append({**r, "failure": m["failure"]})
            continue
        a, b = m["smooth_points"], m["water_points"]
        if not (0 <= a <= b <= len(check.GRID) ** 2 and b > 0):
            raise ValueError("Invalid exposure grid")
        area = r["core_m2"] / 1e6
        rows.append(dict(**r, area=area, smooth_area=area * (a / b), **count(m)))
    return {g: group([r for r in rows if r["group"] == g]) for g in plan.GROUPS}


def prepare() -> tuple[list[plan.Parent], STRtree, STRtree, Row]:
    pool = plan.parents()
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    return pool, land, projected, plan.roster(pool, land, projected)


def freeze() -> Row:
    binding = plan.binding()
    _, _, _, private = prepare()
    record = dict(binding=binding, **plan.summarize(private))
    for g in (plan.WINTER, plan.OFFSHORE):
        if (
            record["groups"][g]["blocks"] < 5
            or record["groups"][g]["planned_km2"] < check.MINIMUM_KM2
        ):
            raise ValueError("Insufficient planned coverage")
    publish_once(plan.PRIVATE, _json(private))
    publish_once(plan.PUBLIC, _json(dict(plan=record, plan_sha256=digest(record))))
    return record


def frozen() -> Row:
    saved = phase9d._load(plan.PUBLIC)
    record: Row = saved["plan"]
    if digest(record) != saved["plan_sha256"] or record["binding"] != plan.binding():
        raise ValueError("Workload protocol changed")
    return record


def replay(record: Row) -> tuple[Row, list[Row]]:
    pool, land, projected, private = prepare()
    if phase9d._load(plan.PRIVATE) != private or record != dict(
        binding=plan.binding(), **plan.summarize(private)
    ):
        raise ValueError("Workload roster differs from freeze")
    data = measure(private, pool, land, projected)
    return (
        dict(
            plan_sha256=digest(record),
            measurements_sha256=digest(data),
            groups=summarize(private, data),
        ),
        data,
    )


def validate(report: Row, record: Row) -> None:
    if report["plan_sha256"] != digest(record) or set(report["groups"]) != set(
        plan.GROUPS
    ):
        raise ValueError("Changed groups or plan")
    for g, r in report["groups"].items():
        spec = record["groups"][g]
        full, smooth = r["full"], r["smooth"]
        c = r["counts"]
        if (
            r["planned"] != spec["windows"]
            or r["planned_km2"] != spec["planned_km2"]
            or r["processed"] + sum(r["failures"].values()) != r["planned"]
            or not 0
            <= smooth["water_km2"]
            <= full["water_km2"]
            <= r["planned_km2"] + 1e-9
            or not math.isclose(r["coverage"], full["water_km2"] / r["planned_km2"])
            or not 0 <= c["added"] <= c["eligible"] <= c["priority"] - c["baseline"]
            or not c["priority"] <= c["raw"]
            or c["smooth_baseline"] > c["baseline"]
            or c["near_added"] > c["added"]
            or c["near_baseline"] > c["baseline"]
            or r["both_met"]
            != all(d["status"] == "conditional_screen_met" for d in (full, smooth))
        ):
            raise ValueError("Coverage or membership differs")
        for d, prefix in ((full, ""), (smooth, "smooth_")):
            area, k = d["water_km2"], d["peaks"]
            upper = limit(k, area) if area else None
            met = (
                upper is not None
                and upper <= TARGET
                and r["coverage"] >= 0.9
                and d["blocks"] >= 5
                and not d["grid_missed_exposure"]
            )
            if (
                d["priority"] != c[prefix + "priority"]
                or d["added"] != c["added"]
                or d["baseline"] != c[prefix + "baseline"]
                or not 0 <= k == d["baseline"] + d["added"] <= d["priority"]
                or not 0 <= d["blocks"] <= spec["blocks"]
                or d["rate"] != (k / area if area else None)
                or (d["status"] == "conditional_screen_met") != met
                or (upper is None) != (d["upper"] is None)
                or (
                    upper is not None
                    and not math.isclose(upper, d["upper"], rel_tol=1e-12)
                )
            ):
                raise ValueError("Incorrect density or workload decision")


def verify(*, local: bool = False) -> Row:
    record = frozen()
    saved = phase9d._load(PUBLIC)
    report: Row = saved["report"]
    if digest(report) != saved["report_sha256"]:
        raise ValueError("Workload results changed")
    validate(report, record)
    if local:
        repeated, data = replay(record)
        if digest(repeated) != digest(report) or digest(phase9d._load(TRACE)) != digest(
            data
        ):
            raise ValueError("Offline workload replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--freeze", action="store_true", help="Seal metadata before scoring"
    )
    modes.add_argument("--plan", action="store_true", help="Check the public freeze")
    modes.add_argument(
        "--record", metavar="PLAN_SHA256", help="Run the frozen roster offline once"
    )
    modes.add_argument("--verify", action="store_true", help="Check the public results")
    modes.add_argument(
        "--local", action="store_true", help="Decode and repeat the frozen comparison"
    )
    args = parser.parse_args()
    if args.freeze or args.plan:
        record = freeze() if args.freeze else frozen()
        print("Workload plan SHA-256", digest(record))
        for g, info in record["groups"].items():
            print(g, info)
        print("Exclusions", record["exclusions"])
        return
    if args.record is not None:
        record = frozen()
        if digest(record) != args.record or PUBLIC.exists():
            raise ValueError("Expected exact plan digest and unpublished result")
        report, data = replay(record)
        validate(report, record)
        publish_once(TRACE, _json(data))
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("Report SHA-256", digest(report))
    for g, r in report["groups"].items():
        print(g, r["processed"], "of", r["planned"], "windows")
        for k in ("full", "smooth"):
            d = r[k]
            print(
                k,
                round(d["water_km2"], 3),
                "km2",
                d["baseline"],
                "+",
                d["added"],
                "peaks, upper",
                d["upper"],
                d["status"],
            )


if __name__ == "__main__":
    main()
