"""Paired HH/HV candidate validation on the frozen transfer collection.

Only the eight development-validation windows are eligible. The existing
annotations admit no accuracy truth. A separate, pinned, exhaustive blind
review is required even to estimate development precision and recall.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from scipy.optimize import linear_sum_assignment
from scipy.spatial.distance import cdist

from agents.artifacts import REPO_ROOT, digest
from agents.baseline_statistics import binomial_interval
from agents.hh_hv_development import SEAL, _release
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

Row = dict[str, Any]
Point = tuple[int, int]
EVIDENCE = REPO_ROOT / "docs/evidence"
DEVELOPMENT = "0147f1f621d9c87e7e5beec196353cf58f0bf6963edd976730aef69e91456de4"
SHORE = "e45d3524c40759ada79c0edf43976b120cdd543735a27a1e40f3ccfbd3b77617"
REGISTER = "8589e80a71a42ec4450cd8dbd4787a0fb7ccee45d3a5e409ad0623bf96532865"
RADIUS_PX = 10
SUPPORT = [30, 30, 482, 482]  # Half-open native coordinates, zero-based.


def _point(value: Any) -> Point:
    if (
        not isinstance(value, list)
        or len(value) != 2
        or any(type(x) is not int or not 30 <= x < 482 for x in value)
    ):
        raise ValueError("Expected a native pixel centre in evaluated support")
    return value[0], value[1]


def _assignment(
    peaks: list[Point], references: list[Point], radius: int = RADIUS_PX
) -> tuple[dict[int, int], int]:
    """Maximize matches within the closed gate, then minimize total distance."""
    n, m = len(peaks), len(references)
    if type(radius) is not int or radius < 0:
        raise ValueError("Expected nonnegative integer pairing radius")
    if n * m > 4_000_000:
        raise ValueError("Excessive per-window assignment matrix")
    pairs: dict[int, int] = {}
    contested = 0
    if n and m:
        distance = cdist(peaks, references)
        valid = distance <= radius
        # Every assignment has min(n,m) pairs. One forbidden edge costs more
        # than all legal distances combined, so it cannot displace a legal TP.
        distance[~valid] = min(n, m) * radius + 1
        rows, cols = linear_sum_assignment(distance)
        pairs = {int(i): int(j) for i, j in zip(rows, cols, strict=True) if valid[i, j]}
        contested = int(
            (
                (valid.sum(axis=1) > 1) | valid[:, valid.sum(axis=0) > 1].any(axis=1)
            ).sum()
        )
    return pairs, contested


def _match(peaks: list[Point], truth: list[Point]) -> Row:
    pairs, contested = _assignment(peaks, truth)
    tp = len(pairs)
    return {
        "tp": tp,
        "fp": len(peaks) - tp,
        "fn": len(truth) - tp,
        "contested_candidates": contested,
    }


def _summary(results: list[Row]) -> Row:
    """Pool counts, never average ratios or replace an undefined ratio by zero."""
    total = {
        k: sum(row[k] for row in results)
        for k in ("tp", "fp", "fn", "contested_candidates")
    }
    tp = total["tp"]
    predictions, vessels = tp + total["fp"], tp + total["fn"]
    return {
        **total,
        "predictions": predictions,
        "vessels": vessels,
        "precision": tp / predictions if predictions else None,
        "recall": tp / vessels if vessels else None,
        "precision_ci95_conditional": binomial_interval(tp, predictions),
        "recall_ci95_conditional": binomial_interval(tp, vessels),
    }


def _index(rows: list[Row]) -> dict[str, Row]:
    result = {row["id"]: row for row in rows}
    if len(result) != len(rows):
        raise ValueError("Duplicate window")
    return result


def review_template() -> Row:
    """A detector-blind review inventory. No predictions or prior labels."""
    collection, reservation, _ = _release()
    scenes = {s["product_id"]: s for s in reservation["scenes"]}
    windows = []
    for area in collection["areas"]:
        scene = scenes[area["product_id"]]
        if area["split"] != scene["split"] or area["split"] not in (
            "train",
            "validation",
        ):
            raise ValueError("Unexpected split")
        if area["split"] == "validation":
            windows.append(
                {
                    "id": area["id"],
                    "split": area["split"],
                    "product_id": area["product_id"],
                    "acquisition_time": area["acquisition_time"],
                    "source_chip_sha256": area["chip"]["sha256"],
                    "support_xyxy": SUPPORT.copy(),
                    "annotation_complete": False,
                    "unresolved_count": None,
                    "verified_empty": None,
                    "vessels": [],
                }
            )
    if len(_index(windows)) != 8:
        raise ValueError("Missing validation windows")
    return {
        "schema": "tritoneye.hh_hv_review.v1",
        "collection_seal_sha256": SEAL,
        "annotation_scope": "exhaustive_vessels_on_evaluated_support",
        "source_kind": "independent_sar_review",
        "source": "",
        "licence": "",
        "annotator": "",
        "reviewer": "",
        "qualifications": "",
        "independent_review": False,
        "blind_to_predictions": False,
        "accuracy_truth_admitted": False,
        "windows": windows,
    }


def _truth(review: Row, template: Row) -> dict[str, list[Point]]:
    """Validate the new release without changing the original ignored labels."""
    if (
        set(review) != set(template)
        or any(
            review[k] != template[k]
            for k in (
                "schema",
                "collection_seal_sha256",
                "annotation_scope",
                "source_kind",
            )
        )
        or any(
            review[k] is not True
            for k in (
                "independent_review",
                "blind_to_predictions",
                "accuracy_truth_admitted",
            )
        )
        or any(
            not isinstance(review[k], str) or not review[k].strip()
            for k in ("source", "licence", "annotator", "reviewer", "qualifications")
        )
        or review["annotator"].strip().casefold()
        == review["reviewer"].strip().casefold()
    ):
        raise ValueError("Independent exhaustive review and provenance required")
    rows = _index(review["windows"])
    expected = _index(template["windows"])
    if rows.keys() != expected.keys():
        raise ValueError("Require all validation windows and no other split")
    labels = {}
    for key, identity in expected.items():
        row = rows[key]
        vessels = row["vessels"]
        if (
            set(row) != set(identity)
            or any(
                row[k] != identity[k]
                for k in (
                    "split",
                    "product_id",
                    "acquisition_time",
                    "source_chip_sha256",
                    "support_xyxy",
                )
            )
            or row["annotation_complete"] is not True
            or type(row["unresolved_count"]) is not int
            or row["unresolved_count"] != 0
            or not isinstance(vessels, list)
            or row["verified_empty"] is not (not vessels)
        ):
            raise ValueError("Incomplete, unresolved or misaligned review")
        points = [_point(value) for value in vessels]
        if len(points) != len(set(points)):
            raise ValueError("Duplicate vessel centre")
        labels[key] = points
    return labels


def _private(name: str, public: Row) -> list[Row]:
    folder = ROOT / name / digest(public)
    obj = json.loads(read_metadata(folder / "private.json", 128 * 1024**2))
    if digest(obj) != public["private_evidence_sha256"]:
        raise ValueError("Altered candidate archive")
    rows: list[Row] = obj["windows"]
    return rows


def _paired(before: Row, after: Row) -> tuple[list[Point], list[Point]]:
    """The filtered arm can withhold a peak but cannot relocate or invent it."""
    if (
        before["id"] != after["id"]
        or before["split"] != "validation"
        or after["split"] != "validation"
        or before["support"]["evaluated_pixels"] != 452**2
        or before["support"]["candidate_count"] != len(before["candidates"])
    ):
        raise ValueError("Incomplete or mismatched validation area")
    raw, kept = [], []
    for old, new in zip(before["candidates"], after["candidates"], strict=True):
        point = _point(old["peak_pixel_xy"])
        keep = new["shoreline"]["keep"]
        if (
            point != _point(new["peak_pixel_xy"])
            or old["component"] != new["component"]
            or type(keep) is not bool
        ):
            raise ValueError("Shoreline decisions must use identical peaks")
        raw.append(point)
        if keep:
            kept.append(point)
    return raw, kept


def _pooled(scores: list[Row]) -> Row:
    raw, kept = (_summary([s[k] for s in scores]) for k in ("raw", "filtered"))
    return {
        "windows": len(scores),
        "raw": raw,
        "filtered": kept,
        "net_added_misses": kept["fn"] - raw["fn"],
    }


def _evaluate(
    development: Row, shore: Row, truth: dict[str, list[Point]] | None
) -> Row:
    before = _index(_private("hh_development", development))
    after = _index(_private("hh_shoreline", shore))
    collection, reservation, hashes = _release()
    scenes = {r["product_id"]: r for r in reservation["scenes"]}
    if before.keys() != after.keys() or before.keys() != hashes.keys():
        raise ValueError("Incomplete detector or shoreline population")
    results = []
    n = retained = 0
    for area in collection["areas"]:
        if area["split"] != "validation":
            continue
        key = area["id"]
        scene = scenes[area["product_id"]]
        row = before[key]
        if (
            row["sigma0_sha256"] != hashes[key]
            or row["window"] != area["window"]
            or row["acquisition_group"] != scene["acquisition_group"]
        ):
            raise ValueError("Detector is not bound to the reviewed window")
        raw, kept = _paired(row, after[key])
        n += len(raw)
        retained += len(kept)
        if truth is not None:
            results.append(
                {
                    "regime": row["regime"],
                    "epoch": scene["epoch"],
                    "geographic_group": scene["geographic_group"],
                    "platform": scene["name"][:3],
                    "relative_orbit": str(scene["relative_orbit_number"]),
                    "raw": _match(raw, truth[key]),
                    "filtered": _match(kept, truth[key]),
                }
            )
    if (
        n != development["by_split"]["validation"]["candidate_count"]
        or retained != shore["by_split"]["validation"]["kept"]
    ):
        raise ValueError("Validation counts differ from the public study")
    if truth is None:
        return {}
    return {
        "paired": _pooled(results),
        "strata": {
            field: {
                value: _pooled([r for r in results if r[field] == value])
                for value in sorted({r[field] for r in results})
            }
            for field in (
                "regime",
                "epoch",
                "geographic_group",
                "platform",
                "relative_orbit",
            )
        },
    }


def assess(
    review: Path | None = None, review_sha256: str | None = None, *, local: bool = False
) -> Row:
    template = review_template()
    development = json.loads(
        read_metadata(EVIDENCE / "hh_hv_development_20261212.json")
    )
    shore = json.loads(read_metadata(EVIDENCE / "hh_hv_shoreline_20261212.json"))
    register = read_metadata(EVIDENCE / "label_admission_v010.json")
    if (
        digest(development) != DEVELOPMENT
        or digest(shore) != SHORE
        or shore["development_run"] != DEVELOPMENT
        or hashlib.sha256(register).hexdigest() != REGISTER
    ):
        raise ValueError("Unrecognized validation evidence")
    ids = _index(template["windows"])
    admission = json.loads(register)
    inventory = [r for r in admission["inventory"] if r["area_id"] in ids]
    ignored = [r for r in admission["records"] if r["area_id"] in ids]
    if (
        len(inventory) != len(ids)
        or {r["area_id"] for r in inventory} != ids.keys()
        or any(r["annotation_completeness_verified"] is not False for r in inventory)
        or any(r["accuracy_truth_admitted"] is not False for r in ignored)
    ):
        raise ValueError("Recheck the original admission decision")
    if (review is None) != (review_sha256 is None):
        raise ValueError("A review and its expected SHA-256 must be supplied together")
    truth = None
    if review is not None:
        body = read_metadata(review)
        if hashlib.sha256(body).hexdigest() != review_sha256:
            raise ValueError("Unexpected review digest")
        truth = _truth(json.loads(body), template)
    outputs = _evaluate(development, shore, truth) if local or truth is not None else {}
    validation = shore["by_split"]["validation"]
    return {
        "schema": "tritoneye.hh_hv_metrics.v1",
        "status": "independent_review_required"
        if truth is None
        else "development_only",
        "scope": "HH/HV candidate detection on development validation support",
        "development_run": DEVELOPMENT,
        "shoreline_run": SHORE,
        "original_admission_sha256": REGISTER,
        "review_sha256": review_sha256,
        "validation_windows": len(ids),
        "validation_acquisitions": len({r["product_id"] for r in ids.values()}),
        "original_ignored_annotations_and_contexts": len(ignored),
        "independently_reviewed_windows": 0 if truth is None else len(truth),
        "evaluated_pixels": development["by_split"]["validation"]["evaluated_pixels"],
        "raw_candidates": validation["candidates"],
        "kept_candidates": validation["kept"],
        "match_radius_native_pixels": RADIUS_PX,
        "support_xyxy_half_open": SUPPORT.copy(),
        "paired": outputs.get("paired"),
        "strata": outputs.get("strata"),
        "operational_alerts": 0,
        "promotion_eligible": False,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--review-sha256")
    parser.add_argument(
        "--local", action="store_true", help="Check both private populations"
    )
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--template", type=Path)
    modes.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        if args.template:
            publish_once(args.template, _json(review_template()))
            return 0
        result = assess(args.review, args.review_sha256, local=args.local)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != digest(
            result
        ):
            raise ValueError("Published metrics differ from replay")
        print(_json(result).decode(), end="")
        return 0
    except (ValueError, TypeError, KeyError, OSError, IndexError) as error:
        print(f"HH/HV evaluation refused ({error}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
