"""Experimental HH/HV reviewer queues. No labels, model fitting or alerts."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy.spatial import cKDTree

from agents import hh_hv_adaptive as adaptive
from agents import hh_hv_aids as aids
from agents import hh_hv_candidates as frozen
from agents import hh_hv_clutter as clutter
from agents import hh_hv_development as dev
from agents import hh_hv_metrics as metrics
from agents import hh_hv_review_audit as old
from agents import hh_hv_shoreline as coast
from agents import hh_hv_trial_comparison as comparison
from agents.artifacts import digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

Row = dict[str, Any]
Image = np.ndarray[Any, Any]
Scene = tuple[Image, bytes, int, int]
OUTPUT = ROOT / "hh_trial"
SHORTLIST = comparison.SHORTLIST
# Ring around a potentially misplaced land peak. Diagonals have similar radii.
PROBES = ((10, 0), (7, 7), (0, 10), (-7, 7), (-10, 0), (-7, -7), (0, -10), (7, -7))


def _merge(baseline: list[Row], extra: list[Row]) -> list[Row]:
    """Preserve every frozen peak. Consolidate only across estimators."""
    tree = cKDTree([p["peak_pixel_xy"] for p in baseline]) if baseline else None
    merged = [{**p, "origin": "baseline", "adaptive_components": []} for p in baseline]
    for p in extra:
        xy = p["peak_pixel_xy"]
        near = tree.query_ball_point(xy, r=2) if tree is not None else []
        if near:

            def distance(i: int) -> tuple[int, int]:
                x, y = baseline[i]["peak_pixel_xy"]
                return (x - xy[0]) ** 2 + (y - xy[1]) ** 2, i

            merged[min(near, key=distance)]["adaptive_components"].append(
                p["component"]
            )
        else:
            merged.append(
                {**p, "origin": "adaptive", "adaptive_components": [p["component"]]}
            )
    return merged


def _coherent(p: Row) -> bool:
    """Require a local two-band response and spatial support at the waterfront."""
    c = p["clutter"]
    hh, hv = c.get("core_support_px_hh_hv", (0, 0))
    a, b, u, v = p["bbox_px"]
    return (
        hh >= 1
        and hv >= 1
        and max(hh, hv) >= 2
        and max(u - a, v - b) <= 75
        and (p["component_pixels"] >= 2 or c["tier"] == "priority")
    )


def _probe_scale(p: Row) -> int:
    """Sample beyond the core of a large, spatially coherent bright object."""
    hh, hv = p["clutter"].get("core_support_px_hh_hv", (0, 0))
    return 2 if min(hh, hv) >= 5 and p["component_pixels"] >= 25 else 1


def _route(p: Row) -> str:
    shore = p["shoreline"]
    if shore["infrastructure_proximity"]:
        return "fixed_infrastructure"
    if p["aid"]["nearby"]:
        return "navigation_aid"
    if p["clutter"]["tier"] == "likely_clutter":
        return "likely_clutter"
    if (
        shore["keep"]
        and shore["physical_surface"] == "water"
        and shore["reason"] == "open_water"
    ):
        return "open_priority" if p["clutter"]["tier"] == "priority" else "open_review"
    if _coherent(p) and (
        (shore["reason"] == "coastal_buffer" and shore["physical_surface"] == "water")
        or (
            shore["reason"] == "physical_land"
            and shore["physical_surface"] == "land"
            and p["water_probes"] >= 2
        )
    ):
        return "harbour_review"
    return "withheld"


def run(scenes: dict[str, Scene]) -> tuple[dict[str, list[Row]], Row]:
    """Batch geolocation and all land/water controls before ranking any peaks."""
    if not scenes:
        raise ValueError("No imagery")
    windows = {}
    summaries = {}
    points: dict[coast.Point, int] = {}

    def register(point: coast.Point) -> int:
        return points.setdefault(point, len(points))

    for key, (image, xml, x0, y0) in scenes.items():
        if image.shape != (2, 512, 512) or image.dtype != np.dtype("<f4"):
            raise ValueError("Expected native float32 HH/HV crop")
        baseline, support = frozen.generate(
            image, polarizations=("HH", "HV"), settings=frozen.frozen_settings()[0]
        )
        extra, changed = adaptive.generate(image)
        if support["evaluated_pixels"] != changed["evaluated_pixels"]:
            raise ValueError("Adaptive background changed evaluated support")
        peaks = _merge(baseline, extra)
        summaries[key] = {
            "sigma0_sha256": hashlib.sha256(image.tobytes()).hexdigest(),
            "baseline_sha256": digest(baseline),
            "adaptive_sha256": digest(extra),
            "baseline": len(baseline),
            "adaptive": len(extra),
            "adaptive_added": len(peaks) - len(baseline),
            "evaluated_pixels": support["evaluated_pixels"],
        }
        windows[key] = peaks
        for p in peaks:
            x, y = p["peak_pixel_xy"]
            point = coast.locate(xml, y + y0, x + x0)
            p.update(
                clutter=clutter.classify(image, p),
                aid=aids.screen(*point),
                center_index=register(point),
                probe_indices=[],
            )
            if _coherent(p):
                scale = _probe_scale(p)
                p["probe_radius_px"] = scale * 10
                p["probe_indices"] = [
                    register(
                        coast.locate(xml, y + y0 + scale * dy, x + x0 + scale * dx)
                    )
                    for dx, dy in PROBES
                ]

    masks = coast.screen_points(list(points))
    for key, peaks in windows.items():
        for p in peaks:
            p["shoreline"] = masks[p.pop("center_index")]
            indices = p.pop("probe_indices")
            p["water_probes"] = (
                sum(masks[i]["physical_surface"] == "water" for i in indices)
                if indices
                else None
            )
            # Adjacent GRD samples are correlated. A weak, single-band blob on a
            # uniform sea can occupy the whole core but still have one crossing.
            c = p["clutter"]
            if (
                p["shoreline"]["keep"]
                and c["reason"] == "spatial_support"
                and p["component_pixels"] == 1
                and p["threshold_margin_db"] <= 1.0
                and max(c["sector_spread_db_hh_hv"]) <= 3.0
                and max(c["core_support_px_hh_hv"]) >= 4
            ):
                c.update(tier="likely_clutter", reason="weak_single_band_sea_core")
            p["route"] = _route(p)
        summaries[key].update(_counts(peaks))
    return windows, summaries


def _counts(peaks: list[Row]) -> Row:
    return {
        "union": len(peaks),
        "baseline_kept": sum(
            p["origin"] == "baseline" and p["shoreline"]["keep"] for p in peaks
        ),
        "shortlist": sum(p["route"] in SHORTLIST for p in peaks),
        "routes": dict(Counter(p["route"] for p in peaks)),
        "aid_proximity": sum(p["aid"]["nearby"] for p in peaks),
        "clutter_reasons": dict(Counter(p["clutter"]["reason"] for p in peaks)),
    }


def _development() -> dict[str, Scene]:
    images = old._images()
    release, _, _ = dev._release()
    return {
        a["id"]: (
            images[a["id"]],
            dev._bound(a["native_bands"][0]["annotation"])[1],
            *a["window"][:2],
        )
        for a in release["areas"]
        if a["split"] == "validation"
    }


def _check_replay(summaries: Row) -> None:
    public = json.loads(
        read_metadata(metrics.EVIDENCE / "hh_hv_development_20261212.json")
    )
    if digest(public) != metrics.DEVELOPMENT:
        raise ValueError("Unrecognized development snapshot")
    prior = metrics._index(metrics._private("hh_development", public))
    for key, row in summaries.items():
        if (
            digest(prior[key]["candidates"]) != row["baseline_sha256"]
            or prior[key]["sigma0_sha256"] != row["sigma0_sha256"]
        ):
            raise ValueError("Frozen baseline changed")


def assess() -> tuple[Row, Row]:
    windows, summaries = run(_development())
    _check_replay(summaries)
    return report(windows, summaries, "exposed_development")


def report(
    windows: dict[str, list[Row]], summaries: Row, scope: str
) -> tuple[Row, Row]:
    peaks = [p for group in windows.values() for p in group]
    public = {
        "schema": "tritoneye.hh_hv_trial.v1",
        "scope": scope,
        "accuracy_truth_admitted": False,
        "precision": None,
        "recall": None,
        "operational_alerts": 0,
        "promotion_eligible": False,
        "inventory_sha256": aids.AID_SHA256,
        "baseline_config_sha256": frozen.CONFIG_SHA256,
        "detector_sources_sha256": {
            name: hashlib.sha256(
                Path(module.__file__).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            for name, module in {
                "adaptive": adaptive,
                "clutter": clutter,
                "aids": aids,
                "baseline": frozen,
                "shoreline": coast,
            }.items()
        }
        | {
            "trial": hashlib.sha256(
                Path(__file__).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
        },
        "predictions_sha256": digest(windows),
        "windows": summaries,
        "totals": _counts(peaks),
    }
    private = {"windows": windows}
    if scope == "exposed_development":
        result = comparison.compare(windows)
        public["provisional_agreement"] = result["summary"]
        private["cases"] = result["cases"]
    return public, private


def fresh(folder: Path) -> tuple[Row, Row]:
    """Reconstruct anonymous crops from originals without opening the return."""
    from agents import hh_hv_fresh_pack as pack

    batch = pack.replay(folder)
    scenes = {}
    for key, (info, image) in batch.items():
        xml = read_metadata(Path(info["annotation"]))
        if (
            hashlib.sha256(xml).hexdigest()
            != info["source_sha256"]["annotation/iw-hh.xml"]
        ):
            raise ValueError("Annotation changed after calibration")
        scenes[key] = (image, xml, *info["window"][:2])
    public, private = report(*run(scenes), "fresh_targeted")
    receipt = json.loads(read_metadata(pack.RECEIPT))
    public["source_receipt"] = receipt
    return public, private


def reconcile(folder: Path, returned: Path) -> tuple[Row, Row]:
    """Match a validated return only against already published fresh peaks."""
    from agents import hh_hv_blind_return as blind
    from agents import hh_hv_fresh_pack as pack

    pinned = json.loads(
        read_metadata(metrics.EVIDENCE / "hh_hv_trial_fresh_20261212.json")
    )
    receipt = json.loads(read_metadata(pack.RECEIPT))
    windows = json.loads(read_metadata(OUTPUT / "fresh_v1.json", 32 * 1024**2))[
        "windows"
    ]
    if (
        receipt != pinned["source_receipt"]
        or digest(windows) != pinned["predictions_sha256"]
        or set(windows) != set(receipt["windows"])
    ):
        raise ValueError("Mismatched prediction or release receipt")
    review = blind.load_review(folder, receipt["manifest_sha256"], review_path=returned)
    result = comparison.compare(windows, review)
    return {
        "schema": "tritoneye.hh_hv_trial_return.v1",
        "predictions_sha256": pinned["predictions_sha256"],
        "provisional_agreement": result["summary"],
        "precision": None,
        "recall": None,
        "accuracy_truth_admitted": False,
        "promotion_eligible": False,
    }, {"cases": result["cases"]}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    parser.add_argument("--fresh", type=Path, metavar="PACK")
    parser.add_argument("--review", type=Path, metavar="RETURN_JSON")
    args = parser.parse_args()
    if args.review and not args.fresh:
        parser.error("--review requires --fresh")
    if args.review:
        public, private = reconcile(args.fresh, args.review)
        name, suffix = "return", "_return"
    elif args.fresh:
        public, private = fresh(args.fresh)
        name, suffix = "fresh", "_fresh"
    else:
        public, private = assess()
        name, suffix = "development", ""
    if args.publish:
        publish_once(OUTPUT / f"{name}_v1.json", _json(private))
        publish_once(
            metrics.EVIDENCE / f"hh_hv_trial{suffix}_20261212.json", _json(public)
        )
    print(
        json.dumps(
            public.get("totals", public.get("provisional_agreement")), sort_keys=True
        )
    )


if __name__ == "__main__":
    main()
