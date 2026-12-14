"""Prospective, track-selected M184 localization check using frozen HH/HV peaks."""

import argparse
import hashlib
import io
import json
import math
import sys
from pathlib import Path
from typing import Any

import numpy as np

from agents import m184_motion, navigation_intake
from agents.artifacts import REPO_ROOT, digest
from agents.azimuth_motion import compare
from agents.hh_hv_candidates import CONFIG_SHA256, frozen_settings, generate
from agents.hh_hv_shoreline import locate, screen_points
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

Row = dict[str, Any]
PLAN = "434197bad8ffbadb0701ad5835b485ece38e2738d124c7e8d84807b0baaef949"
SOURCE = "ffbe5deec8f8da1cc6e55115ff6c932da0c2b3ba4bfc43decf793a18a1796ac4"
INTAKE = navigation_intake.OUTPUT / "M184"
OUTPUT = ROOT / "m184_check"


def plan() -> Row:
    """Predict from the independent navigation series before any pixel access."""
    timing, prediction = m184_motion.preflight()
    record = {
        "timing": timing,
        "prediction": prediction,
        "primary_radius_m": 100,
        "sensitivity_radii_m": [50, 150, 250],
        "unit": "eight-connected peak",
        "association": "unique open water in primary radius only",
        "version": 1,
    }
    if digest(record) != PLAN:
        raise ValueError("Changed navigation estimate or matching protocol")
    return record


def evaluate(record: Row, window: list[int], rows: list[Row]) -> Row:
    """Test uniqueness with unrounded distances. Do not pick a winner in a tie."""
    timing = record["timing"]
    pred = record["prediction"]
    x, y, w, h = window
    ref = timing["pixel"] - x, timing["line"] - y
    (model,) = [
        m
        for m in pred["models"]
        if m["velocity_half_window_s"] == pred["primary_half_window_s"]
    ]
    target = ref[0], ref[1] + model["shift_rows"]
    radii = sorted([record["primary_radius_m"], *record["sensitivity_radii_m"]])
    if (w, h) != (512, 512) or not all(
        30 + max(radii) / 10 <= v <= 481 - max(radii) / 10 for v in target
    ):
        raise ValueError("Navigation comparison lacks complete detector support")
    distances = []
    for peak in rows:
        a, b = peak["peak_pixel_xy"]
        if any(type(v) is not int or not 30 <= v <= 481 for v in (a, b)):
            raise ValueError("Invalid peak position")
        keep = peak["shoreline"]["keep"]
        if type(keep) is not bool:
            raise ValueError("Missing shoreline decision")
        distances.append((math.dist((a, b), target) * 10, keep, peak))
    by_radius = {
        str(r): sum(d <= r and kept for d, kept, _ in distances) for r in radii
    }
    near = [p for d, k, p in distances if k and d <= record["primary_radius_m"]]
    result = (
        "no_peak_in_gate"
        if not near
        else "ambiguous"
        if len(near) > 1
        else "unique_peak_in_gate"
    )
    return {
        "decision": result,
        "primary_radius_m": record["primary_radius_m"],
        "all_peaks": len(rows),
        "open_water_peaks": sum(k for _, k, _ in distances),
        "open_water_peaks_by_radius_m": by_radius,
        "excluded_inside_primary": sum(
            not k and d <= record["primary_radius_m"] for d, k, _ in distances
        ),
        "unique_peak_offset": compare(pred, tuple(near[0]["peak_pixel_xy"]), ref, 10)
        if len(near) == 1
        else None,
        "nearest_open_water_m": min(
            (round(d, 1) for d, k, _ in distances if k), default=None
        ),
    }


def assess(*, verify: bool = False) -> tuple[Row, Row]:
    protocol = plan()
    receipt = INTAKE / f"plan-{PLAN}.json"
    if not verify:
        publish_once(receipt, _json(protocol))
    if read_metadata(receipt) != _json(protocol):
        raise ValueError("M184 protocol record changed")
    source = INTAKE / "runs" / SOURCE
    public = json.loads(
        read_metadata(REPO_ROOT / "docs/evidence/navigation_intake_m184_20261212.json")
    )
    private = json.loads(read_metadata(source / "private.json"))
    if (
        digest(public) != SOURCE
        or digest(private) != public["private_evidence_sha256"]
        or read_metadata(source / "public_summary.json") != _json(public)
        or public["bands"] != ["HH", "HV"]
        or public["split_assigned"] is not False
        or not public["guard"]["water"]["water_eligible"]
        or any(c["valid_pixels"] != 512**2 for c in public["calibration"].values())
    ):
        raise ValueError("Unverified M184 input")
    timing, prediction = m184_motion.estimate(private)
    if timing != protocol["timing"] or prediction != protocol["prediction"]:
        raise ValueError("Track mismatch")
    blob = read_metadata(source / "sigma0.npy", 3 * 1024**2)
    values = np.load(io.BytesIO(blob), allow_pickle=False)
    if (
        values.shape != (2, 512, 512)
        or values.dtype != np.dtype("<f4")
        or hashlib.sha256(values.tobytes()).hexdigest() != public["sigma0_sha256"]
    ):
        raise ValueError("Unverified M184 radiometry")
    settings, _ = frozen_settings()
    rows, support = generate(values, polarizations=("HH", "HV"), settings=settings)
    if support["evaluated_pixels"] != 452**2:
        raise ValueError("Incomplete detection coverage")
    window = private["window"]
    xml = read_metadata(INTAKE / "annotation/iw-hh.xml")
    if (
        hashlib.sha256(xml).hexdigest()
        != private["source_sha256"]["annotation/iw-hh.xml"]
    ):
        raise ValueError("M184 location grid changed")
    locations = [
        locate(
            xml, window[1] + r["peak_pixel_xy"][1], window[0] + r["peak_pixel_xy"][0]
        )
        for r in rows
    ]
    for row, status in zip(rows, screen_points(locations), strict=True):
        row["shoreline"] = status
    result = evaluate(protocol, window, rows)
    evidence = {
        "protocol": protocol,
        "intake": SOURCE,
        "support": support,
        "peaks": rows,
        "locations": locations,
    }
    return {
        "schema": "tritoneye.m184_localization.v1",
        "study": "one_track_selected_window",
        "intake": SOURCE,
        "protocol_sha256": PLAN,
        "detector_config_sha256": CONFIG_SHA256,
        "private_evidence_sha256": digest(evidence),
        "prediction": prediction,
        "comparison": result,
        "independent_track_observations": 1,
        "exhaustive_vessel_inventory": False,
        "radar_identity_confirmed": False,
        "labels_admitted": 0,
        "precision": None,
        "recall": None,
        "operational_alerts": 0,
    }, evidence


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--verify", type=Path)
    group.add_argument(
        "--plan",
        action="store_true",
        help="Freeze the public track forecast before decoding either band",
    )
    args = parser.parse_args(argv)
    try:
        if args.plan:
            publish_once(INTAKE / f"plan-{PLAN}.json", _json(plan()))
            print(json.dumps({"plan": PLAN}))
            return 0
        report, evidence = assess(verify=bool(args.verify))
        key = digest(report)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Localization report differs")
        for name, obj in (("private", evidence), ("public_summary", report)):
            path = OUTPUT / key / (name + ".json")
            if args.verify:
                if read_metadata(path) != _json(obj):
                    raise ValueError("Cached result mismatch")
            else:
                publish_once(path, _json(obj))
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "comparison": report["comparison"],
                }
            )
        )
        return 0
    except (ValueError, TypeError, OSError, ArithmeticError, KeyError, IndexError) as e:
        print(f"Localization incomplete ({e})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
