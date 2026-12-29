"""Test whether the outstanding records could unblock regional scoring.

Each source still being pursued is given its best possible outcome and compared
with the targets frozen in the regional baseline. Counts of first-pass entries
describe the present evidence. A reader may add or reject objects, so they are
neither labels nor a limit on what a complete review could find.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from datetime import date
from email.utils import parsedate_to_datetime
from typing import Any
from xml.etree import ElementTree as ET

from shapely.geometry import Point, shape

from agents import phase8ga, phase8gc_size, phase8ge, phase8gi
from agents import phase8gh_october as october
from agents import phase8gj_pool as pool
from agents.artifacts import REPO_ROOT, digest
from agents.baseline_report import DEFAULT_THRESHOLDS
from agents.baseline_statistics import (
    binomial_interval,
    dependence_blocks,
    poisson_interval,
)
from agents.phase8ge_optical import DAYS as SURVEY_DAYS
from agents.public_cache import read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8gj_feasibility.json"
COVERAGE = "docs/evidence/phase8gd_coverage.json"
SNAPSHOT = REPO_ROOT / "data/research/phase8gj/october"
INDEX = "97127d72fd5935feadc5d8fe099d883211b2b465eec3ae9b11765d90467f9ad1"
LISTING = "eab6cc0527efeda72c6d27e2f2474e62064df2f9960068c8f749f2ac2bf3eedd"
YEAR = "6b4db8fe46a97e00f78cbedb4ab0d2a27d8146bf541b745810494a48b4afb816"
RESULT = "e1c05e7da47aaca6b49f5295c99e1b11d4ca9d0e70786369927d0b8ac09cd099"


def _candidates(inputs: dict[str, Row], rows: list[Row]) -> dict[str, Counter[str]]:
    """First-pass entries that a reader could still confirm as vessels."""
    ids = {r["id"] for r in rows if r["cohort"] == "benchmark"}
    found: dict[str, Counter[str]] = {"benchmark": Counter(), "transfer": Counter()}
    for item in inputs[f"{phase8ga.BENCH}/annotations.json"]["objects"]:
        if item["roi_id"] in ids and item["class"] in ("vessel", "unresolved"):
            found["benchmark"][item["class"]] += 1
    path = f"datasets/{phase8ga.TRANSFER}/collection.json"
    for item in inputs["docs/evidence/label_admission_v010.json"]["records"]:
        if (
            item["collection"]["path"] == path
            and item["split"] == "validation"
            and item["interpretation"] in ("provisional_vessel", "unresolved")
        ):
            found["transfer"][item["interpretation"]] += 1
    return found


def _water(inputs: dict[str, Row]) -> dict[str, float]:
    cases = inputs["docs/evidence/nl_baseline_v020_20261011.json"]["cases"]
    benchmark = [c for c in cases if c["split"] == "validation"]
    coverage = phase8ga._read(REPO_ROOT / COVERAGE)["local"]["transfer"]
    return dict(
        benchmark=sum(c["water_area_km2"] for c in benchmark),
        benchmark_processed=sum(
            c["water_area_km2"] for c in benchmark if c["processing_complete"]
        ),
        transfer=coverage["estimated_water"]["overall"]["water_km2"],
    )


def unmet(
    targets: Row, *, blocks: int, entries: int, measured: float, processed: float
) -> list[str]:
    """Targets that still fail even if every counted entry is a real vessel."""
    reasons = []
    if blocks < targets["min_independent_blocks"]:
        reasons.append("independent_blocks")
    if entries < targets["min_vessels"]:
        reasons.append("labelled_vessels")
    if measured < targets["min_coverage"]:
        reasons.append("measured_water")
    if processed < targets["min_coverage"]:
        reasons.append("processed_water")
    return reasons


def margins(targets: Row, waters: dict[str, float]) -> Row:
    """Detector performance needed under the frozen, adjusted intervals."""
    alpha = targets["family_alpha"] / (2 * len(DEFAULT_THRESHOLDS))
    detections = {}
    for total in (30, 50, 100):
        for hits in range(total + 1):
            interval = binomial_interval(hits, total, alpha)
            if interval and interval[0] >= targets["min_recall"]:
                detections[str(total)] = hits
                break
    alarms = {}
    for name, area in waters.items():
        count = -1
        while True:
            interval = poisson_interval(count + 1, area, alpha)
            if not interval or interval[1] > targets["max_false_alarms_per_km2"]:
                break
            count += 1
        alarms[name] = count
    return dict(
        adjusted_alpha=round(alpha, 8),
        detections_needed_by_vessels=detections,
        most_false_alarms_by_water=alarms,
    )


def feasibility(inputs: dict[str, Row], rows: list[Row]) -> Row:
    targets = inputs["docs/evidence/nl_baseline_v020_20261011.json"][
        "threshold_selection"
    ]["targets"]
    found = _candidates(inputs, rows)
    water = _water(inputs)
    total = water["benchmark"] + water["transfer"]
    transfer = [r for r in rows if r["cohort"] == "transfer"]
    benchmark = [r for r in rows if r["cohort"] == "benchmark"]
    entries = {k: sum(v.values()) for k, v in found.items()}

    everything = (water["benchmark_processed"] + water["transfer"]) / total

    def _case(areas: list[Row], count: int, processed: float) -> Row:
        blocks = len(dependence_blocks(areas)) if areas else 0
        measured = 1.0 if areas else 0.0
        return dict(
            areas_reviewed=len(areas),
            independent_blocks=blocks,
            entries_that_could_be_vessels=count,
            measured_water_fraction=measured,
            processed_water_fraction=round(processed, 4),
            unmet=unmet(
                targets,
                blocks=blocks,
                entries=count,
                measured=measured,
                processed=processed,
            ),
        )

    shared = sorted(set(SURVEY_DAYS) & set(pool.days(rows)))
    if shared:
        raise ValueError("Reassess the survey dates against the pool")
    return dict(
        targets={k: v for k, v in targets.items() if k != "status"},
        pool=dict(
            areas=len(rows),
            water_km2=round(total, 4),
            benchmark_water_km2=round(water["benchmark"], 4),
            transfer_water_km2=round(water["transfer"], 4),
            entries={k: dict(sorted(v.items())) for k, v in found.items()},
            entries_that_could_be_vessels=sum(entries.values()),
            fraction_that_must_be_vessels=round(
                targets["min_vessels"] / sum(entries.values()), 4
            ),
        ),
        best_case=dict(
            # Complete-area labels are required. Records alone review no area.
            records_alone=_case([], 0, everything),
            packet_of_eight_read=_case(transfer, entries["transfer"], 1.0),
            benchmark_ten_read=_case(
                benchmark,
                entries["benchmark"],
                water["benchmark_processed"] / water["benchmark"],
            ),
            all_eighteen_read=_case(rows, sum(entries.values()), everything),
        ),
        margins=margins(targets, {"packet": water["transfer"], "all_eighteen": total}),
        flight_inquiry=dict(days=list(SURVEY_DAYS), days_shared_with_pool=len(shared)),
        hh_hv_candidates_kept_in_packet=inputs[
            "docs/evidence/hh_hv_metrics_20261212.json"
        ]["kept_candidates"],
        clean_reader_packet_areas=len(transfer),
        areas_without_clean_reader_packet=len(benchmark),
    )


def public() -> Row:
    phase8gi.verify(phase8gi.report())
    inputs = phase8ga._inventory()
    rows = pool.areas(inputs)
    return dict(
        prior_sha256=phase8gi.RESULT,
        feasibility=feasibility(inputs, rows),
        pool_search=pool.public(rows),
        external_inquiries_sent=0,
        reader_status_at_freeze="pending",
        new_reference_labels=0,
        independent_water_km2=0,
        new_split_assignments=0,
        reinstated_passes=0,
        test_access=False,
        detector_run=False,
        regional_scoring=False,
    )


def _uploads(raw: bytes) -> list[Row]:
    """Batches of 2026 daily files by upload day."""
    if hashlib.sha256(raw).hexdigest() != YEAR:
        raise ValueError("Changed NOAA year listing")
    page = ET.fromstring(raw)
    if page.findtext("NextMarker"):
        raise ValueError("Incomplete NOAA year listing")
    batches: dict[str, list[date]] = {}
    for blob in page.iter("Blob"):
        name = blob.findtext("Name", "")
        day = date.fromisoformat(name.split("ais-")[-1].removesuffix(".csv.zst"))
        stamp = parsedate_to_datetime(blob.findtext("Properties/Last-Modified", ""))
        batches.setdefault(stamp.date().isoformat(), []).append(day)
    return [
        dict(
            uploaded=key,
            first_day=min(v).isoformat(),
            last_day=max(v).isoformat(),
            files=len(v),
            days_after_last=(date.fromisoformat(key) - max(v)).days,
        )
        for key, v in sorted(batches.items())
    ]


def contacts(inputs: dict[str, Row]) -> Row:
    """Aggregate counts only. No identity or position leaves this function."""
    areas = phase8ga._benchmark(inputs)[1] + [
        r for r in phase8ga._reserved(inputs)[1] if r["collection"] == phase8ga.TRANSFER
    ]
    supports = phase8gc_size._supports()
    moving = [
        r for r in supports if r["moving"] and r["spans"] and r["displacement_moving"]
    ]

    def _inside(records: list[Row], split: str) -> Row:
        hits = {
            (m["group"], m["mmsi"])
            for m in records
            for a in areas
            if a["split"] == split
            and a["acquisition_group"] == m["group"]
            and shape(a["geometry"]).covers(Point(m["lon"], m["lat"]))
        }
        return dict(contacts=len(hits), identities=len({k for _, k in hits}))

    return dict(
        timed_contacts=len(supports),
        motion_qualified=len(moving),
        motion_identities=len({r["mmsi"] for r in moving}),
        motion_identities_with_canadian_prefix=len(
            {r["mmsi"] for r in moving if r["mmsi"].startswith("316")}
        ),
        inside_validation=dict(
            all=_inside(supports, "validation"), moving=_inside(moving, "validation")
        ),
        inside_training=dict(
            all=_inside(supports, "train"), moving=_inside(moving, "train")
        ),
        inside_test=_inside(supports, "test"),
    )


def local() -> Row:
    inputs = phase8ga._inventory()
    return dict(
        october=october.recheck(SNAPSHOT, INDEX, LISTING),
        noaa_uploads=_uploads(read_metadata(SNAPSHOT / "year.xml")),
        contacts=contacts(inputs),
        pool_search=pool.screen(pool.areas(inputs)),
    )


def report(*, private: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8gj.v1", public=public())
    if private:
        result["local"] = local()
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT:
        raise ValueError("Changed frozen feasibility evidence")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed feasibility inputs or results")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true", help="Check frozen evidence")
    parser.add_argument(
        "--local", action="store_true", help="Replay private and cached inputs offline"
    )
    args = parser.parse_args()
    result = report(private=args.local)
    if not args.verify:
        print(json.dumps(result, sort_keys=True, indent=2, allow_nan=False))
        return
    verify(result)
    print(
        "Verified feasibility, pool searches, contacts and NOAA snapshots"
        if args.local
        else "Verified the public feasibility evidence"
    )
    if args.local:
        print(_json(phase8ge._review(phase8ge._handoff())).decode(), end="")


if __name__ == "__main__":
    main()
