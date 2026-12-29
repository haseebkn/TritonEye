"""Phase 8G-B. Qualify development windows and freeze metadata leads offline."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter, defaultdict
from datetime import datetime
from typing import Any

import numpy as np
from pyproj import Geod, Transformer
from shapely import STRtree, union_all
from shapely.geometry import Polygon, shape
from shapely.geometry.base import BaseGeometry
from shapely.geometry.polygon import orient
from shapely.ops import transform

from agents import hh_hv_development as dev
from agents import hh_hv_metrics as metrics
from agents import phase8ga as audit
from agents import phase8gb_pack
from agents.artifacts import REPO_ROOT, digest, sha256_file
from agents.baseline_statistics import dependence_blocks
from agents.hh_hv_shoreline import locate
from agents.navigation_water import _LAND, _LAND_SHA, _PRJ_SHA
from agents.phase8a_context import Context
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gb"
RECEIPT = audit.EVIDENCE / "phase8gb_screen.json"
READINESS = "ec1543462808c9254ac53448a817b5ae83ae88c5d98e68d1180491770f2b586b"
GEOD = Geod(ellps="WGS84")


def _blocks(rows: list[Row]) -> Row:
    sizes = sorted(map(len, dependence_blocks(rows)))
    return dict(
        areas=len(rows), block_sizes=sizes, short_of_five=max(0, 5 - len(sizes))
    )


def _design(primary: list[Row], transfer: list[Row], margin: int) -> Row:
    project = Transformer.from_crs(4326, 3347, always_xy=True).transform
    candidates = [r for r in transfer if r["split"] == "validation"]
    other = [r for r in transfer if r["split"] == "train"]
    passes = {r["acquisition_group"] for r in candidates}
    if len(passes) != 4 or passes.intersection(
        r["acquisition_group"] for r in primary + other
    ):
        raise ValueError("Reused or missing acquisition")
    distances: dict[str, list[float]] = defaultdict(list)
    for a in candidates:
        poly = transform(project, shape(a["geometry"]))
        for b in primary + transfer:
            if b["geographic_group"] == a["geographic_group"]:
                if b["collection"] == audit.BENCH or b["split"] != "validation":
                    raise ValueError("Reused geographic group")
                continue
            right = transform(project, shape(b["geometry"]))
            if not all(g.is_valid and g.area > 0 for g in (poly, right)):
                raise ValueError("Invalid validation footprint")
            label = "benchmark_" if b["collection"] == audit.BENCH else "transfer_"
            distances[label + b["split"]].append(poly.distance(right))
    gaps = {k: int(min(v)) for k, v in distances.items()}
    if min(gaps.values()) < margin:
        raise ValueError("Inadequate validation separation")
    benchmark = [r for r in primary if r["split"] == "validation"]
    combined = benchmark + [dict(r, bands="hh/hv") for r in candidates]
    return {
        "minimum_separation_m": margin,
        "closest_footprint_m_floor": gaps,
        "benchmark_only": _blocks(benchmark),
        "transfer_only": _blocks(candidates),
        "combined": _blocks(combined),
        "by_band_pair": {
            band: _blocks([r for r in combined if r["bands"] == band])
            for band in ("hh/hv", "vv/vh")
        },
    }


def public() -> Row:
    prior = audit._read(audit.RECEIPT)
    if digest(prior) != READINESS or digest(prior["public"]) != digest(
        audit.audit()["public"]
    ):
        raise ValueError("Changed 8G-A audit")
    inputs = audit._inventory()
    primary = audit._benchmark(inputs)[1]
    transfer = [
        r for r in audit._reserved(inputs)[1] if r["collection"] == audit.TRANSFER
    ]
    _, reservation, _ = dev._release()
    policy = reservation["policy"]
    scenes = [s for s in reservation["scenes"] if s["split"] == "validation"]
    template = metrics.review_template()
    files = {w["id"] + ".tif": w["source_chip_sha256"] for w in template["windows"]}
    files["template.json"] = hashlib.sha256(_json(template)).hexdigest()
    trial = audit._read(audit.EVIDENCE / "hh_hv_trial_20261212.json")
    evidence = metrics.assess()
    if (
        set(trial["windows"]) != {w["id"] for w in template["windows"]}
        or trial["scope"] != "exposed_development"
        or trial["accuracy_truth_admitted"]
        or evidence != inputs["docs/evidence/hh_hv_metrics_20261212.json"]
        or evidence["status"] != "independent_review_required"
        or metrics.SUPPORT != [30, 30, 482, 482]
        or dev.frozen_settings()[0].outer != 61
    ):
        raise ValueError("Review status, exposure or support changed")
    return {
        "readiness_sha256": READINESS,
        "trial_sha256": digest(trial),
        "original_pack_manifest_sha256": hashlib.sha256(_json(files)).hexdigest(),
        "design": _design(primary, transfer, policy["minimum_group_separation_m"]),
        "validation_scene_counts": Counter(
            " ".join(
                [
                    s["region"],
                    s["epoch"],
                    s["name"][:3],
                    s["orbit_direction"],
                    str(s["relative_orbit_number"]),
                ]
            )
            for s in scenes
        ),
        "development_exposed_windows": len(trial["windows"]),
        "ignored_annotations_and_contexts": evidence[
            "original_ignored_annotations_and_contexts"
        ],
        "native_support_xyxy_exclusive": metrics.SUPPORT,
        "matching_radius_pixels": metrics.RADIUS_PX,
        "independently_reviewed": evidence["independently_reviewed_windows"],
        "eligible_for_fresh_test": False,
        "regional_scoring": False,
        "new_labels": 0,
        "new_split_assignments": 0,
    }


def _land() -> Any:
    import geopandas as gpd

    if (
        sha256_file(_LAND) != _LAND_SHA
        or sha256_file(_LAND.with_suffix(".prj")) != _PRJ_SHA
    ):
        raise ValueError("Changed land reference")
    frame = gpd.read_file(_LAND, columns=[], bbox=(-62, 44, -44, 62))
    if frame.crs.to_epsg() != 4326 or len(frame) != 29186 or not frame.is_valid.all():
        raise ValueError("Unexpected NL shoreline subset")
    return frame.geometry


def _grid_polygon(xml: bytes, window: list[int], inset: int) -> Polygon:
    """Densify each pixel edge at <=32 px. Tie points are sample centres."""
    x, y, w, h = window
    if w != 512 or h != 512 or not 0 <= inset < 256:
        raise ValueError("Unexpected native extent")
    lo, hi = inset, 512 - inset
    steps = list(range(lo, hi, 32))
    edges = (
        [(i, lo) for i in steps]
        + [(hi, i) for i in steps]
        + [(lo + hi - i, hi) for i in steps]
        + [(lo, lo + hi - i) for i in steps]
    )
    points = []
    for col, row in edges:
        corners = [
            locate(xml, y + row + j, x + col + i) for i in (-1, 0) for j in (-1, 0)
        ]
        points.append(tuple(sum(v) / 4 for v in zip(*corners, strict=True)))
    polygon = Polygon(points)
    if not polygon.is_valid or not polygon.area:
        raise ValueError("Invalid mapped support")
    return polygon


def _area(g: BaseGeometry) -> float:
    if g.is_empty:
        return 0.0
    if isinstance(g, Polygon):
        return float(abs(GEOD.geometry_area_perimeter(orient(g, 1))[0]))
    return sum(_area(p) for p in getattr(g, "geoms", ()))


def _water(outer: Polygon, inner: Polygon, land: STRtree) -> tuple[float, float]:
    if not outer.contains(inner):
        raise ValueError("Support outside native footprint")
    nearby = land.geometries.take(land.query(outer))
    mask = union_all(nearby)
    water = _area(outer.difference(mask))
    core = _area(inner.difference(mask))
    if not 0 < core <= water:
        raise ValueError("Inconsistent water support")
    return water, core


def _coverage(
    land: STRtree, context: Context
) -> tuple[Row, dict[str, phase8gb_pack.Array]]:
    release, reservation, hashes = dev._release()
    native = json.loads(dev._bound(release["prepared"])[1])
    images = {}
    stats: dict[str, list[tuple[float, float, int, int]]] = defaultdict(list)
    ice = {}
    for record in dev._plan(release, reservation, native, hashes):
        scene = record["scene"]
        if scene["split"] != "validation":
            continue
        bands = (dev._prepare(record, 0), dev._prepare(record, 1))
        xml = dev._bound(record["native_bands"][0]["annotation"])[1]
        when = datetime.fromisoformat(scene["acquisition_time"])
        daily, receipt = context.masie(when)
        ice[when.date().isoformat()] = receipt["sha256"]
        for roi in record["rois"]:
            dev.check_window(bands, roi["window"])
            x, y, w, h = roi["window"]
            dev._bound(roi["chip"])
            values = []
            for i, band in enumerate(bands):
                raw = dev._measure(roi, i)
                if raw.shape != (h, w) or raw.dtype != np.uint16:
                    raise ValueError("Unexpected native samples")
                values.append(band.calibration.to_sigma0_db(raw, y, x))
            image = np.ascontiguousarray(values, dtype="<f4")
            if (
                hashlib.sha256(image.tobytes()).hexdigest() != hashes[roi["id"]]
                or not np.isfinite(image).all()
                or np.any(image <= -60)
            ):
                raise ValueError("Invalid calibrated support")
            images[roi["id"]] = image
            outer, inner = (_grid_polygon(xml, roi["window"], k) for k in (0, 30))
            full, core = _water(outer, inner, land)
            cells = daily.ice(outer.centroid.x, outer.centroid.y, 3700)
            for key in (
                "overall",
                scene["region"],
                scene["epoch"],
                roi["regime"],
                " ".join((scene["region"], scene["epoch"], roi["regime"])),
            ):
                stats[key].append((full, core, cells["ice_cells"], cells["cells"]))
    strata = {}
    for key, rows in stats.items():
        water, support, positive, total = map(sum, zip(*rows, strict=True))
        strata[key] = dict(
            windows=len(rows),
            water_km2=round(water / 1e6, 4),
            supported_water_km2=round(support / 1e6, 4),
            fraction=round(support / water, 6),
            ice_cells=int(positive),
            cells=int(total),
        )
    return (
        dict(
            land_sha256=_LAND_SHA,
            masie_daily_sha256=ice,
            valid_dual_band_pixels=len(images) * 512**2,
            supported_pixels=len(images) * 452**2,
            estimated_water=strata,
            independently_measured_water_km2=0,
        ),
        images,
    )


def _local(prepare: bool) -> Row:
    from agents.phase8gb_screen import screen

    context = Context(ROOT, offline=True)
    land = _land()
    support, images = _coverage(STRtree(land.values), context)
    search, shortlist = screen(ROOT, STRtree(land.to_crs(3347).values), context)
    frozen = ROOT / "shortlist.json"
    if prepare:
        if RECEIPT.exists():
            recorded = audit._read(RECEIPT)["local"]
            if digest(recorded["transfer"]) != digest(support) or digest(
                recorded["search"]
            ) != digest(search):
                raise ValueError("Source drift since freeze")
        publish_once(frozen, _json(shortlist))
    if frozen.resolve() != frozen or read_metadata(frozen) != _json(shortlist):
        raise ValueError("Changed private shortlist")
    packet = phase8gb_pack.package(
        images, ROOT, create=prepare and not (ROOT / "key.json").exists()
    )
    return dict(transfer=support, search=search, review_packet=packet)


def report(*, local: bool = False, prepare: bool = False) -> Row:
    result: Row = {"schema": "tritoneye.phase8gb.v1", "public": public()}
    if local or prepare:
        result["local"] = _local(prepare)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local", action="store_true", help="Replay private inputs offline"
    )
    parser.add_argument(
        "--prepare",
        action="store_true",
        help="Create missing local shortlist and review packet once",
    )
    parser.add_argument(
        "--verify", action="store_true", help="Compare with published evidence"
    )
    args = parser.parse_args()
    actual = report(local=args.local, prepare=args.prepare)
    if args.verify:
        expected = audit._read(RECEIPT)
        if "local" not in actual:
            del expected["local"]
        if digest(actual) != digest(expected):
            raise ValueError("Phase 8G-B evidence changed")
        print(
            "Verified public and local evidence"
            if "local" in actual
            else "Verified public evidence only"
        )
    else:
        print(json.dumps(actual, sort_keys=True, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
