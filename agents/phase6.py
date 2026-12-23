"""Offline VV/VH validation pilot. No test reads, model releases or AI truth."""

from __future__ import annotations

import argparse
import hashlib as hashlib
import io as io
import json
import sys
from collections import Counter
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_blind_pack, hh_hv_blind_return, phase5, phase6_scoring
from agents import hh_hv_metrics as metrics
from agents import navigation_amundsen as am
from agents.artifacts import digest
from agents.expansion_tracks import read_track
from agents.public_cache import publish_once
from agents.public_navigation import ROOT
from agents.public_navigation import _json as _json
from agents.track_geometry import distance_m

blind = hh_hv_blind_return
p5 = phase5
pack = hh_hv_blind_pack
scoring = phase6_scoring

Row = dict[str, Any]
COLLECTION = "d7845b99b355cf579c971690e51ce945a6836c7dd67f2d338363e045665db495"
AMUNDSEN = "1204ae25a89d48a699f56ee6203cab54e9deecc539f09f04accfd0a910b81d65"
OUTPUT = ROOT / "phase6" / COLLECTION
BANDS = ("VV", "VH")
# Only a later reviewed, version-controlled admission can enable scoring.
ADMITTED: dict[str, str] = {}


def select(windows: list[Row]) -> dict[str, Row]:
    selected = [w for w in windows if w["reservation"] == "validation"]
    if (
        len(selected) != 3
        or len({w["group"] for w in selected}) != 3
        or len({w["sha256"] for w in selected}) != 3
        or any(
            w["bands"] != list(BANDS)
            or w["site"] != "west"
            or not w["date"].startswith("2024-")
            or w["reason"] is not None
            or w["source_selection"] != "survey"
            for w in selected
        )
    ):
        raise ValueError("Unexpected validation cohort")
    return {
        f"A{i:02d}": w
        for i, w in enumerate(sorted(selected, key=lambda r: r["sha256"]), 1)
    }


def inputs() -> tuple[Row, Row]:
    receipt = p5._checked(p5.EVIDENCE / "phase5_complete.json", COLLECTION)
    index = p5._checked(
        p5.OUTPUT / "runs" / COLLECTION / "private.json", receipt["private_sha256"]
    )
    observations = p5._checked(
        p5.EVIDENCE / "phase5_observations_complete.json", receipt["observation_run"]
    )
    survey = p5._checked(
        p5.OUTPUT / "observations/runs" / receipt["observation_run"] / "private.json",
        observations["private_evidence_sha256"],
    )["survey"]
    selected = select(index["windows"])
    images = {}
    details = {}
    for key, w in selected.items():
        path = p5.OUTPUT / w["file"]
        public = p5._checked(path.with_name("public_summary.json"), w["run"])
        meta = p5._checked(
            path.with_name("private.json"), public["private_evidence_sha256"]
        )
        data = p5._read(path)
        if hashlib.sha256(data).hexdigest() != w["sha256"]:
            raise ValueError("Changed validation file")
        image = np.load(io.BytesIO(data), allow_pickle=False)
        if (
            image.dtype.str != "<f4"
            or image.shape != pack.SHAPE
            or hashlib.sha256(image.tobytes()).hexdigest() != w["sigma0_sha256"]
        ):
            raise ValueError("Invalid calibrated input")
        images[key] = image
        details[key] = {
            "window": w,
            "candidate": meta["candidate"],
            "context": survey[w["group"]],
        }
    return images, details


def template(details: Row) -> Row:
    return {
        "schema": "tritoneye.phase6_reference.v1",
        "collection_seal_sha256": COLLECTION,
        "annotation_scope": "exhaustive_vessels_on_evaluated_support",
        "source_kind": "independent_sar_review",
        "annotator": "",
        "reviewer": "",
        "qualifications": "",
        "source": "",
        "licence": "",
        "independent_review": False,
        "blind_to_predictions": False,
        "accuracy_truth_admitted": False,
        "windows": [
            {
                "id": key,
                "split": "validation",
                "product_id": r["window"]["group"],
                "acquisition_time": r["candidate"]["start_utc"],
                "source_chip_sha256": r["window"]["sha256"],
                "support_xyxy": list(pack.SUPPORT),
                "annotation_complete": False,
                "unresolved_count": None,
                "verified_empty": None,
                "vessels": [],
            }
            for key, r in details.items()
        ],
    }


def screen(samples: dict[datetime, Any], interval: tuple[Any, Any], hit: Row) -> str:
    start, end = interval
    fixes = [
        samples.get(start + timedelta(seconds=i))
        for i in range(int((end - start).total_seconds()) + 1)
    ]
    if not all(fixes):
        return "navigation_gap"
    # Conservative envelope around the survey anchor, not a pixel match.
    nearest = min(distance_m(hit["lon"], hit["lat"], f.lon, f.lat) for f in fixes)  # type: ignore[union-attr]
    return "within_15km_review_only" if nearest <= 15000 else "outside_15km"


def crosscheck(details: Row) -> Row:
    intervals = {
        k: am._interval(v["candidate"]["catalogue_record"]) for k, v in details.items()
    }
    fixes, track = read_track("MSM129_2", list(intervals.values()))
    merian = {f.time: f for f in fixes}
    evidence = p5._checked(p5.EVIDENCE / "navigation_amundsen_20261212.json", AMUNDSEN)
    queries = p5._checked(
        am.OUTPUT / "runs" / AMUNDSEN / "private.json",
        evidence["private_evidence_sha256"],
    )["queries"]
    records = am._catalogue()[1]
    checks = {}
    for key, entry in details.items():
        hit = entry["candidate"]
        day = entry["window"]["date"].replace("-", "")
        status = "no_overlapping_excerpt"
        if day in queries:
            data = p5._read(am.OUTPUT / (day + ".csv"))
            if hashlib.sha256(data).hexdigest() != queries[day]["csv_sha256"]:
                raise ValueError("Changed navigation excerpt")
            start, end, _ = am._query(records[day])
            samples, _ = am._navigation(data, start, end)
            status = screen(
                {t: f for t, (f, _) in samples.items()}, intervals[key], hit
            )
        context = entry["context"]
        checks[key] = {
            "merian": screen(merian, intervals[key], hit),
            "amundsen": status,
            "ais_file": context["ais_day_on_disk"],
            "optical_items": context["optical"]["items"],
        }
    return {
        "windows": checks,
        "track_sha256": track["archive_sha256"],
        "amundsen_run": AMUNDSEN,
    }


def assess(predictions: Row, reference: Row, truth_path: Path | None) -> Row:
    stats = None
    if truth_path is not None:
        raw = p5._read(truth_path)
        if (
            ADMITTED.get(digest({"template": reference, "predictions": predictions}))
            != hashlib.sha256(raw).hexdigest()
        ):
            raise ValueError("No independent admission for this reference and baseline")
        stats = scoring.score(predictions, blind._parse(raw), reference)
    return {
        "metrics": stats,
        "accuracy_truth_admitted": stats is not None,
        "status": (
            "withheld_no_exhaustive_reference"
            if stats is None
            else "conditional_validation_only"
        ),
        "geographic_blocks": 1,
        "regional_accuracy_accepted": False,
        "training_approved": False,
        "operational_release": False,
    }


def compare(review: Row, predictions: Row) -> Row:
    """Summarize provisional annotations without assigning truth or error labels."""
    if not review or review.keys() != predictions.keys():
        raise ValueError("Review and baseline windows differ")
    counts: Counter[str] = Counter()
    all_objects: Counter[str] = Counter()
    supported: Counter[str] = Counter()
    for key, row in review.items():
        counts[row["coverage"]] += 1
        counts["empty_status_unknown"] += int(row["verified_empty"] is None)
        all_objects.update(o["classification"] for o in row["objects"])
        supported.update(o["classification"] for o in row["objects"] if o["in_support"])
        points = [
            tuple(o["center_xy"])
            for o in row["objects"]
            if o["in_support"]
            and o["classification"] in ("Probable vessel", "Possible vessel")
        ]
        counts["provisional_centres"] += len(points)
        counts["paired_centres"] += len(
            metrics._assignment(predictions[key], points)[0]
        )
    return {
        "review_sha256": next(iter(review.values()))["review_sha256"],
        "agreement_only": dict(counts),
        "objects": sum(all_objects.values()),
        "objects_in_support": sum(supported.values()),
        "classes": {
            c: {"all": all_objects[c], "in_support": supported[c]}
            for c in blind.CLASSES
        },
        "independent_review": False,
        "accuracy_truth_admitted": False,
    }


def run(
    folder: Path | None = None,
    review: Path | None = None,
    truth: Path | None = None,
    verify: Path | None = None,
) -> Row:
    if sum(x is not None for x in (folder, review, truth)) > 1 or (
        verify is not None and (folder is not None or truth is not None)
    ):
        raise ValueError("Only --review can be combined with --verify")
    images, details = inputs()
    reference = template(details)
    policy = {
        "collection": COLLECTION,
        "baseline": scoring.BASELINE,
        "support": list(pack.SUPPORT),
        "reference_template": digest(reference),
        "bands": list(BANDS),
        "split": "validation",
    }

    def save(name: str, data: Row) -> None:
        target = p5._target(OUTPUT, name)
        if verify is None and review is None and truth is None:
            publish_once(target, _json(data))
        if p5._read(target) != _json(data):
            raise ValueError("Changed Phase 6 record")

    save("protocol.json", policy)
    save("reference_template.json", reference)
    if folder is not None:
        manifest = pack.build(images, folder, bands=BANDS)
        save("pack.json", {"manifest_sha256": manifest})
    manifest = json.loads(p5._read(OUTPUT / "pack.json"))["manifest_sha256"]
    predictions = {k: scoring.detect(image) for k, image in images.items()}
    save("predictions.json", predictions)
    checks = crosscheck(details)
    save("observations.json", checks)
    rows = list(checks["windows"].values())
    public = {
        "schema": "tritoneye.phase6.v1",
        "collection": COLLECTION,
        "protocol_sha256": digest(policy),
        "manifest_sha256": manifest,
        "predictions_sha256": digest(predictions),
        "observations_sha256": digest(checks),
        "windows": len(rows),
        "test_windows_opened": 0,
        "baseline_candidates": sum(map(len, predictions.values())),
        "public_tracks": {
            s: dict(Counter(r[s] for r in rows)) for s in ("merian", "amundsen")
        },
        "ais_files": sum(r["ais_file"] for r in rows),
        "optical_items": sum(r["optical_items"] for r in rows),
        **assess(predictions, reference, truth),
    }
    if review is not None:
        sealed = p5._checked(p5.EVIDENCE / "phase6_validation.json", digest(public))
        returned = blind.load_review(review, sealed["manifest_sha256"], bands=BANDS)
        if {k: r["source_sha256"] for k, r in returned.items()} != {
            k: r["window"]["sha256"] for k, r in details.items()
        }:
            raise ValueError("Review pack differs from validation sources")
        public["provisional"] = compare(returned, predictions)
    if verify is not None:
        if p5._read(verify) != _json(public):
            raise ValueError("Phase 6 replay mismatch")
    else:
        name = "phase6_validation.json" if folder else None
        dest = (
            p5.EVIDENCE / name
            if name
            else OUTPUT / "runs" / digest(public) / "summary.json"
        )
        publish_once(p5._target(dest.parent, dest.name), _json(public))
    return public


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    for arg in ("prepare", "review", "truth"):
        mode.add_argument("--" + arg, type=Path)
    parser.add_argument(
        "--verify", type=Path, help="Replay a baseline or --review receipt"
    )
    a = parser.parse_args()
    if not any(vars(a).values()):
        parser.error("Choose --prepare, --review, --truth or --verify")
    try:
        print(json.dumps(run(a.prepare, a.review, a.truth, a.verify), sort_keys=True))
        return 0
    except (
        ValueError,
        KeyError,
        TypeError,
        OSError,
        IndexError,
        ArithmeticError,
    ) as exc:
        print(f"Phase 6 refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
