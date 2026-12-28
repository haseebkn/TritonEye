"""Replay physical shoreline and buffer policy on cached NL detections.

This never re-runs inference, overwrites old missions or invents vessel labels.
Source and derived outputs remain distinct. Use --manifest for explicit scope.
"""

import argparse
import json
from pathlib import Path
from typing import Any

from agents.acquisition import native_acquisition_group, require_product
from agents.ais_validation import parse_utc
from agents.artifacts import sha256_file
from agents.association_overlay import provenance
from agents.coastal_benchmark import compare_buffers
from agents.coastal_policy import annotations
from agents.correlation.correlation_agent import (
    correlate_targets,
    summarize_correlation,
    write_targets,
)
from agents.evaluate.evaluate_agent import evaluate, swath_hull
from agents.inference.inference_agent import classify_surfaces, load_yaml_config
from agents.nl_benchmark import require_development_scene
from agents.report.report_agent import build_html_report
from agents.run_versions import digest
from agents.sar_support import detection_point, joint_sar_points


def replay(root: Path, manifest_path: Path, output_dir: Path) -> dict[str, Any]:
    if output_dir.exists() or output_dir.is_symlink():
        raise ValueError(
            "Fresh output directory required; source evidence is immutable"
        )
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    inputs = []
    product_ids = set()
    source_paths = [manifest_path, root / "configs/model.yaml"]
    for scene in manifest["scenes"]:
        source_payload = root / scene["payload"]
        payload = json.loads(source_payload.read_text(encoding="utf-8"))
        require_product(payload, scene["product_id"])
        if scene["product_id"] in product_ids:
            raise ValueError("Duplicate replay product destination")
        product_ids.add(scene["product_id"])
        detection_path = Path(payload["detections_geojson"])
        source_paths.extend(
            [source_payload, detection_path, Path(payload["ais_telemetry"])]
            + [Path(path) for path in payload["sar_bands"].values()]
        )
        if scene.get("independent_labels"):
            source_paths.append(root / scene["independent_labels"])
        detections = json.loads(detection_path.read_text(encoding="utf-8"))
        if "sar_product_id" in detections:
            require_product(detections, scene["product_id"])
        if "acquisition_time" in detections and (
            parse_utc(detections["acquisition_time"]) is None
            or parse_utc(detections["acquisition_time"])
            != parse_utc(payload["acquisition_time"])
        ):
            raise ValueError("Conflicting detection acquisition time")
        declared_names = {
            record["sar_product"]
            for record in (payload, detections)
            if record.get("sar_product") is not None
        }
        if scene.get("name"):
            declared_names.add(scene["name"])
        if len(declared_names) > 1:
            raise ValueError("Conflicting detection native product name")
        require_development_scene(scene["product_id"], scene, payload, detections)
        if scene.get("independent_labels") and scene["split"] != "validation":
            raise ValueError("Labelled buffer trials require validation scene split")
        inputs.append((scene, source_payload, payload, detection_path, detections))
    config = load_yaml_config(str(root / "configs/model.yaml"))
    registry_path = root / manifest["controls_registry"]
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    source_paths.extend(
        [registry_path]
        + [registry_path.parent / c["path"] for c in registry["collections"]]
    )
    if any(
        path.resolve().is_relative_to(output_dir.resolve()) for path in source_paths
    ):
        raise ValueError("Replay destination aliases source evidence")
    output_dir.mkdir(parents=True)
    results = []
    for scene, source_payload, payload, detection_path, detections in inputs:
        detections["sar_product_id"] = scene["product_id"]
        detections["acquisition_time"] = payload["acquisition_time"]
        native_name = (
            payload.get("sar_product")
            or detections.get("sar_product")
            or scene.get("name")
        )
        if native_name:
            detections["sar_product"] = native_name
            detections["acquisition_group"] = native_acquisition_group(native_name)
        from shapely.geometry import shape

        centres = [
            detection_point(shape(f["geometry"]), f.get("properties") or {})
            for f in detections["features"]
        ]
        bands = payload["sar_bands"]
        vv = bands["VV"]
        valid = joint_sar_points(bands, centres)
        footprint = swath_hull(vv)
        surfaces, distances, metadata = classify_surfaces(
            [p.x for p in centres],
            [p.y for p in centres],
            footprint.bounds,
            str(root),
            config,
        )
        physical = metadata.pop("physical_surfaces", [])
        detections["shoreline_status"] = metadata.get("status", "unavailable")
        infrastructure = metadata.pop("infrastructure_flags", [])
        for i, feature in enumerate(detections["features"]):
            # Drop stale policy fields before constructing the new annotations.
            feature["properties"].update(
                annotations(
                    physical[i] if surfaces is not None else "unknown",
                    float(distances[i]) if surfaces is not None else None,
                    float(config["landmask"]["coastal_buffer_m"]),
                    bool(infrastructure[i]) if surfaces is not None else False,
                )
            )
        detections["features"] = [
            f for f, keep in zip(detections["features"], valid) if keep
        ]
        directory = output_dir / scene["product_id"]
        directory.mkdir()
        derived_detections = directory / "detections.geojson"
        derived_detections.write_text(
            json.dumps(detections, indent=2, allow_nan=False), encoding="utf-8"
        )
        coverage = []
        for collection in registry["collections"]:
            controls_path = registry_path.parent / collection["path"]
            controls = json.loads(controls_path.read_text(encoding="utf-8"))
            checks = controls["features"]
            imaged = joint_sar_points(bands, [shape(f["geometry"]) for f in checks])
            coverage.append(
                {
                    "location": collection["location"],
                    "controls_total": len(checks),
                    "controls_on_valid_scene_pixels": sum(imaged),
                    "controls_sha256": sha256_file(controls_path),
                    "reference": controls["reference"],
                    "scope": (
                        "Sparse physical shoreline controls, "
                        "not accuracy over the whole swath"
                    ),
                }
            )
        required = set(scene["locations_to_check"])
        checked_locations = {
            c["location"] for c in coverage if c["controls_on_valid_scene_pixels"] > 0
        }
        if not required <= checked_locations:
            raise ValueError(
                "Inventory claims locations with no controls on valid scene pixels"
            )
        labels_path = (
            root / scene["independent_labels"]
            if scene.get("independent_labels")
            else None
        )
        labels = (
            json.loads(labels_path.read_text(encoding="utf-8")) if labels_path else None
        )
        if labels is not None:
            label_centres = [shape(f["geometry"]).centroid for f in labels["features"]]
            if not all(joint_sar_points(bands, label_centres)):
                raise ValueError("Benchmark labels outside valid SAR pixels")
            label_surfaces, label_distances, label_metadata = classify_surfaces(
                [p.x for p in label_centres],
                [p.y for p in label_centres],
                footprint.bounds,
                str(root),
                config,
            )
            for i, feature in enumerate(labels["features"]):
                feature["properties"].update(
                    annotations(
                        (
                            label_metadata["physical_surfaces"][i]
                            if label_surfaces is not None
                            else "unknown"
                        ),
                        (
                            float(label_distances[i])
                            if label_surfaces is not None
                            else None
                        ),
                        float(config["landmask"]["coastal_buffer_m"]),
                    )
                )
        benchmark = compare_buffers(
            detections,
            labels,
            scene["product_id"],
            buffers_m=manifest["buffers_m"],
        )
        payload.update(
            {"detections_geojson": str(derived_detections), "landmask": metadata}
        )
        evaluation = evaluate(payload)
        targets = correlate_targets(
            str(derived_detections),
            payload["ais_telemetry"],
            payload["acquisition_time"],
            ais_coverage=payload["spatial_bounds"].get("ais_coverage", "unknown"),
            analysis_region=payload["spatial_bounds"].get("analysis_region"),
            sar_bands=bands,
        )
        source = provenance(payload, detections)
        write_targets(directory / "correlation.geojson", targets, source)
        write_targets(
            directory / "coastal_research.geojson",
            targets.loc[targets.coastal_review_required],
            source,
        )
        write_targets(
            directory / "open_water_research.geojson",
            targets.loc[targets.association_eligible],
            source,
        )
        payload["evaluation"] = evaluation
        payload["correlation_summary"] = summarize_correlation(targets)
        correlations = json.loads((directory / "correlation.geojson").read_text())
        (directory / "report.html").write_text(
            build_html_report(payload, detections, correlations), encoding="utf-8"
        )
        result = {
            "product_id": scene["product_id"],
            "acquisition_time": payload["acquisition_time"],
            "split": scene["split"],
            "source_payload_sha256": sha256_file(source_payload),
            "source_detections_sha256": sha256_file(detection_path),
            "derived_detections_sha256": sha256_file(derived_detections),
            "source_labels_sha256": sha256_file(labels_path) if labels_path else None,
            "valid_pixel_returns": len(detections["features"]),
            "outside_valid_pixels": sum(not keep for keep in valid),
            "landmask": metadata,
            "regional_coverage": coverage,
            "buffer_trials": benchmark,
            "ais_evaluation": evaluation,
            "correlation_summary": payload["correlation_summary"],
        }
        (directory / "result.json").write_text(
            json.dumps(result, indent=2, allow_nan=False), encoding="utf-8"
        )
        results.append(result)
    output = {
        "inventory_sha256": sha256_file(manifest_path),
        "configuration_sha256": digest(config),
        "code_sha256": {
            p.name: sha256_file(p)
            for p in (
                Path(__file__),
                Path(__file__).with_name("coastal_policy.py"),
                Path(__file__).with_name("coastal_benchmark.py"),
                Path(__file__).with_name("landmask.py"),
                Path(__file__).with_name("sar_support.py"),
            )
        },
        "status": (
            "measured_validation"
            if all(r["buffer_trials"]["trials"][0]["measured"] for r in results)
            and results
            else "prebenchmark_unmeasured"
        ),
        "scenes": results,
        "not_covered": manifest["not_covered"],
        "limitation": (
            "No province-wide validation; no buffer selected "
            "or promoted from unlabelled returns"
        ),
    }
    (output_dir / "summary.json").write_text(
        json.dumps(output, indent=2, allow_nan=False), encoding="utf-8"
    )
    return output


def main() -> None:
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--manifest",
        type=Path,
        default=root / "configs/benchmarks/nl_coastal_inventory.json",
    )
    parser.add_argument("--output-dir", type=Path, required=True)
    args = parser.parse_args()
    output = replay(root, args.manifest, args.output_dir)
    print(
        json.dumps(
            {
                "status": output["status"],
                "products": [s["product_id"] for s in output["scenes"]],
                "summary": str(args.output_dir / "summary.json"),
            },
            indent=2,
        )
    )


if __name__ == "__main__":
    main()
