"""Reconcile the returned HH/HV blind AI review. No labels or accuracy estimates."""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import sys
import zipfile
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_development as dev
from agents import hh_hv_metrics as metrics
from agents import hh_hv_review_pack as pack
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
OUTPUT = pack.PACK.parent / "comparison_v1"
RETURN = pack.PACK / "claude_blind_review"
FILES = {
    "claude_analysis.py": (
        "a6d2a72c0780dea9b904f0a2ea5a9773724d3bd6f6872864ff8a54c6d3bf2e52"
    ),
    "claude_annotations.json": (
        "d6a4f168bb1e7b12a0a92e751be0e071d139b1f7a563202760e3566a02cdb4bf"
    ),
    "claude_candidates.csv": (
        "ae03c4d2f16c32eefde527dcf0e65106463b2a62833538013e2c0e9ec45d5a9d"
    ),
    "claude_review_images.zip": (
        "a8ce1f2df046f03aacaecde1a4e14c6fc9569bb5c74fd34dfe55e1232ea565da"
    ),
    "claude_uncertain_cases.csv": (
        "e9398bc36d801b007d69eac2075a08454b25121a850c77cd5961bf9a40b0ecc5"
    ),
    "claude_validation_report.md": (
        "de7023b23bc353c3638dbf67a0719880358dfc69b38676adcd4c0bd9da7e7524"
    ),
}
VESSEL = ("Probable vessel", "Possible vessel")
FOCUS = (*VESSEL, "Uncertain")


def _images() -> dict[str, Array]:
    """Recover exact reviewed grids from native data, without a TIFF dependency."""
    release, reservation, hashes = dev._release()
    prepared = json.loads(dev._bound(release["prepared"])[1])
    images = {}
    for scene in dev._plan(release, reservation, prepared, hashes):
        if scene["scene"]["split"] != "validation":
            continue
        bands = (dev._prepare(scene, 0), dev._prepare(scene, 1))
        for roi in scene["rois"]:
            dev.check_window(bands, roi["window"])
            x, y, _, _ = roi["window"]
            values = np.ascontiguousarray(
                [
                    b.calibration.to_sigma0_db(dev._measure(roi, i), y, x)
                    for i, b in enumerate(bands)
                ],
                dtype="<f4",
            )
            key = roi["id"]
            if hashlib.sha256(values.tobytes()).hexdigest() != hashes[key]:
                raise ValueError("Unrecognized calibrated image")
            images[key] = values
    return images


def _read() -> tuple[Row, list[Row], list[Row]]:
    # The completed return is nested in the pack. Check every original file
    # without weakening the stricter inventory required for a new blind handoff.
    files = pack._files()
    if (
        RETURN.resolve() != RETURN.absolute()
        or {f.name for f in pack.PACK.iterdir()} != set(files) | {RETURN.name}
        or any(read_metadata(pack.PACK / k) != v for k, v in files.items())
    ):
        raise ValueError("Unexpected pack contents")
    data = {k: read_metadata(RETURN / k, 16 * 1024**2) for k in FILES}
    if {k: hashlib.sha256(v).hexdigest() for k, v in data.items()} != FILES:
        raise ValueError("Returned review differs from the pinned version")
    review = json.loads(data["claude_annotations.json"])
    if (
        review["claude_provisional_review"]["script_sha256"]
        != FILES["claude_analysis.py"]
    ):
        raise ValueError("Script digest mismatch")
    with zipfile.ZipFile(io.BytesIO(data["claude_review_images.zip"])) as z:
        if z.testzip() or any(
            w["id"] + "_overview_HH_HV.png" not in z.namelist()
            for w in review["windows"]
        ):
            raise ValueError("Invalid review illustrations")

    def table(name: str) -> list[Row]:
        return list(csv.DictReader(io.StringIO(data[name].decode("utf-8"))))

    return review, table("claude_candidates.csv"), table("claude_uncertain_cases.csv")


def _verify_review(review: Row, rows: list[Row], flagged: list[Row]) -> None:
    template = metrics.review_template()
    windows = metrics._index(review["windows"])
    if (
        windows.keys() != metrics._index(template["windows"]).keys()
        or any(
            review[k] != template[k]
            for k in ("schema", "collection_seal_sha256", "annotation_scope")
        )
        or review["accuracy_truth_admitted"] is not False
        or review["independent_review"] is not False
        or review["blind_to_predictions"] is not True
    ):
        raise ValueError("Expected provisional validation review")
    ids = {r["object_id"]: r for r in rows}
    if len(ids) != len(rows) or any(r["image_id"] not in windows for r in rows):
        raise ValueError("Duplicate or unregistered object")
    queue = {r["object_id"] for r in rows if r["further_review_required"] == "True"}
    if (
        len(queue) != len(flagged)
        or queue != {r["object_id"] for r in flagged}
        or any(
            ids[r["object_id"]][k] != r[k]
            for r in flagged
            for k in ("x", "y", "image_id", "in_support", "confidence", "final_class")
        )
    ):
        raise ValueError("Follow-up inventory mismatch")
    for base in template["windows"]:
        key = base["id"]
        w = windows[key]
        if (
            any(
                w[k] != v
                for k, v in base.items()
                if k not in ("vessels", "unresolved_count")
            )
            or w["annotation_complete"] is not False
            or w["verified_empty"] is not None
        ):
            raise ValueError("Wrong review scope or completeness")
        by_id = {
            r["object_id"]: r
            for r in rows
            if r["image_id"] == key and r["in_support"] == "True"
        }
        meta = w["claude_provisional"]
        counts = Counter(r["final_class"] for r in by_id.values())
        if (
            counts != Counter(meta["counts_in_support_by_class"])
            or w["unresolved_count"] != counts["Possible vessel"] + counts["Uncertain"]
        ):
            raise ValueError("Review counts differ")
        for group, labels in [
            (w["vessels"], VESSEL),
            (meta["uncertain_in_support"], ("Uncertain",)),
        ]:
            expected = {k for k, r in by_id.items() if r["final_class"] in labels}
            if (
                len(group) != len(expected)
                or {r["object_id"] for r in group} != expected
            ):
                raise ValueError("JSON and CSV object sets disagree")
            for obj in group:
                r = by_id[obj["object_id"]]
                if (
                    obj["classification"] != r["final_class"]
                    or obj["confidence"] != r["confidence"]
                    or obj["center_xy"] != [int(r["x"]), int(r["y"])]
                    or obj["human_verified"] is not False
                    or obj["ground_truth"] is not False
                    or obj["provisional"] is not True
                ):
                    raise ValueError("Inconsistent provisional object")


def _pixels(r: Row, image: Array) -> None:
    x, y = int(r["x"]), int(r["y"])
    a, b, c, d = (int(r["bbox_" + k]) for k in ("x0", "y0", "x1", "y1"))
    if (
        not (0 <= a <= x <= c < 512 and 0 <= b <= y <= d < 512)
        or str(30 <= x < 482 and 30 <= y < 482) != r["in_support"]
    ):
        raise ValueError("Invalid centre, box or support")
    r.update(xy=[x, y], bbox=[a, b, c + 1, d + 1])
    for band, pol in enumerate(("hh", "hv")):
        box = image[band, b : d + 1, a : c + 1].astype(float)
        value = float(r[pol + "_peak_db"])
        # A component need not occupy the whole rectangle.
        difference = (
            abs(box.max() - value)
            if r["final_class"] in VESSEL
            else np.min(abs(box - value))
        )
        if not difference <= 0.00051:
            raise ValueError("Reported peak unavailable in its native box")


def _contrast(r: Row, image: Array) -> Row:
    """Detector background at each band's box maximum, plus diagnostic median."""
    a, b, c, d = r["bbox"]
    settings, _ = dev.frozen_settings()
    outer, guard = settings.outer // 2, settings.guard // 2
    y, x = np.ogrid[-outer : outer + 1, -outer : outer + 1]
    ring = np.maximum(abs(x), abs(y)) > guard
    result = {}
    for band, pol in enumerate(("HH", "HV")):
        box = image[band, b:d, a:c]
        iy, ix = np.unravel_index(box.argmax(), box.shape)
        iy, ix = int(iy) + b, int(ix) + a
        if not (outer <= iy < 512 - outer and outer <= ix < 512 - outer):
            raise ValueError("Peak outside ring support")
        bg = image[band, iy - outer : iy + outer + 1, ix - outer : ix + outer + 1][
            ring
        ].astype(float)
        peak = float(box.max())
        mean = 10 * math.log10(float(np.mean(10 ** (bg / 10))))
        result[pol] = {
            "peak_xy": [ix, iy],
            "contrast_db": round(peak - mean, 2),
            "median_contrast_db": round(peak - float(np.median(bg)), 2),
        }
    return result


def _pairs(
    peaks: list[Row], objects: list[Row], radius: int = metrics.RADIUS_PX
) -> dict[int, int]:
    return metrics._assignment(
        [tuple(p["peak_pixel_xy"]) for p in peaks],
        [tuple(r["xy"]) for r in objects],
        radius,
    )[0]


def _link(peak: Row, r: Row) -> Row:
    xy = peak["peak_pixel_xy"]
    return {
        "xy": xy,
        "distance_px": round(math.dist(xy, r["xy"]), 2),
        "reason": peak["shoreline"]["reason"],
    }


# Canadian Coast Guard List of Lights, entries 276.3–276.5, seasonal.
# Only for checking alternate explanations, never changing a decision.
FOX = {"NF1": (37.2, 41, 49.6), "NF2": (35.7, 41, 41.4), "NF3": (55.0, 41, 4.5)}


def _buoys(lon: float, lat: float) -> dict[str, float]:
    distances = {}
    for name, (s, m, t) in FOX.items():
        phi = math.radians(52 + 21 / 60 + s / 3600)
        lam = math.radians(-(55 + m / 60 + t / 3600))
        p = math.radians(lat)
        a = (
            math.sin((p - phi) / 2) ** 2
            + math.cos(p) * math.cos(phi) * math.sin((math.radians(lon) - lam) / 2) ** 2
        )
        distances[name] = round(2 * 6371008.8 * math.asin(math.sqrt(a)), 1)
    return distances


def _note(r: Row) -> str:
    if r["final_class"] == "Probable vessel":
        return (
            "Both bands triggered. The mapped land mask withheld all "
            "nearby peaks. Seasonal change alone cannot establish vessel identity."
        )
    if r["final_class"] == "Possible vessel" and not r["raw_neighbors"]:
        return (
            "No raw peak within the gate. The local background "
            "reduced contrast below both thresholds at the band maxima."
        )
    if r.get("nearby_aid"):
        return (
            f"Seasonal Fox Harbour buoy {r['nearby_aid']} is "
            f"{r['aid_distance_m']} m from the projected centre. Chart position only."
        )
    return ""


def _window(
    rows: list[Row], peaks: list[Row], queue: list[Row], date: str
) -> tuple[Row, list[Row]]:
    objects = [r for r in rows if r["in_support"] == "True"]
    summary = {}
    for arm, points in [
        ("raw", peaks),
        ("filtered", [p for p in peaks if p["shoreline"]["keep"]]),
    ]:
        pairs = _pairs(points, objects)
        mapped = {objects[j]["object_id"]: points[i] for i, j in pairs.items()}
        counts = Counter(objects[j]["final_class"] for j in pairs.values())
        counts["unpaired"] = len(points) - len(pairs)
        summary[arm] = dict(counts)
        summary[arm + "_3px"] = dict(
            Counter(
                objects[j]["final_class"] for j in _pairs(points, objects, 3).values()
            )
        )
        for r in objects:
            peak = mapped.get(r["object_id"])
            r[arm] = _link(peak, r) if peak else None
    priority = {r["object_id"]: r["priority"] for r in queue}
    cases = []
    for r in objects:
        if r["object_id"] not in priority:
            continue
        near = [
            p
            for p in peaks
            if math.dist(r["xy"], p["peak_pixel_xy"]) <= metrics.RADIUS_PX
        ]
        r["raw_neighbors"] = len(near)
        case = {
            k: r[k]
            for k in (
                "object_id",
                "image_id",
                "xy",
                "bbox",
                "confidence",
                "raw",
                "filtered",
                "raw_neighbors",
            )
        }
        case.update(
            date=date,
            classification=r["final_class"],
            priority=priority[r["object_id"]],
            alternative=r["alternative_explanations"],
            note=_note(r),
            nearby_decisions=dict(Counter(p["shoreline"]["reason"] for p in near)),
            nearest_raw_px=min(
                (round(math.dist(r["xy"], p["peak_pixel_xy"]), 2) for p in peaks),
                default=None,
            ),
        )
        if "contrast" in r:
            case["contrast"] = r["contrast"]
        cases.append(case)
    return summary, cases


def assess() -> tuple[Row, Row]:
    review, rows, queue = _read()
    _verify_review(review, rows, queue)
    status = metrics.assess()
    images = _images()
    archives = []
    for name, folder, expected in [
        ("development", "hh_development", metrics.DEVELOPMENT),
        ("shoreline", "hh_shoreline", metrics.SHORE),
    ]:
        result = json.loads(
            read_metadata(metrics.EVIDENCE / f"hh_hv_{name}_20261212.json")
        )
        if digest(result) != expected:
            raise ValueError("Unexpected detector evidence")
        archives.append(metrics._index(metrics._private(folder, result)))
    raw, shore = archives
    collection, _, hashes = dev._release()
    summaries = {}
    cases = []
    for area in collection["areas"]:
        if area["split"] != "validation":
            continue
        key = area["id"]
        group = [r for r in rows if r["image_id"] == key]
        if (
            raw[key]["sigma0_sha256"] != hashes[key]
            or raw[key]["window"] != area["window"]
        ):
            raise ValueError("Detector window mismatch")
        metrics._paired(raw[key], shore[key])
        for r in group:
            _pixels(r, images[key])
            if r["final_class"] in VESSEL:
                r["contrast"] = _contrast(r, images[key])
        if key == "st_lewis_shelf_summer_coastal":
            xml = dev._bound(area["native_bands"][0]["annotation"])[1]
            x0, y0, *_ = area["window"]
            for r in group:
                x, y = r["xy"]
                distances = _buoys(*locate(xml, y0 + y, x0 + x))
                aid = min(distances, key=lambda name: distances[name])
                if distances[aid] <= 20:
                    r.update(nearby_aid=aid, aid_distance_m=distances[aid])
        summaries[key], items = _window(
            group, shore[key]["candidates"], queue, area["acquisition_time"][:10]
        )
        cases.extend(items)
    totals = {}
    for arm in ("raw", "filtered", "raw_3px", "filtered_3px"):
        counts: Counter[str] = Counter()
        for entry in summaries.values():
            counts.update(entry[arm])
        totals[arm] = dict(counts)
    if (
        sum(totals["raw"].values()) != status["raw_candidates"]
        or sum(totals["filtered"].values()) != status["kept_candidates"]
    ):
        raise ValueError("Unpaired candidate population")
    cases.sort(
        key=lambda r: (
            r["classification"] not in VESSEL,
            r["classification"] != "Probable vessel",
            r["priority"] == "low",
            r["object_id"],
        )
    )
    supported = [r for r in rows if r["in_support"] == "True"]
    result = {
        "schema": "tritoneye.hh_hv_provisional_comparison.v1",
        "status": "provisional_spatial_agreement_only",
        "accuracy_truth_admitted": False,
        "promotion_eligible": False,
        "precision": None,
        "recall": None,
        "source_sha256": FILES,
        "development_run": metrics.DEVELOPMENT,
        "shoreline_run": metrics.SHORE,
        "collection_seal_sha256": dev.SEAL,
        "radius_px": metrics.RADIUS_PX,
        "windows": len(summaries),
        "review_objects": len(rows),
        "review_in_support": dict(Counter(r["final_class"] for r in supported)),
        "flagged_in_support": len(cases),
        "flagged_outside_support": len(queue) - len(cases),
        "class_changes": sum(r["auto_class"] != r["final_class"] for r in rows),
        "paired_by_review_class": totals,
        "retained_artifact_rules": dict(
            Counter(
                r["auto_rule"]
                for r in supported
                if r["filtered"] and r["final_class"] == "Speckle or imaging artifact"
            )
        ),
        "unverified_buoy_proximities": sum("nearby_aid" in r for r in supported),
    }
    return result, {
        "cases": cases,
        "by_image": summaries,
        "audit_sha256": digest(result),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        result, private = assess()
        for name, item in (("cases.json", private), ("summary.json", result)):
            path = OUTPUT / name
            if args.verify:
                if read_metadata(path) != _json(item):
                    raise ValueError("Local review differs from replay")
            else:
                publish_once(path, _json(item))
        if args.verify and digest(json.loads(read_metadata(args.verify))) != digest(
            result
        ):
            raise ValueError("Published comparison differs from replay")
        print(_json(result).decode(), end="")
        return 0
    except (ValueError, KeyError, OSError, TypeError, zipfile.BadZipFile) as exc:
        print(f"Provisional review refused ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
