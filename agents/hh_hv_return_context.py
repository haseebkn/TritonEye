"""Retrospective public-source context for the two frozen V2 review matches.

The M184 track already determined the offshore crop. Neither a near-track
peak nor an aid distance is evidence of identity or an accuracy label.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
from typing import Any

from agents import hh_hv_aids, hh_hv_fresh, m184_motion, navigation_intake
from agents import hh_hv_trial as trial
from agents import m184_validation as check
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

aids = hh_hv_aids
fresh = hh_hv_fresh
intake = navigation_intake
motion = m184_motion

Row = dict[str, Any]
FRESH = "b7d9d3d259805027df1baad4a21828d5dcb0bb5b25fa1e939cbecb7e58007c2d"
RETURN = "fdde228ee269b0346505baa2e9fbe5ccfadb47446f74ff88afdd8f5dc598fdfa"


def _annotation(meta: Row, key: str) -> bytes:
    body = read_metadata(intake._target(fresh.OUTPUT / meta["site"], key))
    if hashlib.sha256(body).hexdigest() != meta["source_sha256"][key]:
        raise ValueError("Mismatched radar annotation")
    return body


def _stable_peak(cases: list[Row], image: str, label: str) -> Row:
    (case,) = [
        c for c in cases if c["image_id"] == image and c["classification"] == label
    ]
    matches = [
        case["by_radius"][radius][arm]
        for radius in ("3", "10")
        for arm in ("baseline_kept", "shortlist")
    ]
    if not all(
        p and p["origin"] == "baseline" and p["xy"] == matches[0]["xy"] for p in matches
    ):
        raise ValueError("No consistent baseline and shortlist pair")
    return matches[0]  # type: ignore[no-any-return]


def _argentia(meta: Row, peak: Row) -> Row:
    x, y, *_ = meta["window"]
    u, v = peak["xy"]
    point = locate(_annotation(meta, "annotation/iw-hh.xml"), y + v, x + u)
    dist, marker = min((aids._distance(*point, a), a.id) for a in aids._inventory())
    return {
        "nearest_charted_aid": marker,
        "distance_m": round(dist, 1),
        "frozen_radius_m": aids.RADIUS_M,
        "within_radius": dist <= aids.RADIUS_M,
        "historical_position_verified": False,
    }


def _offshore(meta: Row, rows: list[Row], peak: Row) -> Row:
    chosen = fresh._selection("ocean")
    hit = chosen["candidate"]
    if hit["product_id"] != meta["product_id"]:
        raise ValueError("Unexpected M184 overpass")
    roots, docs, hashes = [], [], {}
    for band in ("HH", "HV"):
        key = f"annotation/iw-{band.lower()}.xml"
        root, fields = motion._document(_annotation(meta, key), band, hit)
        roots.append(root)
        docs.append(fields)
        hashes[key] = meta["source_sha256"][key]
    doc, x, y = intake._locate(*docs, hit)  # type: ignore[call-arg]
    window = meta["window"]
    if window != [math.floor(x + 0.5) - 256, math.floor(y + 0.5) - 256, 512, 512]:
        raise ValueError("Unexpected navigation crop")
    timing, prediction = motion.forecast(chosen, roots, doc, hashes)
    # Apply the earlier study's radii to every peak before looking up the paired one.
    protocol = {
        "timing": timing,
        "prediction": prediction,
        "primary_radius_m": 100,
        "sensitivity_radii_m": [50, 150, 250],
    }
    comparison = check.evaluate(protocol, window, rows)
    (paired,) = [
        p for p in rows if p["peak_pixel_xy"] == peak["xy"] and p["shoreline"]["keep"]
    ]
    only = check.evaluate(protocol, window, [paired])
    return {
        "track_selected_crop": True,
        "track_sha256": timing["track_sha256"],
        "fixes_sha256": timing["fixes_sha256"],
        "fix_count": timing["fix_count"],
        "estimated_utc": timing["estimated_utc"],
        "comparison": comparison,
        "paired_peak_is_unique_in_primary_radius": comparison["decision"]
        == only["decision"]
        == "unique_peak_in_gate",
    }


def assess(folder: Path, review: Path) -> Row:
    evidence = trial.metrics.EVIDENCE
    run = json.loads(read_metadata(evidence / "hh_hv_trial_fresh_20261212.json"))
    summary, private = trial.reconcile(folder, review)
    if (
        digest(run) != FRESH
        or digest(summary) != RETURN
        or run["inventory_sha256"] != aids.AID_SHA256
    ):
        raise ValueError("Changed V2 inputs or comparison")
    windows = json.loads(read_metadata(trial.OUTPUT / "fresh_v1.json"))["windows"]
    if digest(windows) != run["predictions_sha256"]:
        raise ValueError("Changed frozen peaks")
    meta = run["source_receipt"]["windows"]
    cases = private["cases"]
    return {
        "schema": "tritoneye.hh_hv_review_context.v1",
        "status": "retrospective_context_only",
        "frozen_run": FRESH,
        "review_comparison": RETURN,
        "argentia": _argentia(
            meta["A01"], _stable_peak(cases, "A01", "Possible vessel")
        ),
        "offshore": _offshore(
            meta["A02"], windows["A02"], _stable_peak(cases, "A02", "Probable vessel")
        ),
        "identity_established": False,
        "accuracy_truth_admitted": False,
        "operational_alerts": 0,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--review", type=Path)
    parser.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    result = assess(args.folder, args.review or args.folder / "review.json")
    if args.publish:
        publish_once(
            trial.metrics.EVIDENCE / "hh_hv_return_context_20261212.json", _json(result)
        )
    print(json.dumps(result, sort_keys=True))


if __name__ == "__main__":
    main()
