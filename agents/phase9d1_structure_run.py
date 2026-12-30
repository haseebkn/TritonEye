"""Measure structure on cached development pixels offline and verify the result."""

from __future__ import annotations

import argparse
import math
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import (
    phase8gb,
    phase9b,
    phase9b_acquire,
    phase9b_test,
    phase9b_windows,
    phase9d,
    phase9d_acquire,
    phase9d_run,
    phase9d_windows,
)
from agents import phase9d1 as prior
from agents import phase9d1_extension_freeze as freeze
from agents import phase9d1_extension_run as extension
from agents import phase9d1_hh_run as previous
from agents import phase9d1_joint as joint
from agents import phase9d1_joint_run as base
from agents import phase9d1_misses as missed
from agents import phase9d1_misses_run as losses
from agents import phase9d1_run as source
from agents import phase9d1_structure as study
from agents.artifacts import REPO_ROOT, digest
from agents.phase9b_sample import STRATA
from agents.phase9d1_hh import PATTERN
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_structure.json"
PRIVATE = REPO_ROOT / "data/research/phase9d1_structure/measurements.json"
PLAN = "1ebf3300de28855fb3944b844cd3612f50051e5b325c1f406c7f7679f263c4a3"
JOINT = "70cc8c7502f965879713ab135faf4db33aca54161a1e725e0adb372cabb2c717"
WINDOWS = dict(earlier=88, extension=78, workload=24)


def binding() -> Row:
    if phase9b._hash(phase9b.EVIDENCE.parent / "PHASE9D1_STRUCTURE_PLAN.md") != PLAN:
        raise ValueError("Changed structure plan")
    return dict(
        schema="phase9d1.structure.v1",
        plan_sha256_lf=PLAN,
        joint_sha256=JOINT,
        hh_sha256=base.HH,
        extension_sha256=losses.PREVIOUS,
        earlier_sha256=source.NE,
        nl_sha256=source.NL,
        code_sha256_lf={
            p.name: phase9b._hash(p) for p in (Path(__file__), Path(study.__file__))
        },
        reference="phase75",
        margin_row=2,
        windows=WINDOWS,
        draws=study.DRAWS,
        seed=study.SEED,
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


def saved() -> dict[str, list[tuple[Row, Row]]]:
    """The three opened development samples, checked against published digests."""
    pairs = dict(
        earlier=source.saved(
            previous.evidence(phase9d_run.REPORT, source.NE),
            phase9d.PRIVATE,
            phase9d_run.SCORES,
        ),
        extension=losses.saved(previous.evidence(extension.PUBLIC, losses.PREVIOUS)),
        workload=source.saved(
            previous.evidence(phase9b_test.PUBLIC, source.NL),
            phase9b.PRIVATE,
            phase9b_test.SCORES,
        ),
    )
    if {k: len(v) for k, v in pairs.items()} != WINDOWS:
        raise ValueError("Changed development samples")
    return pairs


def images(pairs: dict[str, list[tuple[Row, Row]]]) -> Iterator[tuple[str, Row, Any]]:
    """Decode cached tiles only. Every grid must match its recorded hashes."""

    def check(actual: Row, expected: Row) -> None:
        if any(actual[k] != expected[k] for k in ("dn_sha256", "sigma_sha256")):
            raise ValueError("Rebuilt pixels differ from the scored window")

    manifest = phase9d_acquire.check(phase9d_acquire.roster())
    for entry, score in pairs["earlier"]:
        image, checks = phase9d_windows.decode(entry, manifest)
        check(checks, score["calibration"])
        yield "earlier", score, image
    frozen = freeze.plan()
    entries = freeze.roster(frozen, replay=False)
    if digest(entries) != digest([e for e, _ in pairs["extension"]]):
        raise ValueError("Changed extension roster")
    with extension.cache():
        manifest = extension.check(entries, digest(frozen))
        for entry, score in pairs["extension"]:
            image, checks = phase9d_windows.decode(entry, manifest)
            check(checks, score["calibration"])
            yield "extension", score, image
    private = phase9b_acquire.roster()
    manifest = phase9b_acquire.check(private)
    if digest(manifest) != phase9b_test.ACQUIRED:
        raise ValueError("Changed workload acquisition")
    land = STRtree(phase8gb._land().values)
    for (entry, score), visit in zip(
        pairs["workload"], manifest["visits"], strict=True
    ):
        image, _, checks = phase9b_windows.decode(entry, visit, land)
        check(checks, score)
        yield "workload", score, image


def measure(pairs: dict[str, list[tuple[Row, Row]]]) -> Row:
    """Match every saved value before keeping a new one."""
    out: Row = {k: [] for k in WINDOWS}
    peaks, gap = 0, 0.0
    for name, score, image in images(pairs):
        refs = prior.priority(score["ranking"])
        rows = study.measure(image, [(p["xy"][0], p["xy"][1]) for p, _ in refs])
        for row, (p, ref) in zip(rows, refs, strict=True):
            values = row["saved"]
            expected = dict(
                hh=p["hh_contrast_3_db"],
                hv=ref["contrast_3_db"],
                hv5=ref["contrast_5_db"],
                margin=ref["hv_margin_db"],
                spread=ref["sector_spread_db"],
                background=ref["hv_background_db"],
            )
            error = max(abs(values[k] - v) for k, v in expected.items())
            if values["support"] != ref["support"] or not error <= 1e-9:
                raise ValueError("Recalculated values differ from the saved ranking")
            gap = max(gap, error)
        peaks += len(rows)
        out[name].append(dict(token=score["token"], new=[r["new"] for r in rows]))
        done = sum(len(out[k]) for k in WINDOWS)
        if done % 38 == 0:
            print("Windows matched", done, "of", sum(WINDOWS.values()), flush=True)
    return dict(windows=out, peaks=peaks, largest_difference=gap)


def samples(
    pairs: dict[str, list[tuple[Row, Row]]], measured: Row
) -> dict[str, study.Sample]:
    out = {}
    for name in joint.NAMES:
        items = []
        for (entry, score), row in zip(
            pairs[name], measured["windows"][name], strict=True
        ):
            if row["token"] != score["token"]:
                raise ValueError("Changed measurement order")
            items.append((missed.forecast(entry, score), row["new"]))
        out[name] = study.collect(items)
    return out


def workload(pairs: list[tuple[Row, Row]], measured: list[Row]) -> study.Water:
    """Eligible water peaks. Nearshore water counts, land does not."""
    coast = phase8gb._land()
    land, projected = STRtree(coast.values), STRtree(coast.to_crs(3347).values)
    water: study.Water = {s: [] for s in STRATA}
    for i, ((entry, score), row) in enumerate(zip(pairs, measured, strict=True)):
        if row["token"] != score["token"]:
            raise ValueError("Changed measurement order")
        points = source.water_points(entry, score, land, projected)
        refs = prior.priority(score["ranking"])
        for (a, b), new in zip(refs, row["new"], strict=True):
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
            if tuple(a["xy"]) in points and p.pattern() == PATTERN:
                water[entry["stratum"]].append(study.seen(i, str(i), p, new))
    return water


def expected() -> Row:
    """Published group sizes that the replay must reproduce."""
    report = base.verify()
    if digest(report) != JOINT:
        raise ValueError("Changed joint comparison")
    old = previous.verify()
    if digest(old) != base.HH:
        raise ValueError("Changed HH comparison")
    start, every = report["grid"][0], report["grid"][1]
    return dict(
        room=report["headroom"],
        water={s: every["water"][s] - start["water"][s] for s in STRATA},
        **{
            n: dict(
                cases=old[n]["cases"]["peaks"],
                case_passes=old[n]["cases"]["passes"],
                distant=old[n]["distant"]["peaks"],
                priority=old[n]["accounting"]["priority"],
                retained=old[n]["accounting"]["retained"]["2"],
                kept_distant=old[n]["accounting"]["distant_row2"],
                pairs=old[n]["features"]["hh"]["within_pass"]["pairs"],
                known={
                    k: old[n]["features"][k]["within_pass"]["share"]
                    for k in study.KNOWN
                },
            )
            for n in joint.NAMES
        },
    )


def replay(facts: Row, measured: Row) -> Row:
    pairs = saved()
    groups = samples(pairs, measured)
    water = workload(pairs["workload"], measured["windows"]["workload"])
    if {s: len(water[s]) for s in STRATA} != facts["water"]:
        raise ValueError("Changed workload group")
    return dict(
        binding=binding(),
        measurements=dict(
            sha256=digest(measured),
            peaks=measured["peaks"],
            largest_difference_db=measured["largest_difference"],
        ),
        **study.compare(groups, water, facts["room"]),
    )


def validate(report: Row, facts: Row) -> None:
    rules, room = report["rules"], report["room"]
    if (
        report["binding"] != binding()
        or room != facts["room"]
        or len(rules) != len(study.RULES) + 1
        or not 0 <= report["measurements"]["largest_difference_db"] <= 1e-9
        or set(report["bounds"]) != set(study.FAMILIES)
    ):
        raise ValueError("Changed scope")
    for i, row in enumerate(rules):
        start = study.RULES[i - 1] if i else None
        if (
            row["index"] != i
            or row["start"] != (start[0] if start else None)
            or row["measurement"] != (study.NEW[start[1]] if start else None)
            or any(not 0 <= row["added_water"][s] <= room[s] for s in STRATA)
        ):
            raise ValueError("Changed rule or exceeded limit")
        for n in joint.NAMES:
            r = row[n]
            if (
                not 0 <= r["gained"] <= facts[n]["priority"] - facts[n]["retained"]
                or not 0 <= r["added_distant"] <= facts[n]["distant"]
                or r["added"] < r["added_distant"] + r["gained"]
                or not r["gain_passes"]
                <= r["gained"]
                <= r["gain_passes"] * r["largest_gain"]
                or (i == 0 and any(r.values()))
            ):
                raise ValueError("Inconsistent recovery counts")
    totals = [sum(r["added_water"].values()) for r in rules]
    for n in joint.NAMES:
        group, choice, old = report["cases"][n], report["selection"][n], facts[n]
        if (
            group["cases"] != old["cases"]
            or group["others"] != old["distant"]
            or group["case_passes"] != old["case_passes"]
            or group["same_pass"]["pairs"] != old["pairs"]
            or any(
                not math.isclose(group["same_pass"]["share"][k], v, abs_tol=1e-12)
                for k, v in old["known"].items()
            )
            or report["matched"][n]["cases"] != old["retained"]
            or report["matched"][n]["others"] != old["kept_distant"]
        ):
            raise ValueError("Changed comparison groups")
        rows = [r[n] for r in rules]
        winner = rows[choice["rule"]]
        if (
            choice["rule"] != study.choose(rows, totals)
            or choice["full"]["denominator"] != old["priority"]
            or choice["full"]["hits"] != old["retained"] + winner["gained"]
            or not old["retained"] <= choice["held_hits"] <= old["priority"]
            or choice["screens"]
            != joint.screens(choice["full"], choice["held_hits"], winner)
            or report["needed"][n]
            != math.ceil(0.85 * old["priority"]) - old["retained"]
        ):
            raise ValueError("Inconsistent selection")
    a, b = joint.NAMES
    for train, test in ((a, b), (b, a)):
        row = report["transfer"][f"{train}_to_{test}"]
        index = report["selection"][train]["rule"]
        if row["rule"] != index or row["gained"] != rules[index][test]["gained"]:
            raise ValueError("Changed transfer")
    if report["meets_both"] != [
        r["index"]
        for r in rules
        if all(r[n]["gained"] >= report["needed"][n] for n in joint.NAMES)
    ]:
        raise ValueError("Changed target comparison")
    for limits in report["bounds"].values():
        minimum = limits["all_extension_minimum"]
        inside = all(minimum["added_water"][s] <= room[s] for s in STRATA)
        if (
            minimum["within_limits"] != inside
            or inside != (limits[b]["gained"] == report["needed"][b])
            or (limits["both_targets"]["possible"] and not inside)
        ):
            raise ValueError("Inconsistent bound")


def verify(*, local: bool = False, pixels: bool = False) -> Row:
    payload = phase9d._load(PUBLIC)
    report: Row = payload["report"]
    if digest(report) != payload["report_sha256"]:
        raise ValueError("Structure evidence changed")
    facts = expected()
    validate(report, facts)
    if local or pixels:
        measured = phase9d._load(PRIVATE)
        if pixels and digest(measure(saved())) != digest(measured):
            raise ValueError("Pixel measurements differ")
        if digest(replay(facts, measured)) != digest(report):
            raise ValueError("Offline recount differs")
    return report


def show(report: Row) -> None:
    print("Structure report SHA-256", digest(report))
    for group in ("cases", "matched"):
        for n, r in report[group].items():
            best = r["best_new"]
            print(
                group,
                n,
                f"{r['cases']} vs {r['others']}, best {best}",
                f"{r['same_pass']['share'][best]:.3f}",
                f"chance {r['chance_best_of_nine']:.3f}",
            )
    for n, c in report["selection"].items():
        rule = report["rules"][c["rule"]]
        print(n, "rule", c["rule"], rule["start"], rule["measurement"], rule["active"])
        print("  full, held", c["full"]["hits"], c["held_hits"], "refit", end=" ")
        print(report["refit"][n], c["screens"])
    for key, row in report["transfer"].items():
        print(key, row)
    print("Rules meeting both targets", report["meets_both"])
    for key, row in report["bounds"].items():
        print(key, row)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--measure", action="store_true", help="Save values once")
    modes.add_argument("--record", action="store_true", help="Write grouped evidence")
    modes.add_argument("--verify", action="store_true", help="Check public evidence")
    modes.add_argument("--local", action="store_true", help="Replay saved values")
    modes.add_argument("--pixels", action="store_true", help="Also decode again")
    args = parser.parse_args()
    if args.measure:
        binding()
        measured = measure(saved())
        publish_once(PRIVATE, _json(measured))
        print("Priority peaks matched", measured["peaks"])
        print("Largest difference in dB", measured["largest_difference"])
        print("Measurement SHA-256", digest(measured))
        return
    if args.record:
        facts = expected()
        report = replay(facts, phase9d._load(PRIVATE))
        validate(report, facts)
        publish_once(PUBLIC, _json(dict(report=report, report_sha256=digest(report))))
    else:
        report = verify(local=args.local, pixels=args.pixels)
    show(report)


if __name__ == "__main__":
    main()
