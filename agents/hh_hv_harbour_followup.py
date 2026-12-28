"""Retrospective spatial checks for three provisional A01 observations.

Use the completed registration and *all* peaks on each date. A repeat
describes pixel proximity only. The diagnostic has no role in routing.
"""

from __future__ import annotations

import hashlib
import math
from collections import Counter
from typing import Any

from agents import hh_hv_blind_return as blind
from agents import hh_hv_persistence
from agents import hh_hv_review_audit as audit
from agents import hh_hv_trial as trial
from agents.artifacts import digest
from agents.hh_hv_persistence import MATCH_PX, CoastalPass, Point
from agents.public_cache import read_metadata

persistence = hh_hv_persistence

Row = dict[str, Any]
REVIEW_SHA256 = "58055187e985460b836bf84e14f92ed3a0d3b1e3ee226c72a7d25d3e4ade157b"
CASES = ("A01-01", "A01-07", "A01-08")


def _anchors(original: CoastalPass) -> list[Row]:
    """Pair the complete frozen shortlist before selecting the three cases."""
    report, windows = persistence._load("fresh", persistence.FRESH)
    source = report["source_receipt"]["windows"]["A01"]
    if (
        original.key != "A01"
        or original.scene["acquisition_group"] != source["acquisition_group"]
        or persistence._day(original.scene).isoformat() != source["start_utc"][:10]
        or hashlib.sha256(original.image.tobytes()).hexdigest()
        != report["windows"]["A01"]["sigma0_sha256"]
        or digest(original.peaks) != digest(windows["A01"])
    ):
        raise ValueError("Expected frozen A01 crop and peaks")
    body = read_metadata(trial.OUTPUT / "claude_review_v2.json")
    if hashlib.sha256(body).hexdigest() != REVIEW_SHA256:
        raise ValueError("Changed blind V2 return")
    (review,) = [w for w in blind._parse(body)["windows"] if w["id"] == "A01"]
    objects = [
        {**obj, "xy": obj["center_xy"]}
        for obj in review["objects"]
        if obj["in_support"]
    ]
    rows = original.peaks
    indices = [i for i, p in enumerate(rows) if p["route"] in trial.SHORTLIST]
    matches = audit._pairs([rows[i] for i in indices], objects, MATCH_PX)
    pairs = {
        objects[j]["object_id"]: {
            "object_id": objects[j]["object_id"],
            "classification": objects[j]["classification"],
            "original_index": indices[i],
            "original_xy": rows[indices[i]]["peak_pixel_xy"],
        }
        for i, j in matches.items()
    }
    if not pairs.keys() >= set(CASES):
        raise ValueError("Incomplete frozen A01 matches")
    return [pairs[k] for k in CASES]


def _complete(xy: Point, shift: Point = (0, 0)) -> bool:
    x0, y0, x1, y1 = trial.metrics.SUPPORT
    return (
        x0 + MATCH_PX <= xy[0] + shift[0] < x1 - MATCH_PX
        and y0 + MATCH_PX <= xy[1] + shift[1] < y1 - MATCH_PX
    )


def _checks(
    old: CoastalPass, new: CoastalPass, anchors: list[Row], registration: Row
) -> list[Row]:
    status = registration["status"]
    if status in {"unregistered", "duplicate_image", "incomplete_support"}:
        return [{**a, "status": status} for a in anchors]
    # Registration was computed with the later image as the source.
    dx, dy = registration["reverse_shift_xy"]
    u, v = registration["shift_xy"]
    if (
        status != "aligned"
        or any(type(n) is not int for n in (dx, dy, u, v))
        or math.hypot(dx + u, dy + v) > 2
    ):
        raise ValueError("Inconsistent A01 registration")
    left = [trial.metrics._point(r["peak_pixel_xy"]) for r in old.peaks]
    right = [trial.metrics._point(r["peak_pixel_xy"]) for r in new.peaks]
    forward = persistence._links(left, right, (dx, dy))
    reverse = persistence._links(right, left, (u, v))
    checks = []
    for anchor in anchors:
        i = anchor["original_index"]
        candidates = sorted(forward[i])
        detail = {**anchor, "candidate_indices": candidates}
        if not _complete(left[i]) or not _complete(left[i], (dx, dy)):
            detail["status"] = "incomplete_support"
        elif not candidates:
            detail["status"] = "no_repeat"
        elif len(candidates) != 1:
            detail["status"] = "ambiguous_match"
        else:
            j = candidates[0]
            detail["reverse_indices"] = sorted(reverse[j])
            if not _complete(right[j]) or not _complete(right[j], (u, v)):
                detail["status"] = "incomplete_support"
            elif reverse[j] != [i]:
                detail["status"] = "ambiguous_match"
            else:
                detail.update(
                    status="repeated_peak",
                    peak_pixel_xy=list(right[j]),
                    route=new.peaks[j]["route"],
                )
        checks.append(detail)
    return checks


def trace(
    original: CoastalPass, later: list[CoastalPass], result_by_key: dict[str, Row]
) -> tuple[Row, Row]:
    """Return public counts and a separate private per-observation audit."""
    anchors = _anchors(original)
    view = persistence._view(original.scene, "unassigned")
    day = persistence._day(original.scene)
    dates = {day}
    groups = {original.scene["acquisition_group"]}
    windows: Row = {}
    details: Row = {}
    totals: Counter[str] = Counter()
    for current in sorted(later, key=lambda c: persistence._day(c.scene)):
        stamp = persistence._day(current.scene)
        group = current.scene["acquisition_group"]
        if (
            current.key == original.key
            or current.key in windows
            or stamp <= day
            or stamp in dates
            or group in groups
            or persistence._view(current.scene, "unassigned") != view
        ):
            raise ValueError("Expected distinct later passes of the same view")
        groups.add(group)
        dates.add(stamp)
        (registration,) = [
            r
            for r in result_by_key[current.key]["registrations"]
            if r["source"] == original.key
        ]
        if registration["date"] != day.isoformat():
            raise ValueError("Registration refers to the wrong A01 date")
        checks = _checks(original, current, anchors, registration)
        details[current.key] = checks
        counts = Counter(r["status"] for r in checks)
        totals.update(counts)
        windows[current.key] = {
            "date": stamp.isoformat(),
            "registration": registration["status"],
            "counts": dict(counts),
            "by_class": {
                c: dict(
                    Counter(r["status"] for r in checks if r["classification"] == c)
                )
                for c in sorted({r["classification"] for r in checks})
            },
        }
    return {
        "original_window": original.key,
        "original_date": day.isoformat(),
        "radius_px": MATCH_PX,
        "cases": len(anchors),
        "totals": dict(totals),
        "windows": windows,
        "identity_established": False,
        "accuracy_truth_admitted": False,
    }, {"review_sha256": REVIEW_SHA256, "windows": details}
