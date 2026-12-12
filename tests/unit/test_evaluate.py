import json
import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import numpy as np
import pytest
import rasterio
from pyproj import Transformer
from rasterio.control import GroundControlPoint
from rasterio.io import MemoryFile
from rasterio.transform import from_origin
from shapely.geometry import Point, box, mapping

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "..")))

from agents.association import real_ais_source
from agents.correlation.correlation_agent import correlate_targets
from agents.evaluate.evaluate_agent import evaluate, flatten_metrics, swath_hull
from agents.sar_support import detection_point

ACQ = "2026-08-18 09:15:00"


def write_gcp_raster(path: Path) -> None:
    """A georeferenced raster whose GCP hull spans lon -53..-52, lat 47..48."""
    gcps = [
        GroundControlPoint(
            row=float(r), col=float(c), x=-53.0 + c / 1000.0, y=48.0 - r / 1000.0
        )
        for r in (0, 1000)
        for c in (0, 1000)
    ]
    profile = dict(driver="GTiff", dtype="uint8", width=1001, height=1001, count=1)
    with MemoryFile() as mem:
        with mem.open(gcps=gcps, crs="EPSG:4326", **profile) as dst:
            dst.write(np.ones((1001, 1001), "uint8"), 1)
        data = mem.read()
    path.write_bytes(data)


def write_detections(path: Path, points: List[Tuple[float, float]]) -> None:
    """Small square polygons centred on each (lon, lat)."""
    feats = []
    for i, (lon, lat) in enumerate(points):
        d = 0.0005
        ring = [
            [lon - d, lat - d],
            [lon + d, lat - d],
            [lon + d, lat + d],
            [lon - d, lat + d],
            [lon - d, lat - d],
        ]
        feats.append(
            {
                "type": "Feature",
                "id": i,
                "geometry": {"type": "Polygon", "coordinates": [ring]},
                "properties": {
                    "target_id": f"TRITON-{i:03d}",
                    "confidence": 0.9,
                    "surface": "water",
                },
            }
        )
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}))


def write_ais(path: Path, vessels: List[Tuple[int, float, float]]) -> None:
    lines = ["mmsi,lat,lon,timestamp,speed_knots,course_deg"]
    for mmsi, lon, lat in vessels:
        lines.append(f"{mmsi},{lat},{lon},{ACQ},10.0,90.0")
    path.write_text("\n".join(lines) + "\n")


def build_payload(
    tmp_path: Path,
    detections: List[Tuple[float, float]],
    vessels: List[Tuple[int, float, float]],
    coverage: str = "partial",
) -> Dict[str, Any]:
    raster = tmp_path / "vv.tif"
    det = tmp_path / "detections.geojson"
    ais = tmp_path / "ais.csv"
    write_gcp_raster(raster)
    vh = tmp_path / "vh.tif"
    vh.write_bytes(raster.read_bytes())
    write_detections(det, detections)
    write_ais(ais, vessels)
    return {
        "mission_id": "mission_test",
        "acquisition_time": ACQ,
        "sar_bands": {"VV": str(raster), "VH": str(vh)},
        "processing": {"complete": True, "detector": "xview3"},
        "detections_geojson": str(det),
        "ais_telemetry": str(ais),
        "spatial_bounds": {"ais_coverage": coverage},
    }


# --------------------------------------------------------------------------


def test_perfect_recall(tmp_path: Path) -> None:
    v = [(316000001, -52.5, 47.5), (316000002, -52.6, 47.6)]
    payload = build_payload(
        tmp_path, [(-52.5, 47.5), (-52.6, 47.6)], [(m, lon, lat) for m, lon, lat in v]
    )
    ev = evaluate(payload)
    assert ev["scored"]
    assert ev["ais_vessels_in_swath"] == 2
    assert ev["matched"] == 2
    assert ev["recall_all"] == 1.0


def test_zero_recall_when_detections_are_elsewhere(tmp_path: Path) -> None:
    payload = build_payload(
        tmp_path,
        [(-52.1, 47.1)],  # far from the vessel
        [(316000001, -52.9, 47.9)],
    )
    ev = evaluate(payload)
    assert ev["scored"]
    assert ev["matched"] == 0
    assert ev["recall_all"] == 0.0


def test_vessels_outside_swath_are_not_counted(tmp_path: Path) -> None:
    # A vessel well outside the GCP hull was never imaged, so counting it as a
    # miss would understate recall.
    payload = build_payload(
        tmp_path,
        [(-52.5, 47.5)],
        [(316000001, -52.5, 47.5), (316000002, -10.0, 10.0)],
    )
    ev = evaluate(payload)
    assert ev["ais_vessels_in_swath"] == 1
    assert ev["recall_all"] == 1.0


def test_no_ais_coverage_is_unscored_not_zero(tmp_path: Path) -> None:
    # The critical distinction: missing telemetry must not look like a detector
    # that found nothing.
    payload = build_payload(
        tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)], coverage="none"
    )
    ev = evaluate(payload)
    assert ev["scored"] is False
    assert "recall_all" not in ev
    assert "no real AIS observations" in ev["reason"]


def test_mock_coverage_is_unscored(tmp_path: Path) -> None:
    payload = build_payload(
        tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)], coverage="mock"
    )
    ev = evaluate(payload)
    assert ev["scored"] is False


def test_empty_detections_scores_zero_not_error(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [], [(316000001, -52.5, 47.5)])
    ev = evaluate(payload)
    assert ev["scored"]
    assert ev["detections"] == 0
    assert ev["recall_all"] == 0.0


def test_flatten_metrics_produces_numeric_only() -> None:
    ev = {
        "scored": True,
        "ais_vessels_in_swath": 10,
        "matched": 3,
        "recall_all": 0.3,
        "reason": "should be dropped",
        "by_length": {"50_100m": {"in_swath": 4, "matched": 1, "recall": 0.25}},
    }
    flat = flatten_metrics(ev)
    assert flat["eval.recall_all"] == 0.3
    assert flat["eval.matched"] == 3.0
    assert flat["eval.recall_50_100m"] == 0.25
    assert flat["eval.count_50_100m"] == 4.0
    assert all(isinstance(v, float) for v in flat.values())
    assert "reason" not in flat


def test_one_detection_cannot_inflate_recall_for_two_ais_vessels(
    tmp_path: Path,
) -> None:
    payload = build_payload(
        tmp_path,
        [(-52.5, 47.5)],
        [(316000001, -52.5, 47.5), (316000002, -52.501, 47.5)],
    )
    ev = evaluate(payload)
    assert ev["matched"] == 1
    assert ev["recall_all"] == 0.5
    assert ev["raw_ambiguous_targets"] == 1
    assert ev["precision"] is None
    assert ev["false_positive_rate"] is None


def test_affine_projected_swath_is_nonempty_and_reprojected(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    raster = Path(payload["sar_bands"]["VV"])
    x, y = Transformer.from_crs(4326, 32622, always_xy=True).transform(-52.5, 47.5)
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        width=100,
        height=100,
        count=1,
        dtype="uint16",
        crs="EPSG:32622",
        transform=from_origin(x - 500, y + 500, 10, 10),
    ) as dst:
        dst.write(np.ones((100, 100), dtype="uint16"), 1)
    Path(payload["sar_bands"]["VH"]).write_bytes(raster.read_bytes())
    hull = swath_hull(str(raster))
    assert not hull.is_empty
    assert hull.covers(Point(-52.5, 47.5))
    assert evaluate(payload)["recall_all"] == 1


def test_projected_gcp_hull_is_reprojected(tmp_path: Path) -> None:
    raster = tmp_path / "projected_gcps.tif"
    transform = Transformer.from_crs(4326, 32622, always_xy=True)
    gcps = []
    for row, lat in [(0, 48.0), (100, 47.0)]:
        for col, lon in [(0, -53.0), (100, -52.0)]:
            x, y = transform.transform(lon, lat)
            gcps.append(GroundControlPoint(row=row, col=col, x=x, y=y))
    with rasterio.open(
        raster,
        "w",
        driver="GTiff",
        width=101,
        height=101,
        count=1,
        dtype="uint8",
        gcps=gcps,
        crs="EPSG:32622",
    ) as dst:
        dst.write(np.ones((101, 101), dtype="uint8"), 1)
    assert swath_hull(str(raster)).covers(Point(-52.5, 47.5))


def test_nodata_pixels_do_not_enter_ais_denominator(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    with rasterio.open(payload["sar_bands"]["VV"], "r+") as dst:
        dst.write(np.zeros((1001, 1001), dtype="uint8"), 1)
    ev = evaluate(payload)
    assert ev["scored"] is False
    assert ev["ais_vessels_in_swath"] == 0


def test_raw_and_eligible_recall_are_distinct(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    path = Path(payload["detections_geojson"])
    data = json.loads(path.read_text())
    data["features"][0]["properties"]["surface"] = "coastal"
    path.write_text(json.dumps(data))
    ev = evaluate(payload)
    assert ev["recall_raw"] == 1
    assert ev["recall_eligible"] == 0
    assert ev["ais_vessels_in_swath"] == 1


def test_stale_ais_cannot_be_evaluation_truth(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    path = Path(payload["ais_telemetry"])
    path.write_text(path.read_text().replace(ACQ, "2026-08-18T08:00:00Z"))
    ev = evaluate(payload)
    assert ev["scored"] is False
    assert "recall_all" not in ev


def test_incomplete_and_mock_processing_are_unscored(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    payload["processing"] = {"complete": False, "detector": "xview3"}
    assert evaluate(payload)["scored"] is False
    payload["processing"] = {"complete": True, "detector": "mock"}
    assert evaluate(payload)["scored"] is False


@pytest.mark.parametrize(
    "processing",
    [
        None,
        {},
        {"detector": "xview3"},
        {"complete": True},
        {"complete": "true", "detector": "xview3"},
        {"complete": True, "detector": "unverified"},
        {"complete": True, "detector": "xview3", "tiles_failed": 1},
    ],
)
def test_invalid_processing_never_scores(
    tmp_path: Path, processing: dict[str, Any] | None
) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    if processing is None:
        del payload["processing"]
    else:
        payload["processing"] = processing
    ev = evaluate(payload)
    assert not ev["scored"] and "recall_all" not in ev
    assert "processing" in ev["reason"]


@pytest.mark.parametrize(
    "coverage", [None, False, "", "unknown", "unavailable", "parital", "complete"]
)
def test_only_explicit_observed_ais_sources_are_accepted(coverage: object) -> None:
    assert not real_ais_source(coverage)
    assert real_ais_source("partial")
    assert real_ais_source("aisstream")


@pytest.mark.parametrize("failure", ["missing", "aliased", "wrong_grid"])
def test_unverified_vh_cannot_be_used_for_evaluation(
    tmp_path: Path, failure: str
) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    bands = payload["sar_bands"]
    if failure == "missing":
        del bands["VH"]
    elif failure == "aliased":
        bands["VH"] = bands["VV"]
    else:
        with rasterio.open(
            bands["VH"],
            "w",
            driver="GTiff",
            width=100,
            height=100,
            count=1,
            dtype="uint8",
            crs=4326,
            transform=from_origin(-53, 48, 0.01, 0.01),
        ) as dst:
            dst.write(np.ones((100, 100), dtype="uint8"), 1)
    ev = evaluate(payload)
    assert not ev["scored"] and "recall_all" not in ev
    assert "SAR validity" in ev["reason"]
    with pytest.raises(ValueError, match="VV"):
        correlate_targets(
            payload["detections_geojson"],
            payload["ais_telemetry"],
            ACQ,
            ais_coverage="partial",
            sar_bands=bands,
        )


def test_vh_padding_excludes_both_track_and_detection_before_matching(
    tmp_path: Path,
) -> None:
    # First track and first target share an invalid VH pixel. Both lie close
    # enough to compete for the second pair if either escapes the shared mask.
    payload = build_payload(
        tmp_path,
        [(-52.5005, 47.5005), (-52.4965, 47.5005)],
        [(316000001, -52.5005, 47.5005), (316000002, -52.4965, 47.5005)],
    )
    with rasterio.open(payload["sar_bands"]["VH"], "r+") as dst:
        data = dst.read(1)
        data[:, :501] = 0
        dst.write(data, 1)
    ev = evaluate(payload)
    targets = correlate_targets(
        payload["detections_geojson"],
        payload["ais_telemetry"],
        ACQ,
        ais_coverage="partial",
        sar_bands=payload["sar_bands"],
    )
    assert ev["scene_support"] == targets.attrs["scene_support"]
    assert ev["scene_support"]["pixel_support"] == "joint_vv_vh"
    assert ev["scene_support"]["target_source"] == "legacy_geometry_centroid"
    assert ev["scene_support"]["ais_outside_valid_pixels"] == 1
    assert list(targets.edge_competitor_count) == [0, 1]
    assert ev["ais_vessels_in_swath"] == targets.attrs["ais_positions"] == 1
    assert ev["raw_detections_in_valid_region"] == ev["matched"] == 1
    assert ev["raw_ambiguous_targets"] == 0
    assert list(targets.correlation_status) == [
        "excluded_invalid_sar",
        "ais_associated",
    ]
    assert not targets.iloc[0].association_eligible


def test_display_extent_is_not_a_region_or_position_measurement(tmp_path: Path) -> None:
    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    # The native target is inside this narrow region. The marker extends
    # beyond it and its centroid lies outside the region and the match gate.
    region = mapping(box(-52.502, 47.49, -52.498, 47.51))
    payload["spatial_bounds"]["analysis_region"] = region
    path = Path(payload["detections_geojson"])
    doc = json.loads(path.read_text())
    feature = doc["features"][0]
    feature["geometry"] = mapping(box(-52.501, 47.49, -52.47, 47.51))
    feature["properties"].update(target_lon=-52.5, target_lat=47.5)
    path.write_text(json.dumps(doc))
    ev = evaluate(payload)
    targets = correlate_targets(
        str(path),
        payload["ais_telemetry"],
        ACQ,
        ais_coverage="partial",
        analysis_region=region,
        sar_bands=payload["sar_bands"],
    )
    assert ev["scene_support"]["target_source"] == "native"
    assert ev["matched"] == ev["matched_eligible"] == 1
    assert targets.iloc[0].association_distance_m == pytest.approx(0)


@pytest.mark.parametrize(
    "properties",
    [
        {"target_lon": -52.5},
        {"target_lat": 47.5},
        {"target_lon": float("nan"), "target_lat": 47.5},
        {"target_lon": -51.5, "target_lat": 47.5},
    ],
)
def test_invalid_native_properties_do_not_fall_back_to_marker(
    properties: dict[str, float],
) -> None:
    with pytest.raises(ValueError, match="target"):
        detection_point(box(-52.6, 47.4, -52.4, 47.6), properties)


def test_coastal_and_open_water_have_independent_ais_denominators(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import geopandas as gpd

    from agents.coastal_policy import annotations
    from agents.landmask import LandMask, local_aeqd_crs

    payload = build_payload(
        tmp_path,
        [(-52.5, 47.5), (-52.6, 47.6)],
        [(316000001, -52.5, 47.5), (316000002, -52.6, 47.6)],
    )
    path = Path(payload["detections_geojson"])
    document = json.loads(path.read_text())
    document["features"][0]["properties"].update(annotations("water", 100))
    document["features"][1]["properties"].update(annotations("water", 1000))
    path.write_text(json.dumps(document))
    crs = local_aeqd_crs((-53, 47, -52, 48))
    land = gpd.GeoSeries([box(-52.498, 47.49, -52.48, 47.51)], crs=4326).to_crs(crs)
    mask = LandMask(land, crs, "synthetic", "test fixture")
    mask.validation = {"status": "passed", "scope": "synthetic fixture"}
    monkeypatch.setattr(LandMask, "for_footprint", lambda *args, **kwargs: mask)
    payload["landmask"] = {"status": "ok", "coastal_buffer_m": 300, "source": "osm"}
    evaluation = evaluate(payload)
    strata = evaluation["by_coastal_regime"]["strata"]
    assert strata["harbour_coastal"]["observed_ais_vessels"] == 1
    assert strata["harbour_coastal"]["matched_raw"] == 1
    assert strata["harbour_coastal"]["missed_open_water_eligible"] == 1
    assert strata["open_water"]["matched_open_water_eligible"] == 1
    assert all(r["false_alarms"] is None for r in strata.values())


@pytest.mark.parametrize("configured_cache", ["reference/custom", "absolute"])
def test_evaluation_uses_inference_shoreline_cache(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, configured_cache: str
) -> None:
    import geopandas as gpd

    from agents.inference.inference_agent import classify_surfaces
    from agents.landmask import LandMask, local_aeqd_crs

    payload = build_payload(tmp_path, [(-52.5, 47.5)], [(316000001, -52.5, 47.5)])
    configured = (
        str(tmp_path / "absolute")
        if configured_cache == "absolute"
        else configured_cache
    )
    expected_cache = str(tmp_path / configured)
    bounds = (-53, 47, -52, 48)
    crs = local_aeqd_crs(bounds)
    land = gpd.GeoSeries([box(-52.498, 47.49, -52.48, 47.51)], crs=4326).to_crs(crs)
    coastal = LandMask(land, crs, "synthetic", "test fixture")
    offshore = LandMask([], crs, "synthetic", "different reference")
    loaded: list[str] = []

    def load(*args: Any, **kwargs: Any) -> LandMask:
        loaded.append(kwargs["cache_dir"])
        return coastal if kwargs["cache_dir"] == expected_cache else offshore

    monkeypatch.setattr(LandMask, "for_footprint", load)
    surfaces, _, metadata = classify_surfaces(
        [-52.5],
        [47.5],
        bounds,
        str(tmp_path),
        {
            "landmask": {
                "enabled": True,
                "cache_dir": configured,
                "coastal_buffer_m": 300,
            }
        },
    )
    assert surfaces == ["coastal"]
    payload["landmask"] = metadata
    evaluation = evaluate(payload)
    strata = evaluation["by_coastal_regime"]["strata"]
    assert strata["harbour_coastal"]["observed_ais_vessels"] == 1
    assert strata["open_water"]["observed_ais_vessels"] == 0
    assert loaded == [expected_cache, expected_cache]
