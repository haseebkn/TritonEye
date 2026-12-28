"""Replay Phase 4 harbour triage on separate, development-only populations."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

from agents import hh_hv_aid_uncertainty as advisory
from agents import hh_hv_fresh, hh_hv_harbour_controls, hh_hv_repeats
from agents import hh_hv_persistence as temporal
from agents import hh_hv_trial as trial
from agents.artifacts import digest
from agents.bounded_publication import publish_bounded
from agents.public_cache import read_metadata
from agents.public_navigation import _json

controls = hh_hv_harbour_controls
fresh = hh_hv_fresh
repeats = hh_hv_repeats

Row = dict[str, Any]
SUMMARY = trial.metrics.EVIDENCE / "hh_hv_phase4_20261212.json"
PRIVATE = trial.OUTPUT / "phase4_v1.json"
# The private record is about 11 MiB. The summary stays under the shared limit.
PRIVATE_LIMIT = 32 * 1024**2
SUMMARY_LIMIT = 8 * 1024**2
ARGENTIA = ("A01", *repeats.SITES)
SWING_M = (0, 10, 20, 30)


def _argentia(meta: Row) -> Row:
    """Use the same fixed geographic centre for all unassigned terminal visits."""
    if (
        meta["center_lon_lat"] != list(fresh.ARGENTIA)
        or meta["bands"] != ["HH", "HV"]
        or any(type(v) is not int or v < 0 for v in meta["window"])
        or meta["window"][2:] != [512, 512]
        or type(meta["relative_orbit_number"]) is not int
        or meta["relative_orbit_number"] != 156
        or meta["orbit_direction"] != "DESCENDING"
        or meta["labels_admitted"] != 0
        or meta["training_approved"] is not False
    ):
        raise ValueError("Unexpected Argentia repeat geometry or release")
    return {
        "split": "unassigned",
        "acquisition_group": meta["acquisition_group"],
        "acquisition_time": meta["start_utc"],
        "geographic_group": "argentia",
        "polarizations": ["hh", "hv"],
        "orbit_direction": meta["orbit_direction"],
        "relative_orbit_number": meta["relative_orbit_number"],
        "rois": [
            {
                "regime": "coastal",
                "geometry": {"type": "Point", "coordinates": meta["center_lon_lat"]},
            }
        ],
    }


def _visit(meta: Row, image: trial.Image) -> trial.Scene:
    xml = read_metadata(Path(meta["annotation"]))
    if (
        hashlib.sha256(xml).hexdigest() != meta["source_sha256"]["annotation/iw-hh.xml"]
        or hashlib.sha256(image.tobytes()).hexdigest() != meta["sigma0_sha256"]
    ):
        raise ValueError("Argentia source changed after calibration")
    return image, xml, *meta["window"][:2]


def _replays() -> (
    tuple[dict[str, trial.Scene], dict[str, Row], dict[str, list[Row]], Row]
):
    """Use original predictions for the frozen coastal pairs and 2022 reference."""
    dev, old = temporal._load("development", temporal.DEVELOPMENT)
    v2, original = temporal._load("fresh", temporal.FRESH)
    images = {k: im for k, im in trial._development().items() if k.endswith("_coastal")}
    released, planned, _ = trial.dev._release()
    by_product = {s["product_id"]: s for s in planned["scenes"]}
    scenes = {
        r["id"]: by_product[r["product_id"]]
        for r in released["areas"]
        if r["id"] in images
    }
    peaks = {k: old[k] for k in images}
    if len(images) != 4 or any(
        hashlib.sha256(im[0].tobytes()).hexdigest()
        != dev["windows"][k]["sigma0_sha256"]
        or scenes[k]["split"] != "validation"
        for k, im in images.items()
    ):
        raise ValueError("Missing or changed original validation pair")
    meta, original_image = fresh.prepare("argentia")
    if {k: v for k, v in meta.items() if k != "annotation"} != v2["source_receipt"][
        "windows"
    ]["A01"]:
        raise ValueError("Changed 2022 reference")
    orbit = repeats._orbit(fresh.OUTPUT / "argentia", meta["product_name"])
    images["A01"] = _visit(meta, original_image)
    scenes["A01"] = _argentia({**meta, **orbit})
    peaks["A01"] = original["A01"]
    other, new_scenes = controls.load()
    receipts = {}
    for site in repeats.SITES:
        info, pixels = repeats.prepare(site)
        other[site] = _visit(info, pixels)
        new_scenes[site] = _argentia(info)
        receipts[site] = {k: v for k, v in info.items() if k != "annotation"}
    if (
        other.keys() != controls.CONTROLS.union(repeats.SITES)
        or images.keys() & other.keys()
    ):
        raise ValueError("Incomplete or overlapping populations")
    added, _ = trial.run(other)
    return images | other, scenes | new_scenes, peaks | added, receipts


def _aid_check(peaks: list[Row], scene: trial.Scene) -> Row:
    _, xml, x0, y0 = scene
    points = []
    for p in peaks:
        x, y = trial.metrics._point(p["peak_pixel_xy"])
        points.append(trial.coast.locate(xml, y0 + y, x0 + x))
    report = advisory.assess(peaks, points)
    report["summary"]["additional_by_buoy_swing_m"] = {
        str(m): advisory.assess(peaks, points, buoy_swing_m=m)["summary"]["advisory"]
        for m in SWING_M
    }
    return report


def _check_queues(peaks: list[Row], result: Row) -> None:
    """The temporal split must conserve every row, including duplicate records."""
    rows = [p for p in peaks if p["route"] in trial.SHORTLIST]
    retained = result["shortlist"]
    moved = result["suppressed"]
    if (
        Counter(map(digest, rows)) != Counter(map(digest, retained + moved))
        or any(p["route"] != temporal.HARBOUR for p in moved)
        or any(p["operational_alert"] is not False for p in peaks)
    ):
        raise ValueError("Harbour queue conservation or alert guard failed")


def _screen(
    images: dict[str, trial.Scene], scenes: dict[str, Row], peaks: dict[str, list[Row]]
) -> tuple[dict[str, temporal.CoastalPass], Row, Row]:
    if not images or not images.keys() == scenes.keys() == peaks.keys():
        raise ValueError("Incomplete harbour inputs")
    passes = {
        k: temporal.CoastalPass(k, scenes[k], im[0], peaks[k])
        for k, im in images.items()
    }
    private = {}
    summaries = {}
    for k, now in passes.items():
        split = now.scene["split"]
        history = [ref for ref in passes.values() if ref.scene["split"] == split]
        result = temporal.screen(now, history, split=split)
        _check_queues(now.peaks, result)
        aid = _aid_check(now.peaks, images[k])
        # Advisories are a second opinion. They do not replace a frozen route.
        private[k] = {**result, "aid_checks": aid["checks"], "peaks": now.peaks}
        summaries[k] = {
            "site": now.scene["geographic_group"],
            "split": split,
            "date": temporal._day(now.scene).isoformat(),
            "acquisition_group": now.scene["acquisition_group"],
            "sigma0_sha256": hashlib.sha256(now.image.tobytes()).hexdigest(),
            "predictions_sha256": digest(now.peaks),
            "routes": trial._counts(now.peaks)["routes"],
            "aids": aid["summary"],
            **temporal._summary(result),
        }
    return passes, private, summaries


def assess() -> tuple[Row, Row]:
    from agents import hh_hv_harbour_followup as followup

    images, scenes, peaks, receipts = _replays()
    passes, results, summaries = _screen(images, scenes, peaks)
    # Review data enter only this retrospective diagnostic, after all decisions.
    repeats_summary, detail = followup.trace(
        passes["A01"], [passes[k] for k in repeats.SITES], results
    )
    private = {"windows": results, "followup": detail}
    return {
        "schema": "tritoneye.hh_hv_phase4.v1",
        "sources": {
            "development": temporal.DEVELOPMENT,
            "original": temporal.FRESH,
            "repeats": repeats.INVENTORY_SHA256,
        },
        "new_imagery": receipts,
        "advisory_policy": advisory.policy(),
        "windows": summaries,
        "retrospective_followup": repeats_summary,
        "private_sha256": digest(private),
        "labels_admitted": 0,
        "accuracy_truth_admitted": False,
        "precision": None,
        "recall": None,
        "operational_alerts": 0,
        "promotion_eligible": False,
    }, private


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    summary, private = assess()
    for path, record, limit in (
        (PRIVATE, private, PRIVATE_LIMIT),
        (SUMMARY, summary, SUMMARY_LIMIT),
    ):
        if args.publish:
            publish_bounded(path, _json(record), limit)
        if (args.publish or args.verify) and json.loads(
            read_metadata(path, limit)
        ) != record:
            raise ValueError(f"Phase 4 replay mismatch in {path.name}")
    print(json.dumps(summary, sort_keys=True))


if __name__ == "__main__":
    main()
