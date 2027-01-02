"""Replay the fixed joint comparison offline or verify its grouped evidence."""

from __future__ import annotations

import argparse
import math
from dataclasses import asdict
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gb, phase9b, phase9b_test, phase9d, phase9d_run
from agents import phase9d1 as prior
from agents import phase9d1_extension_run as extension
from agents import phase9d1_hh as hh
from agents import phase9d1_hh_run as previous
from agents import phase9d1_joint as study
from agents import phase9d1_margin as margin
from agents import phase9d1_margin_run as original
from agents import phase9d1_misses as missed
from agents import phase9d1_misses_run as losses
from agents import phase9d1_run as source
from agents.artifacts import digest
from agents.phase9b_sample import STRATA
from agents.phase9d_ais import SIZE_BINS
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_joint.json"
PLAN = "740389fca3938cd7d4c21b635fe4a6916e7a9142d0deeb3dc1adf692846ac863"
HH = "4845e13fe67cbb29696db228c5bc612782d26e258595e16dbf78b07a1e0de27f"
STARTS = (0, 2, 20)


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_JOINT_PLAN.md") != PLAN:
        raise ValueError("Changed joint plan")
    return dict(
        schema="phase9d1.joint.v1",
        plan_sha256_lf=PLAN,
        hh_sha256=HH,
        extension_sha256=losses.PREVIOUS,
        earlier_sha256=source.NE,
        margin_sha256=previous.MARGIN,
        nl_sha256=source.NL,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        margin_row=2,
        development_only=True,
        independent_testing=False,
        automatic_promotion=False,
        thresholds_changed=False,
        measurements_opened=0,
        labels_admitted=0,
        precision=None,
        recall=None,
        false_alarms_per_water_km2=None,
    )


def inputs() -> tuple[Row, Row, Row]:
    old, grid = previous.verify(), original.verify()
    if digest(old) != HH or digest(grid) != previous.MARGIN:
        raise ValueError("Changed previous studies")
    return old, grid, previous.evidence(extension.PUBLIC, losses.PREVIOUS)


def water_peaks(grid: Row) -> study.Water:
    nl = previous.evidence(phase9b_test.PUBLIC, source.NL)
    pairs = source.saved(nl, phase9b.PRIVATE, phase9b_test.SCORES)
    if len(pairs) != 24:
        raise ValueError("Changed Phase 9B workload sample")
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    water: study.Water = {s: [] for s in STRATA}
    for entry, score in pairs:
        points = source.water_points(entry, score, land, projected)
        ranking = score["ranking"]
        peaks = []
        for (a, b), (xy, original_peak) in zip(
            prior.priority(ranking), margin.ranked_peaks(ranking), strict=True
        ):
            if xy not in points:
                continue
            # No target exists on the workload sample. Distance is unused.
            p = missed.Peak(
                math.inf,
                a["reason"],
                a["hh_contrast_3_db"],
                b["contrast_3_db"],
                b["support"],
                b["sector_spread_db"],
                b["hv_margin_db"],
                b["hv_background_db"],
            )
            if tuple(a["xy"]) != xy or p.kept() != tuple(
                margin.GRID[i].keep(original_peak) for i in STARTS
            ):
                raise ValueError("Water membership drift")
            peaks.append(p)
        if len(peaks) != score["counts"]["priority"]["water"]:
            raise ValueError("Changed water count")
        water[entry["stratum"]].extend(peaks)
    for j, i in enumerate(STARTS):
        counts = {s: sum(p.kept()[j] for p in water[s]) for s in STRATA}
        if counts != grid["grid"][i]["water"]:
            raise ValueError("Starting water totals differ")
    return water


def expected(grid: Row, ext: Row, index: int | None) -> Row:
    bins = ext["by_size_bin"]
    if index is None:
        return dict(
            earlier=grid["priority"],
            extension={b: bins[b]["priority"] for b in SIZE_BINS},
        )
    return dict(
        earlier=grid["grid"][index]["hits"],
        extension={b: bins[b]["retained"][str(index)] for b in SIZE_BINS},
    )


def replay(old: Row, grid: Row, ext: Row) -> Row:
    ne = previous.evidence(phase9d_run.REPORT, source.NE)
    pairs = dict(
        earlier=source.saved(ne, phase9d.PRIVATE, phase9d_run.SCORES),
        extension=losses.saved(ext),
    )
    samples: study.Samples = {}
    for name, items in pairs.items():
        small = hh.collect(items)
        if (
            small.accounting() != old[name]["accounting"]
            or hh.group(small.cases) != old[name]["cases"]
            or hh.group(small.distant) != old[name]["distant"]
        ):
            raise ValueError("Changed HH comparison groups")
        samples[name] = [missed.forecast(e, s) for e, s in items]
    if {r.orbit for r in samples["earlier"]} & {r.orbit for r in samples["extension"]}:
        raise ValueError("Overlapping passes")
    for j, index in enumerate((*STARTS, None)):
        for n, rows in samples.items():
            hits = {
                b: sum(
                    any(index is None or p.kept()[j] for p in r.near)
                    for r in rows
                    if r.band == b
                )
                for b in SIZE_BINS
            }
            if hits != expected(grid, ext, index)[n]:
                raise ValueError("Starting forecast counts differ")
    water = water_peaks(grid)
    return dict(
        binding=binding(),
        priority=expected(grid, ext, None),
        **study.compare(samples, water, grid["water_km2"]),
    )


def validate(report: Row, old: Row, grid: Row, ext: Row) -> None:
    rows = report["grid"]
    area = grid["water_km2"]
    base = grid["grid"][2]["water"]
    if (
        report["binding"] != binding()
        or report["water_km2"] != area
        or report["priority"] != expected(grid, ext, None)
        or report["headroom"] != margin.headroom(base, area)
        or rows[0]["water"] != base
        or len(rows) != len(study.GRID)
    ):
        raise ValueError("Changed reference or scope")
    for i, rule in enumerate(study.GRID):
        row = rows[i]
        check = study.workload(row["water"], area)
        if (
            row["index"] != i
            or row["rule"] != asdict(rule)
            or row["family"] != rule.family
            or set(row["water"]) != set(STRATA)
            or row["within_limits"] != check["within_limits"]
            or any(
                row["water"][s] < base[s]
                or not math.isclose(
                    row["upper_per_km2"][s], check["upper_per_km2"][s], rel_tol=1e-12
                )
                for s in STRATA
            )
        ):
            raise ValueError("Changed comparison or workload")
        for name, start in expected(grid, ext, 2).items():
            data = row[name]
            hits = data["hits"]
            if (
                set(hits) != set(SIZE_BINS)
                or any(
                    not start[b] <= hits[b] <= report["priority"][name][b]
                    for b in SIZE_BINS
                )
                or data["overall"] != sum(hits.values())
                or data["under25"] != sum(hits[b] for b in missed.SMALL)
                or data["gained"]
                != data["under25"] - sum(start[b] for b in missed.SMALL)
                or not 0
                <= data["gain_passes"]
                <= data["gained"]
                <= old[name]["cases"]["windows"]
                or not 0 <= data["added_distant"] <= old[name]["distant"]["peaks"]
                or data["added"] < data["added_distant"] + data["gained"]
                or (i == 0 and (data["added"] or hits != start))
                or (
                    i == 1
                    and (
                        data["gained"] != old[name]["cases"]["windows"]
                        or data["added_distant"] != old[name]["distant"]["peaks"]
                    )
                )
            ):
                raise ValueError("Inconsistent recovery counts")
    for n in study.NAMES:
        choice = report["selection"][n]
        full = choice["full"]
        winner = rows[choice["best"]["all"]]
        if (
            not winner["within_limits"]
            or full["hits"] != winner[n]["under25"]
            or full["denominator"] != old[n]["accounting"]["priority"]
            or not rows[0][n]["under25"] <= choice["held_hits"] <= full["denominator"]
            or choice["screens"] != study.screens(full, choice["held_hits"], winner[n])
        ):
            raise ValueError("Inconsistent selection")
    index = report["selection"]["earlier"]["best"]["all"]
    if report["transfer"] != dict(index=index, **rows[index]["extension"]):
        raise ValueError("Changed transfer")
    targets = [
        r["index"]
        for r in rows
        if r["within_limits"]
        and all(
            r[n]["under25"] >= 0.85 * old[n]["accounting"]["priority"]
            for n in study.NAMES
        )
    ]
    if report["both_targets"] != targets:
        raise ValueError("Changed point comparison")
    for ceiling in report["ceilings"].values():
        pairs = ceiling["gain_pairs"]
        minimum = ceiling["all_extension_minimum"]
        if (
            ceiling["subsets"] != 256
            or [0, 0] not in pairs
            or any(
                [r[n]["gained"] for n in study.NAMES] not in pairs
                for r in rows
                if r["within_limits"] and r["rule"]["hh"] is None
            )
            or minimum["gains"]["extension"] != old["extension"]["cases"]["windows"]
            or minimum["water"]
            != {s: base[s] + minimum["added_water"][s] for s in STRATA}
            or minimum["within_limits"]
            != study.workload(minimum["water"], area)["within_limits"]
        ):
            raise ValueError("Inconsistent ceiling")


def verify(*, local: bool = False) -> Row:
    payload = phase9d._load(PUBLIC)
    report: Row = payload["report"]
    if digest(report) != payload["report_sha256"]:
        raise ValueError("Joint evidence changed")
    sources = inputs()
    validate(report, *sources)
    if local and digest(replay(*sources)) != digest(report):
        raise ValueError("Offline recount differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument(
        "--record", action="store_true", help="Write grouped evidence once"
    )
    modes.add_argument(
        "--verify", action="store_true", help="Check public evidence only"
    )
    modes.add_argument(
        "--local", action="store_true", help="Also replay saved scores offline"
    )
    args = parser.parse_args()
    if args.record:
        sources = inputs()
        report = replay(*sources)
        validate(report, *sources)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local)
    print("Joint report SHA-256", digest(report))
    print("Rows within NL limits", sum(r["within_limits"] for r in report["grid"]))
    print("Rows meeting both targets within limits", report["both_targets"])
    for name, choice in report["selection"].items():
        print(name, choice["best"])
        print(
            "Full, held, denominator",
            choice["full"]["hits"],
            choice["held_hits"],
            choice["full"]["denominator"],
        )
    for key, bounds in report["ceilings"].items():
        print(key, "possible gain pairs", bounds["gain_pairs"])
        print(
            "Minimum added water peaks for all three",
            bounds["all_extension_minimum"]["added_water"],
        )


if __name__ == "__main__":
    main()
