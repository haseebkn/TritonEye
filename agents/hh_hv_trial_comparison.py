"""Spatial agreement with provisional reviews on a fixed candidate population.

Every arm is independently paired against all in-support classes. Routing
a peak away from the shortlist can free a different partner. Do not read
these exploratory counts as labels, precision, recall or vessel identity.
"""

from __future__ import annotations

import math
from collections import Counter
from typing import Any

from agents import hh_hv_blind_return as blind
from agents import hh_hv_metrics as metrics
from agents import hh_hv_review_audit

audit = hh_hv_review_audit

Row = dict[str, Any]
SHORTLIST = frozenset(("harbour_review", "open_priority", "open_review"))
ROUTES = SHORTLIST | {
    "likely_clutter",
    "navigation_aid",
    "fixed_infrastructure",
    "withheld",
}
RADII = (metrics.RADIUS_PX, 3)
ARMS = ("baseline_raw", "baseline_kept", "union", "shortlist")


def _original() -> dict[str, Row]:
    """Read the pinned eight-window return without executing its analysis."""
    review, rows, queue = audit._read()
    audit._verify_review(review, rows, queue)
    result: dict[str, Row] = {
        w["id"]: {"coverage": "full", "objects": []} for w in review["windows"]
    }
    for r in rows:
        x, y = int(r["x"]), int(r["y"])
        inside = 30 <= x < 482 and 30 <= y < 482
        if r["in_support"] != str(inside) or r["final_class"] not in blind.CLASSES:
            raise ValueError("Invalid provisional class or support")
        result[r["image_id"]]["objects"].append(
            {
                "object_id": r["object_id"],
                "center_xy": [x, y],
                "in_support": inside,
                "classification": r["final_class"],
                "confidence": r["confidence"],
            }
        )
    return result


def _receipts(review: dict[str, Row]) -> Row:
    """Require an intact, single return from hh_hv_blind_return.load_review."""
    seen: set[str] = set()
    receipts = set()
    for key, w in review.items():
        if (
            w.get("id") != key
            or w.get("provisional") is not True
            or w.get("blind_to_predictions") is not True
            or w.get("accuracy_truth_admitted") is not False
            or w.get("independent_review") is not False
            or w.get("verified_empty", False) is not None
            or w.get("coverage") not in ("full", "partial", "unreadable")
            or not isinstance(w.get("objects"), list)
            or (w["coverage"] == "unreadable" and w["objects"])
        ):
            raise ValueError("Expected a provisional blind return")
        blind._objects(w["objects"], seen)
        receipts.add((w["manifest_sha256"], w["review_sha256"]))
    if len(receipts) != 1:
        raise ValueError("Mixed or missing blind return")
    manifest, review_sha = receipts.pop()
    return {"manifest_sha256": manifest, "review_sha256": review_sha}


def _arms(peaks: list[Row]) -> dict[str, list[Row]]:
    for p in peaks:
        metrics._point(p["peak_pixel_xy"])
        if (
            p["origin"] not in ("baseline", "adaptive")
            or p["route"] not in ROUTES
            or type(p["shoreline"]["keep"]) is not bool
        ):
            raise ValueError("Unrecognized candidate provenance or decision")
    raw = [p for p in peaks if p["origin"] == "baseline"]
    return {
        "baseline_raw": raw,
        "baseline_kept": [p for p in raw if p["shoreline"]["keep"]],
        "union": peaks,
        "shortlist": [p for p in peaks if p["route"] in SHORTLIST],
    }


def _tally(
    arm: Row, peaks: list[Row], objects: list[Row], radius: int
) -> dict[int, Row]:
    pairs = audit._pairs(peaks, objects, radius)
    assigned = {j: peaks[i] for i, j in pairs.items()}
    arm["candidates"] += len(peaks)
    arm["paired"] += len(pairs)
    arm["unpaired"] += len(peaks) - len(pairs)
    for j, r in enumerate(objects):
        key = "paired_by_class" if j in assigned else "unpaired_by_class"
        arm[key][r["classification"]] += 1
    for i, p in enumerate(peaks):
        key = "paired_by_route" if i in pairs else "unpaired_by_route"
        arm[key][p["route"]] += 1
    return assigned


def _diagnostic(obj: Row, matches: dict[str, dict[int, Row]], j: int) -> Row:
    result: Row = {}
    for arm, assignment in matches.items():
        peak = assignment.get(j)
        if peak is None:
            result[arm] = None
            continue
        xy = peak["peak_pixel_xy"]
        result[arm] = {
            "xy": xy,
            "distance_px": round(math.dist(obj["xy"], xy), 3),
            "origin": peak["origin"],
            "route": peak["route"],
            "shoreline_keep": peak["shoreline"]["keep"],
            "clutter_reason": peak["clutter"].get("reason"),
            "aid_id": peak["aid"].get("id"),
        }
    old, new = result["baseline_kept"], result["shortlist"]
    if old and new:
        result["change"] = "same_peak" if old["xy"] == new["xy"] else "reassigned"
        result["shift_px"] = round(math.dist(old["xy"], new["xy"]), 3)
    elif old or new:
        result["change"] = "new_pair" if new else "lost_pair"
    else:
        result["change"] = "unpaired_both"
    return result


def compare(windows: dict[str, list[Row]], review: dict[str, Row] | None = None) -> Row:
    """Compare either the original windows or one prechecked anonymous return.

    Pass exactly the returned image IDs. The summary omits locations and
    identifiers. Keep cases private. Unreadable or partially reviewed windows
    never enter the pairing population, even if candidates were generated.
    """
    if review is None:
        review = _original()
        sources = {
            "review_sha256": audit.FILES["claude_annotations.json"],
            "candidates_sha256": audit.FILES["claude_candidates.csv"],
        }
    else:
        sources = _receipts(review)
    if not windows or windows.keys() != review.keys():
        raise ValueError("Require the entire reviewed window set")
    totals = {
        str(radius): {
            name: {
                "candidates": 0,
                "paired": 0,
                "unpaired": 0,
                "paired_by_class": Counter(),
                "unpaired_by_class": Counter(),
                "paired_by_route": Counter(),
                "unpaired_by_route": Counter(),
            }
            for name in ARMS
        }
        for radius in RADII
    }
    coverage = Counter(w["coverage"] for w in review.values())
    classes: Counter[str] = Counter()
    outside = 0
    excluded = 0
    cases = []
    for key, w in review.items():
        if w["coverage"] != "full":
            excluded += len(windows[key])
            continue
        objects = [{**o, "xy": o["center_xy"]} for o in w["objects"] if o["in_support"]]
        outside += len(w["objects"]) - len(objects)
        classes.update(o["classification"] for o in objects)
        arms = _arms(windows[key])
        assignments = {
            str(radius): {
                name: _tally(totals[str(radius)][name], peaks, objects, radius)
                for name, peaks in arms.items()
            }
            for radius in RADII
        }
        for j, obj in enumerate(objects):
            if obj["classification"] in audit.FOCUS:
                cases.append(
                    {
                        "image_id": key,
                        "object_id": obj["object_id"],
                        "xy": obj["xy"],
                        "classification": obj["classification"],
                        "confidence": obj["confidence"],
                        "by_radius": {
                            radius: _diagnostic(obj, matched, j)
                            for radius, matched in assignments.items()
                        },
                    }
                )
    return {
        "summary": {
            "status": (
                "provisional_spatial_agreement_only"
                if coverage["full"]
                else "no_full_windows"
            ),
            "accuracy_truth_admitted": False,
            **sources,
            "coverage": dict(coverage),
            "excluded_candidates": excluded,
            "review_in_support": dict(classes),
            "review_outside_support": outside,
            "by_radius": totals,
        },
        "cases": cases,
    }
