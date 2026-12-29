"""Phase 8G-A. Read-only regional evidence inventory, without any image I/O.

The public pass works in a clean checkout. The optional local pass reads only
the original, hash-bound JSON indexes, never the artifacts they describe.
"""

from __future__ import annotations

import argparse
import json
from collections import Counter, defaultdict
from itertools import combinations
from pathlib import Path
from typing import Any

from pyproj import Transformer
from shapely.geometry import box, shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import transform

from agents.acquisition import native_acquisition_group
from agents.artifacts import REPO_ROOT, digest, sha256_file
from agents.baseline_statistics import dependence_blocks

Row = dict[str, Any]
EVIDENCE = REPO_ROOT / "docs/evidence"
RECEIPT = EVIDENCE / "phase8ga_readiness.json"
BENCH = "datasets/nl_benchmark/v0.2.0"
TRANSFER = "hh_hv_transfer/v0.1.0"
SOURCES = {
    "source_supported/v0.1.0": "native_v011_02",
    "source_supported/v0.2.0": "followup_native_v010_01",
    "native_training/v0.1.0": "training_native_v010_01",
}


def _check(ok: bool, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def _read(path: Path) -> Row:
    _check(path.suffix == ".json" and path.resolve() == path, "Expected direct JSON")
    data = json.loads(path.read_bytes())
    if not isinstance(data, dict):
        raise ValueError("Expected a metadata object")
    return data


def _group(name: str) -> str:
    group = native_acquisition_group(name)
    if not group:
        raise ValueError("Invalid Sentinel acquisition")
    return group


def _inventory() -> dict[str, Row]:
    """Fixed public input list. Never follow paths supplied by a manifest."""
    paths = [
        f"{BENCH}/{key}.json"
        for key in ("manifest", "annotations", "status", "split_lock", "release")
    ]
    paths += [f"datasets/{key}/collection.json" for key in (TRANSFER, *SOURCES)]
    paths += [f"reservations/{key}/manifest.json" for key in ("hh_hv/v0.1.0", *SOURCES)]
    paths += [
        "datasets/allenai_nl/v0.1.0/manifest.json",
        "configs/reservations/label_admission_v010.lock.json",
    ]
    paths += [
        f"docs/evidence/{key}.json"
        for key in (
            "nl_baseline_v020_20261011",
            "label_admission_v010",
            "hh_hv_metrics_20261212",
            "phase5_complete",
            "phase5_hh_20261212",
            "phase5_observations_complete",
            "phase6_validation",
            "phase6_blind_v3",
            "phase7",
            "phase7_tracks",
            "phase7_blind_v4",
            "phase8a_collection",
            "phase8b_preregistration",
            "phase8f_summary",
            "ais_subset_20261011",
            "training_ais_coverage_v010",
            "collection_receipt_20261211",
            "shoreline_coverage_20261011",
            "snap_corroboration_20261014",
        )
    ]
    return {path: _read(REPO_ROOT / path) for path in paths}


def _benchmark(inputs: dict[str, Row]) -> tuple[Row, list[Row]]:
    manifest = inputs[f"{BENCH}/manifest.json"]
    status = inputs[f"{BENCH}/status.json"]
    baseline = inputs["docs/evidence/nl_baseline_v020_20261011.json"]
    release = inputs[f"{BENCH}/release.json"]
    _check(
        sha256_file(REPO_ROOT / BENCH / "release.json")
        == baseline["provenance"]["release_sha256"],
        "Wrong benchmark release",
    )
    for name in ("manifest", "status", "annotations", "split_lock"):
        file = f"{name}.json"
        _check(
            sha256_file(REPO_ROOT / BENCH / file) == release["files"][file],
            "Changed benchmark metadata",
        )
    locks = inputs[f"{BENCH}/split_lock.json"]["assignments"]
    rows = []
    for scene, lock in zip(manifest["scenes"], locks, strict=True):
        group = _group(scene["name"])
        _check(
            group == scene["acquisition_group"] == lock["acquisition_group"]
            and scene["split"] == lock["split"]
            and scene["name"] == lock["name"],
            "Benchmark assignment mismatch",
        )
        for roi in scene["rois"]:
            rows.append(
                dict(
                    roi,
                    collection=BENCH,
                    acquisition_group=group,
                    geographic_group=roi["group"],
                    product_id=scene["product_id"],
                    split=scene["split"],
                    region=scene["region"],
                    season=scene["season"],
                    bands="/".join(scene["polarizations"]),
                )
            )
    review = status["review_status"]
    _check(
        Counter((r["id"], r["split"]) for r in rows)
        == Counter((r["roi_id"], r["split"]) for r in review)
        and all(r["test_locked"] == (r["split"] == "test") for r in review)
        and not any(r["metric_ready"] or r["independently_reviewed"] for r in review),
        "Benchmark review or lock changed",
    )
    validation = [r for r in rows if r["split"] == "validation"]
    blocks = dependence_blocks(validation)
    selection = baseline["threshold_selection"]
    measured = baseline["validation_baseline"]
    targets = selection["targets"]
    _check(
        len(validation) == measured["areas"]
        and measured["measured_areas"] == 0
        and selection["selected_threshold"] is None
        and not any(t["admissible"] for t in selection["trials"]),
        "Reassess regional readiness against the new baseline",
    )
    return {
        "splits": Counter(r["split"] for r in rows),
        "areas_by_region_role_season_bands": Counter(
            f"{r['region']} {r['split']} {r['season']} {r['bands']}" for r in rows
        ),
        "first_pass_only": status["class_counts"],
        "validation_acquisitions": len({r["acquisition_group"] for r in validation}),
        "potential_validation_block_sizes": sorted(map(len, blocks)),
        "vv_vh_only_blocks": len(
            dependence_blocks([r for r in validation if r["bands"] == "vv/vh"])
        ),
        "measured_blocks": measured["independent_blocks"],
        "measured_areas": measured["measured_areas"],
        "validation_water": measured["coverage"],
        "provisional_targets": targets,
        "additional_blocks_if_all_qualify": max(
            0, targets["min_independent_blocks"] - len(blocks)
        ),
        "blocked_thresholds": len(selection["trials"]),
    }, rows


def _reserved(inputs: dict[str, Row]) -> tuple[Row, list[Row]]:
    register = inputs["docs/evidence/label_admission_v010.json"]
    lock = inputs["configs/reservations/label_admission_v010.lock.json"]["evidence"]
    metrics = inputs["docs/evidence/hh_hv_metrics_20261212.json"]
    _check(
        sha256_file(EVIDENCE / "label_admission_v010.json")
        == lock["sha256"]
        == metrics["original_admission_sha256"]
        and all(
            not (
                r["accuracy_truth_admitted"]
                or r["verified_negative"]
                or r["exploratory_training_admitted"]
            )
            for r in register["records"]
        ),
        "Review the updated admission register",
    )
    inventory = Counter(
        (r["collection"]["path"], r["area_id"], r["product_id"], r["split"])
        for r in register["inventory"]
    )
    hashes = {
        r["collection"]["path"]: r["collection"]["sha256"]
        for r in register["inventory"]
    }
    counts: Row = {}
    rows = []
    for key in (TRANSFER, *SOURCES):
        path = f"datasets/{key}/collection.json"
        collection = inputs[path]
        transfer = key == TRANSFER
        reservation = "hh_hv/v0.1.0" if transfer else key
        plan = inputs[f"reservations/{reservation}/manifest.json"]
        by_id = {
            s["product_id"] if transfer else s["id"]: s
            for s in plan["scenes" if transfer else "areas"]
        }
        areas = collection["areas"]
        _check(not collection["independent_review"], "Updated review status")
        if key != "native_training/v0.1.0":
            _check(
                sha256_file(REPO_ROOT / path) == hashes[path],
                "Collection changed since label admission",
            )
        group_key = "acquisition_group" if transfer else "native_acquisition_group"
        for area in areas:
            source = by_id[area["product_id"] if transfer else area["id"]]
            group = _group(source["name"])
            _check(
                group == source[group_key]
                and source["split"] == area["split"]
                and source["product_id"] == area["product_id"],
                "Reservation mismatch",
            )
            if path in hashes:
                inventory[path, area["id"], area["product_id"], area["split"]] -= 1
            rows.append(
                dict(
                    area,
                    collection=key,
                    acquisition_group=group,
                    geographic_group=source["geographic_group"],
                )
            )
        counts[key] = {
            "splits": Counter(a["split"] for a in areas),
            "acquisitions": len({_group(s["name"]) for s in by_id.values()}),
        }
    _check(not any(inventory.values()), "Admission inventory mismatch")
    extra = inputs["datasets/native_training/v0.1.0/collection.json"]
    _check(
        not extra["accuracy_truth_admitted"]
        and not extra["exploratory_training_admitted"],
        "Native training hold changed",
    )
    return {
        "collections": counts,
        "register_only": register["summary"],
        "additional_training_hypotheses": extra["class_counts"],
        "transfer_validation": {
            k: metrics[k]
            for k in (
                "validation_windows",
                "validation_acquisitions",
                "independently_reviewed_windows",
                "original_ignored_annotations_and_contexts",
            )
        },
    }, rows


def _overlap(rows: list[Row]) -> Row:
    roles: dict[str, set[str]] = defaultdict(set)
    places: dict[str, set[str]] = defaultdict(set)
    products: dict[str, set[str]] = defaultdict(set)
    for r in rows:
        roles[r["acquisition_group"]].add(r["split"])
        places[r["geographic_group"]].add(r["split"])
        products[r["product_id"]].add(r["collection"])
    _check(all(len(s) == 1 for s in roles.values()), "Acquisition crosses splits")
    _check(all(len(s) == 1 for s in places.values()), "Geographic group crosses splits")
    validation = [r for r in rows if r["split"] == "validation"]
    transfer = [r for r in validation if r["collection"] == TRANSFER]
    candidate = [r for r in validation if r["collection"] in (BENCH, TRANSFER)]
    return {
        "area_records": len(rows),
        "product_ids": len(products),
        "products_in_multiple_collections": sum(len(s) > 1 for s in products.values()),
        "native_acquisitions": len(roles),
        "transfer_validation_block_sizes": sorted(
            map(len, dependence_blocks(transfer))
        ),
        "benchmark_plus_transfer_design_only_blocks": len(dependence_blocks(candidate)),
        "area_roles": Counter(r["split"] for r in rows),
        "acquisition_roles": Counter(next(iter(s)) for s in roles.values()),
    }


def _windows(e: dict[str, Row]) -> Row:
    survey, hh = e["phase5_complete"], e["phase5_hh_20261212"]
    obs = e["phase5_observations_complete"]
    pilot, v3 = e["phase6_validation"], e["phase6_blind_v3"]
    study, tracks, v4 = e["phase7"], e["phase7_tracks"], e["phase7_blind_v4"]
    vv = survey["vv_vh"]
    roles = vv["available_reservations"]
    _check(
        digest(hh) == survey["hh_run"]
        and digest(obs) == survey["observation_run"]
        and digest(survey) == pilot["collection"]
        and {k: v for k, v in v3.items() if k != "provisional"} == pilot
        and roles == vv["planned_reservations"]
        and sum(roles.values()) == vv["calibrated"]
        and pilot["windows"] == roles["validation"]
        and not pilot["regional_accuracy_accepted"]
        and pilot["metrics"] is None,
        "Phase 5/6 reservation or validation mismatch",
    )
    total = study["development"]["all"]["windows"]
    _check(
        tracks["old"] == hh["private_sha256"]
        and study["analysis_sha256"] == v4["analysis_sha256"]
        and study["parent_acquisitions"]
        == len(tracks["passes"])
        == hh["acquisitions_reused"]
        and hh["windows"] == survey["hh_hv"]["new_windows"]
        and hh["windows"] + study["new_hh_windows"] == total
        and study["independent_new_passes"] == 0,
        "Phase 7 must retain its Phase 5 parents",
    )
    v7, seal = e["phase8a_collection"], e["phase8b_preregistration"]
    _check(
        digest(v7) == seal["phase8a_receipt_digest"]
        and v7["counts"] == seal["counts"]
        and all(
            _group(r["product"]) == r["acquisition_group"] for r in v7["acquisitions"]
        ),
        "V7 roster mismatch",
    )
    _check(
        all(
            r["labels_admitted"] == 0
            for r in (
                survey,
                hh,
                obs,
                study,
                tracks,
                v7["counts"],
                e["phase8f_summary"],
            )
        ),
        "Review new labels",
    )
    return {
        "phase5_vv_vh": {
            "windows": vv["calibrated"],
            "roles": roles,
            "sites": vv["by_site"],
            "verification": vv["verification"],
            "observation_screen_including_earlier_crop": obs["survey_context"],
            "phase6_subset": pilot["windows"],
            "phase6_empty_status_unknown": v3["provisional"]["agreement_only"][
                "empty_status_unknown"
            ],
        },
        "phase7_hh_hv": {
            "windows": total,
            "included_phase5": hh["windows"],
            "additional_crops": study["new_hh_windows"],
            "parent_passes": study["parent_acquisitions"],
            "v4_subset": v4["coverage"]["full"],
            "seasons_and_setting": {
                k: v["windows"]
                for k, v in study["development"].items()
                if k.startswith(("season/", "setting/"))
            },
        },
        "phase8a_and_8b_same_collection": {
            "counts": v7["counts"],
            "challenge_assignment": v7["challenge_strata"],
            "passes_by_recorded_licence": Counter(
                a["navigation"]["license"] for a in v7["acquisitions"]
            ),
        },
    }


def _references(inputs: dict[str, Row], e: dict[str, Row]) -> Row:
    ais = e["ais_subset_20261011"]
    # SAFE and COG can have different suffixes and UUIDs for the same slice.
    scenes = inputs[f"{BENCH}/manifest.json"]["scenes"]
    slices = {tuple(r["product"].split("_")[:8]) for r in ais["scenes"]}
    shared = [s for s in scenes if tuple(s["name"].split("_")[:8]) in slices]
    archive = e["training_ais_coverage_v010"]
    recording = e["collection_receipt_20261211"]
    coast = e["shoreline_coverage_20261011"]
    external = inputs["datasets/allenai_nl/v0.1.0/manifest.json"]
    _check(
        not (
            external["training_allowed"]
            or external["evaluation_allowed"]
            or external["threshold_selection_allowed"]
        ),
        "Check quarantine",
    )
    return {
        "historical_ais_subset_scenes": len(slices),
        "ais_subset_slices_shared_with_benchmark": len(shared),
        "benchmark_areas_on_shared_slices": sum(len(s["rois"]) for s in shared),
        "training_regions_with_new_tight_cd_support": sum(
            r["new_eligible_slices_with_tight_support"] > 0 for r in archive["regions"]
        ),
        "targeted_cell_moving_reports": [
            r["cell_moving_reports"] for r in recording["windows"]
        ],
        "confirmed_icebergs_in_snap_study": e["snap_corroboration_20261014"][
            "independently_confirmed"
        ],
        "shoreline_controls_in_pilot": sum(
            a["controls_in_roi"] for a in coast["areas"]
        ),
        "allenai_quarantine": {
            k: external[k]
            for k in (
                "prepared_windows",
                "prepared_points",
                "empty_windows_not_confirmed_negative",
            )
        },
        "arctic_8f_passes_excluded": e["phase8f_summary"]["passes"],
    }


def _footprints(rows: list[Row], separation: int) -> Row:
    """Use the benchmark projection for ROI polygons, not scene envelopes."""
    project = Transformer.from_crs(4326, 3347, always_xy=True).transform
    polygons = [transform(project, shape(r["geometry"])) for r in rows]
    _check(all(p.is_valid and p.area > 0 for p in polygons), "Invalid footprint")
    distances = []
    same_pass = repeated = across = 0
    for i, j in combinations(range(len(rows)), 2):
        a, b = rows[i], rows[j]
        left, right = polygons[i], polygons[j]
        if a["split"] != b["split"]:
            distances.append(left.distance(right))
        if left.intersection(right).area > 0:
            if a["acquisition_group"] == b["acquisition_group"]:
                same_pass += 1
            else:
                repeated += 1
            across += a["collection"] != b["collection"]
    _check(min(distances) >= separation, "Cross-split spatial separation failed")
    return {
        "areas": len(rows),
        "cross_split_pairs": len(distances),
        "minimum_cross_split_distance_m_floor": int(min(distances)),
        "overlapping_pairs_same_acquisition": same_pass,
        "overlapping_pairs_other_acquisitions": repeated,
        "overlapping_pairs_between_collections": across,
    }


def _vessel_boxes(area: Row, labels: list[Row]) -> list[BaseGeometry]:
    x, y = area["window"][:2]
    boxes: list[BaseGeometry] = []
    for label in labels:
        if (
            label["product_id"] == area["product_id"]
            and label.get("roi_id", label.get("area_id")) == area["id"]
            and label.get("class", label.get("interpretation"))
            in ("vessel", "provisional_vessel")
        ):
            left, top, right, bottom = label["bbox_px"]
            boxes.append(box(x + left, y + top, x + right, y + bottom))
    return boxes


def _local_areas(inputs: dict[str, Row], rows: list[Row]) -> Row:
    """Join the redacted sources back to the native grid using only JSON."""
    prepared = {}
    for key, folder in SOURCES.items():
        path = REPO_ROOT / "data/source_supported" / folder / "manifest.json"
        ref = inputs[f"datasets/{key}/collection.json"]["prepared"]
        prepared_index = _read(path)
        _check(sha256_file(path) == ref["sha256"], "Changed preparation manifest")
        for product in prepared_index["products"]:
            for a in product["areas"]:
                prepared[a["product_id"], a["id"], a["split"]] = a
    areas = []
    for r in rows:
        if r["collection"] in SOURCES:
            data = prepared.pop((r["product_id"], r["id"], r["split"]))
            r = dict(r, geometry=data["geometry"], window=data["window"])
        areas.append(r)
    _check(not prepared, "Unmatched local area")
    result = _footprints(areas, inputs[f"{BENCH}/manifest.json"]["separation_m"])
    # Compare boxes only in an identical product's native column/row grid.
    objects = inputs[f"{BENCH}/annotations.json"]["objects"]
    records = inputs["docs/evidence/label_admission_v010.json"]["records"]
    nested = coincident = 0
    for a, b in combinations(areas, 2):
        if (
            a["collection"] != BENCH
            or b["collection"] not in SOURCES
            or a["product_id"] != b["product_id"]
        ):
            continue
        x, y, w, h = a["window"]
        i, j, u, v = b["window"]
        if x <= i and y <= j and i + u <= x + w and j + v <= y + h:
            nested += 1
            coincident += sum(
                outer.covers(inner)
                for outer in _vessel_boxes(a, objects)
                for inner in _vessel_boxes(b, records)
            )
    return {
        **result,
        "source_crops_inside_benchmark": nested,
        "provisional_vessel_boxes_nested_on_same_grid": coincident,
    }


def _local_windows(e: dict[str, Row], rows: list[Row], external: Row) -> Row:
    root = REPO_ROOT / "data/public_navigation"
    survey = e["phase5_complete"]
    index = _read(root / "phase5/runs" / digest(survey) / "private.json")
    hh = _read(root / "phase5/hh/private.json")
    extra = _read(root / "phase7/index.json")
    _check(
        digest(index) == survey["private_sha256"]
        and digest(hh) == e["phase5_hh_20261212"]["private_sha256"]
        and digest(extra) == e["phase7_tracks"]["index"],
        "Changed survey or development index",
    )
    vv = [r for r in index["windows"] if r["bands"] == ["VV", "VH"]]
    parents = {r["acquisition_group"] for r in hh["windows"]}
    windows = hh["windows"] + extra["windows"]
    _check(
        Counter(r["reservation"] for r in vv)
        == survey["vv_vh"]["available_reservations"]
        and parents == {r["group"] for r in extra["windows"]}
        and parents
        == {r["group"] for r in index["windows"] if r["bands"] == ["HH", "HV"]}
        and len({r["sigma0_sha256"] for r in windows}) == len(windows)
        and extra["split"] == "development_only",
        "Survey assignments or Phase 7 lineage changed",
    )
    groups = {
        "five_area_collections": {r["acquisition_group"] for r in rows},
        "survey_vv_vh": {r["group"] for r in vv},
        "development_hh_hv": parents,
        "v7": {r["acquisition_group"] for r in e["phase8a_collection"]["acquisitions"]},
        "quarantine": {_group(r["name"]) for r in external["sources"]},
    }
    return {
        "distinct_acquisitions_by_pool": {k: len(v) for k, v in groups.items()},
        "groups_shared_between_pools": sum(
            len(a & b) for a, b in combinations(groups.values(), 2)
        ),
        "hh_hv_by_region_and_season": Counter(
            ("Labrador Sea" if r["site"].startswith("labrador_") else "Avalon")
            + " "
            + r["season"]
            for r in windows
        ),
    }


def audit(*, local: bool = False) -> Row:
    inputs = _inventory()
    e = {Path(k).stem: v for k, v in inputs.items() if k.startswith("docs/evidence/")}
    benchmark, primary = _benchmark(inputs)
    reserved, other = _reserved(inputs)
    rows = primary + other
    public = {
        "canonical_input_sha256": {k: digest(v) for k, v in inputs.items()},
        "benchmark": benchmark,
        "additional_areas": reserved,
        "five_collections": _overlap(rows),
        "windows": _windows(e),
        "supporting_evidence": _references(inputs, e),
    }
    report: Row = {"schema": "tritoneye.phase8ga.v1", "public": public}
    if local:
        report["local_metadata"] = {
            "footprints": _local_areas(inputs, rows),
            "windows": _local_windows(
                e, rows, inputs["datasets/allenai_nl/v0.1.0/manifest.json"]
            ),
        }
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local", action="store_true", help="Also check six private JSON indexes"
    )
    parser.add_argument(
        "--verify", action="store_true", help="Compare with the published audit"
    )
    args = parser.parse_args()
    report = audit(local=args.local)
    if args.verify:
        expected = _read(RECEIPT)
        if not args.local:
            del expected["local_metadata"]
        _check(digest(report) == digest(expected), "Phase 8G-A evidence changed")
        print(
            "Verified public and local metadata"
            if args.local
            else "Verified public metadata only"
        )
    else:
        print(json.dumps(report, indent=2, sort_keys=True, allow_nan=False))


if __name__ == "__main__":
    main()
