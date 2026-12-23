"""Reversible suppression of repeat land returns in the HH/HV harbour queue.

Only compare previously released coastal crops from the same viewing geometry.
A repeated response is a review priority decision, never a fixed-object label.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import math
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any

import numpy as np
from scipy.ndimage import uniform_filter
from scipy.spatial import cKDTree

from agents import hh_hv_berth, hh_hv_trial
from agents.artifacts import digest as digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

berth = hh_hv_berth
trial = hh_hv_trial

Row = dict[str, Any]
Point = tuple[int, int]
HARBOUR = "harbour_review"
MATCH_PX = 3
CORE_DB = 3.0
CHANGE_DB = 6.0
MIN_CORRELATION = 0.65
MIN_PIXELS = 3
MAX_AREA_RATIO = 2
DEVELOPMENT = "040dcb1e1502b00f26f2fab8b7082e57cfac4505b05276441c7a4ee8cfd3a37e"
FRESH = "b7d9d3d259805027df1baad4a21828d5dcb0bb5b25fa1e939cbecb7e58007c2d"
SUMMARY = trial.metrics.EVIDENCE / "hh_hv_persistence_20261212.json"
QUEUES = trial.OUTPUT / "persistence_v1.json"


@dataclass(frozen=True, eq=False)
class CoastalPass:
    """A development window, its reservation metadata and original trial rows."""

    key: str
    scene: Row
    image: trial.Image
    peaks: list[Row]


def _view(scene: Row, split: str = "validation") -> tuple[str, int, str, str]:
    (roi,) = [r for r in scene["rois"] if r["regime"] == "coastal"]
    orbit = scene["relative_orbit_number"]
    direction = scene["orbit_direction"]
    if (
        split not in ("validation", "train", "unassigned")
        or scene["split"] != split
        or scene["polarizations"] != ["hh", "hv"]
        or not scene["geographic_group"]
        or not scene["acquisition_group"]
        or type(orbit) is not int
        or not 1 <= orbit <= 175
        or direction not in ("ASCENDING", "DESCENDING")
        or not roi["geometry"]
    ):
        raise ValueError("Expected reserved coastal HH/HV development metadata")
    return scene["geographic_group"], orbit, direction, digest(roi["geometry"])


def _day(scene: Row) -> date:
    stamp = datetime.fromisoformat(scene["acquisition_time"])
    if stamp.tzinfo is None:
        raise ValueError("Need an acquisition time with a UTC offset")
    return stamp.astimezone(UTC).date()


def _eligible(p: Row) -> bool:
    if p["route"] != HARBOUR:
        return False
    shore = p["shoreline"]
    return (
        shore["physical_surface"] == "land"
        and shore["reason"] == "physical_land"
        and shore["keep"] is False
        and shore["infrastructure_proximity"] is False
        and p["aid"]["nearby"] is False
        and p["component_pixels"] >= MIN_PIXELS
    )


def _features(image: trial.Image, xy: Point) -> tuple[trial.Image, trial.Image]:
    """Compare the core and its bright tail, then texture around the peak."""
    x, y = xy
    patch = image[:, y - 8 : y + 9, x - 8 : x + 9].astype(float)
    core = np.sort(patch[:, 6:11, 6:11].reshape(2, -1), axis=1)
    levels = np.stack((core[:, 12], core[:, -4:].mean(axis=1)))
    # Discard the filter boundary so every value has real 3 by 3 support.
    texture = uniform_filter(patch, (1, 3, 3))[:, 1:-1, 1:-1].reshape(2, -1)
    texture -= texture.mean(axis=1, keepdims=True)
    return levels, texture


def _similarity(a: trial.Image, b: trial.Image, xy: Point, uv: Point) -> Row:
    left, local = _features(a, xy)
    right, other = _features(b, uv)
    delta = np.abs(left - right).max(axis=0)
    # Keep a new point scatterer even if the surrounding quay dominates the core.
    peak_delta = np.abs(a[:, xy[1], xy[0]].astype(float) - b[:, uv[1], uv[0]])
    scale = np.linalg.norm(local, axis=1) * np.linalg.norm(other, axis=1)
    corr = np.divide(
        (local * other).sum(axis=1), scale, out=np.zeros(2), where=scale > 1e-8
    )
    reason = "stable"
    if np.any(peak_delta >= CHANGE_DB):
        reason = "changed_peak"
    elif np.any(delta > CORE_DB):
        reason = "changed_core"
    elif np.any(corr < MIN_CORRELATION):
        reason = "inconsistent_structure"
    return {
        "reason": reason,
        "peak_delta_db_hh_hv": peak_delta.round(3).tolist(),
        "core_delta_db_hh_hv": delta.round(3).tolist(),
        "correlation_hh_hv": corr.round(4).tolist(),
    }


def _links(src: list[Point], dst: list[Point], shift: Point) -> list[list[int]]:
    """All peaks compete, including neighbours routed outside harbour review."""
    if not dst:
        return [[] for _ in src]
    tree = cKDTree(dst)
    dx, dy = shift
    x0, y0, x1, y1 = trial.metrics.SUPPORT
    # At the edge a second, competing peak could fall outside detection support.
    return [
        (
            tree.query_ball_point((x + dx, y + dy), MATCH_PX)
            if x0 + MATCH_PX <= x + dx < x1 - MATCH_PX
            and y0 + MATCH_PX <= y + dy < y1 - MATCH_PX
            else []
        )
        for x, y in src
    ]


def _compare(
    now: CoastalPass, past: CoastalPass, indices: list[int]
) -> tuple[Row, dict[int, Row]]:
    a, b = now.image, past.image
    registration: Row = {"source": past.key, "date": _day(past.scene).isoformat()}
    if any(
        image.shape != (2, 512, 512) or image.dtype != np.dtype("<f4")
        for image in (a, b)
    ):
        raise ValueError("Expected calibrated native float32 HH/HV grids")
    if any(not np.isfinite(image).all() or np.any(image <= -60) for image in (a, b)):
        return {**registration, "status": "incomplete_support"}, {}
    if np.array_equal(a, b):
        return {**registration, "status": "duplicate_image"}, {}
    forward, reverse = berth._offset(a, b), berth._offset(b, a)
    if (
        not forward
        or not reverse
        or math.hypot(forward[0] + reverse[0], forward[1] + reverse[1]) > 2
    ):
        return {**registration, "status": "unregistered"}, {}
    shift, back = forward[:2], reverse[:2]
    registration.update(
        status="aligned",
        shift_xy=list(shift),
        reverse_shift_xy=list(back),
        correlation=forward[2],
        reverse_correlation=reverse[2],
    )
    left = [trial.metrics._point(p["peak_pixel_xy"]) for p in now.peaks]
    right = [trial.metrics._point(p["peak_pixel_xy"]) for p in past.peaks]
    links = _links(left, right, shift)
    reverse_links = _links(right, left, back)
    decisions = {}
    for i in indices:
        if not links[i]:
            decisions[i] = {"reason": "no_repeat"}
            continue
        if len(links[i]) != 1 or reverse_links[links[i][0]] != [i]:
            decisions[i] = {"reason": "ambiguous_match"}
            continue
        j = links[i][0]
        ref = past.peaks[j]
        xy, uv = left[i], right[j]
        item: Row = {"reference_index": j, "reference_xy": list(uv)}
        decisions[i] = item
        if not _eligible(ref):
            item["reason"] = "ineligible_reference"
        elif (
            max(*berth._change(a, b, *xy, *shift), *berth._change(b, a, *uv, *back))
            >= CHANGE_DB
        ):
            # More conservative than the dual-band seasonal supplement.
            item["reason"] = "seasonal_change"
        else:
            m, n = now.peaks[i]["component_pixels"], ref["component_pixels"]
            if max(m, n) > MAX_AREA_RATIO * min(m, n):
                item["reason"] = "changed_extent"
            else:
                item.update(_similarity(a, b, xy, uv))
    return registration, decisions


def screen(
    current: CoastalPass, history: list[CoastalPass], *, split: str = "validation"
) -> Row:
    """Require all earlier dates to agree within one explicit development split."""
    scene = current.scene
    view = _view(scene, split)
    today = _day(scene)
    eligible = [i for i, p in enumerate(current.peaks) if _eligible(p)]
    records: dict[int, list[Row]] = {i: [] for i in eligible}
    registrations = []
    prior_dates: set[date] = set()
    groups = {scene["acquisition_group"]}
    sources = {current.key}
    grids: set[bytes] = set()
    for ref in sorted(history, key=lambda r: (_day(r.scene), r.key)):
        day = _day(ref.scene)
        group = ref.scene["acquisition_group"]
        if (
            day >= today
            or ref.scene["split"] != scene["split"]
            or ref.scene["polarizations"] != scene["polarizations"]
            or group == scene["acquisition_group"]
            or _view(ref.scene, split) != view
        ):
            continue
        grid = hashlib.sha256(ref.image.tobytes()).digest()
        if day in prior_dates or group in groups or ref.key in sources or grid in grids:
            raise ValueError("Ambiguous repeated reference date, image or acquisition")
        prior_dates.add(day)
        groups.add(group)
        sources.add(ref.key)
        grids.add(grid)
        registration, matches = _compare(current, ref, eligible)
        registrations.append(registration)
        for i in eligible:
            records[i].append(
                {
                    "source": ref.key,
                    **matches.get(i, {"reason": registration["status"]}),
                }
            )
    return _queues(current.peaks, registrations, records)


def _queues(
    peaks: list[Row], registrations: list[Row], records: dict[int, list[Row]]
) -> Row:
    suppressed: list[Row]
    kept, suppressed, checks = [], [], []
    for i, p in enumerate(peaks):
        if p["route"] not in trial.SHORTLIST:
            continue
        if p["route"] != HARBOUR:
            kept.append(p)
            continue
        votes = records.get(i, [])
        demote = (
            bool(votes)
            and len(votes) == len(registrations)
            and all(v["reason"] == "stable" for v in votes)
        )
        reason = "no_history" if not registrations else "protected_harbour"
        if votes:
            reason = next(
                (v["reason"] for v in votes if v["reason"] != "stable"),
                "persistent_infrastructure" if demote else "incomplete_history",
            )
        checks.append(
            {
                "source_index": i,
                "peak_pixel_xy": p["peak_pixel_xy"],
                "reason": reason,
                "suppressed": demote,
                "history": votes,
            }
        )
        (suppressed if demote else kept).append(p)
    return {
        "registrations": registrations,
        "checks": checks,
        "shortlist": kept,
        "suppressed": suppressed,
    }


def _load(batch: str, expected: str) -> tuple[Row, Row]:
    """Bind the original peaks to their pre-review summary. No AI cases are used."""
    suffix = "_fresh" if batch == "fresh" else ""
    evidence = trial.metrics.EVIDENCE / f"hh_hv_trial{suffix}_20261212.json"
    report = json.loads(read_metadata(evidence))
    path = trial.OUTPUT / f"{batch}_v1.json"
    windows = json.loads(read_metadata(path, 32 * 1024**2))["windows"]
    if (
        digest(report) != expected
        or digest(windows) != report["predictions_sha256"]
        or windows.keys() != report["windows"].keys()
    ):
        raise ValueError("Changed frozen harbour inputs")
    return report, windows


def _development(report: Row, windows: Row) -> dict[str, Row]:
    release, reservation, _ = trial.dev._release()
    scenes = {s["product_id"]: s for s in reservation["scenes"]}
    images = trial.old._images()
    if images.keys() != windows.keys():
        raise ValueError("Incomplete trial imagery")
    coastal = []
    results = {}
    for area in release["areas"]:
        if area["split"] != "validation":
            continue
        key = area["id"]
        image = images[key]
        if (
            hashlib.sha256(image.tobytes()).hexdigest()
            != report["windows"][key]["sigma0_sha256"]
        ):
            raise ValueError("Changed calibrated pixels")
        scene = scenes[area["product_id"]]
        if (
            area["group"] != scene["geographic_group"]
            or area["acquisition_time"] != scene["acquisition_time"]
            or scene["name"].split("_")[1:4] != ["IW", "GRDH", "1SDH"]
        ):
            raise ValueError("Inconsistent coastal reservation")
        if key.endswith("_coastal"):
            coastal.append(CoastalPass(key, scene, image, windows[key]))
        elif key.endswith("_offshore"):
            results[key] = _queues(windows[key], [], {})
        else:
            raise ValueError("Unknown development regime")
    for current in coastal:
        results[current.key] = screen(current, coastal)
    if results.keys() != windows.keys():
        raise ValueError("Incomplete coastal inventory")
    return results


def _summary(result: Row) -> Row:
    reasons = Counter(c["reason"] for c in result["checks"])
    count = len(result["suppressed"])
    return {
        "references": result["registrations"],
        "harbour_before": len(result["checks"]),
        "harbour_after": len(result["checks"]) - count,
        "suppressed": count,
        "shortlist_before": len(result["shortlist"]) + count,
        "shortlist_after": len(result["shortlist"]),
        "reasons": dict(reasons),
    }


def assess() -> tuple[Row, Row]:
    """Replay frozen queues without reading new, training or held-out pixels."""
    report, windows = _load("development", DEVELOPMENT)
    results = _development(report, windows)
    # The two reviewed V2 windows are unrelated single passes. They cannot
    # corroborate one another or supply historical context to the first trial.
    _, fresh = _load("fresh", FRESH)
    batches = {
        "development": results,
        "fresh": {k: _queues(ps, [], {}) for k, ps in fresh.items()},
    }
    public: Row = {
        "schema": "tritoneye.hh_hv_persistence.v1",
        "sources": {"development": DEVELOPMENT, "fresh": FRESH},
        "queues_sha256": digest(batches),
        "policy": {
            "match_px": MATCH_PX,
            "core_db": CORE_DB,
            "change_db": CHANGE_DB,
            "minimum_correlation": MIN_CORRELATION,
            "minimum_component_pixels": MIN_PIXELS,
            "maximum_area_ratio": MAX_AREA_RATIO,
            "earlier_dates_only": True,
        },
        "accuracy_truth_admitted": False,
        "promotion_eligible": False,
        "operational_alerts": 0,
        "windows": {
            k: _summary(r) for group in batches.values() for k, r in group.items()
        },
    }
    return public, batches


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--publish", action="store_true")
    mode.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    public, private = assess()
    for path, value in ((QUEUES, private), (SUMMARY, public)):
        if args.publish:
            publish_once(path, _json(value))
        if (args.publish or args.verify) and json.loads(read_metadata(path)) != value:
            raise ValueError(f"Replay mismatch in {path.name}")
    print(json.dumps(public, sort_keys=True))


if __name__ == "__main__":
    main()
