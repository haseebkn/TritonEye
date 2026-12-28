"""An overlay may only describe the exact detections it was computed from."""

import copy
import csv
import itertools
import json
import math
from collections.abc import Callable
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import pipeline
from agents.artifacts import digest, sha256_file
from agents.association_overlay import (
    ASSOCIATION_FIELDS,
    OverlayRefusedError,
    associations,
    provenance,
)
from agents.association_recheck import confirm
from agents.coastal_policy import annotations
from agents.correlation import correlation_agent
from agents.report import report_agent
from agents.report.report_agent import (
    build_html_report,
    prepare_report_data,
    public_summary,
)
from agents.sar_support import scene_support

Row = dict[str, Any]
SHIP = "316000001"
PARTIAL: Row = {"spatial_bounds": {"ais_coverage": "partial"}}
PRODUCT: Row = {
    "sar_product_id": "42286d3d-cd80-4dc7-9aec-1613992b8256",
    "sar_product": "scene.SAFE",
    "acquisition_group": "S1D_005090_009A27",
    "acquisition_time": "2026-10-19T21:47:04.250000Z",
}
# None of these may survive from a record that belongs to another detection.
ASSOCIATION = (
    "association_mmsi",
    "association_distance_m",
    "association_uncertainty_m",
    "association_method",
    "candidate_mmsis",
    "edge_competitor_count",
)


def target(name: Any = "TRITON-000", lon: Any = -52.2, lat: Any = 48.0) -> Row:
    side = 0.001
    ring = [
        [lon - side, lat - side],
        [lon + side, lat - side],
        [lon + side, lat + side],
        [lon - side, lat + side],
        [lon - side, lat - side],
    ]
    return {
        "type": "Feature",
        "geometry": {"type": "Polygon", "coordinates": [ring]},
        "properties": {
            "target_id": name,
            "target_lon": lon,
            "target_lat": lat,
            "in_study_area": True,
            "confidence": 0.9,
            **annotations("water", 9000.0),
        },
    }


def collection(*features: Row, **members: Any) -> Row:
    return {"type": "FeatureCollection", **members, "features": list(features)}


def associated(feature: Row, **changes: Any) -> Row:
    """The same detection after correlation, with optional contradictions."""
    result = copy.deepcopy(feature)
    result["properties"].update(
        correlation_status="ais_associated",
        correlation_reason="One in-support proximity association",
        association_mmsi=SHIP,
        association_distance_m=120.0,
        association_uncertainty_m=100.0,
        association_method="interpolated",
        candidate_mmsis=[SHIP],
        ais_coverage="partial",
        edge_competitor_count=2,
    )
    result["properties"].update(changes)
    return result


def refused(payload: Row, detections: Row, overlay: Row) -> Row:
    """Check every output for a leaked identity, then return the report data."""
    data = prepare_report_data(payload, detections, overlay)
    assert "ais_associated" not in data["states"]
    assert data["review_count"] == 0
    for feature in data["targets"]["features"]:
        assert not set(ASSOCIATION) & feature["properties"].keys()
    assert SHIP not in json.dumps(data)
    assert SHIP not in build_html_report(payload, detections, overlay)
    summary = public_summary(payload, detections, overlay)
    assert "ais_associated" not in summary["states"]
    assert SHIP not in json.dumps(summary)
    return data


def test_codex_counterexample_cannot_attach_an_unrelated_ship() -> None:
    detections = collection(target(lon=-52.2, lat=48.0))
    overlay = collection(associated(target(lon=0, lat=0), surface="land"))
    payload = {**PARTIAL, "correlation_summary": {"states": {"ais_associated": 1}}}
    data = refused(payload, detections, overlay)
    assert data["states"] == {"unassessable": 1}
    page = build_html_report(payload, detections, overlay)
    assert "AIS associations withheld" in page and "ais_associated&quot;" not in page
    (shown,) = data["targets"]["features"]
    assert shown["properties"]["surface"] == "water"
    assert (shown["properties"]["target_lon"], shown["properties"]["target_lat"]) == (
        -52.2,
        48.0,
    )
    assert "refused" in shown["properties"]["correlation_reason"]


def test_matching_overlay_still_supplies_its_association() -> None:
    first, second = target("a"), target("b", lon=-52.4)
    overlay = collection(
        associated(first),
        associated(
            second,
            correlation_status="ambiguous_association",
            association_mmsi="316000002",
        ),
    )
    data = prepare_report_data(PARTIAL, collection(first, second), overlay)
    assert data["states"] == {"ais_associated": 1, "ambiguous_association": 1}
    assert data["association_overlay"] == "accepted"
    shown = [f["properties"] for f in data["targets"]["features"]]
    assert [p["association_mmsi"] for p in shown] == [SHIP, "316000002"]
    assert shown[0]["association_distance_m"] == 120.0


def test_same_id_with_different_geometry() -> None:
    detection = target()
    moved = associated(detection)
    moved["geometry"] = target(lon=-52.2005)["geometry"]
    refused(PARTIAL, collection(detection), collection(moved))
    moved["geometry"] = {"type": "Point", "coordinates": [-52.2, 48.0]}
    refused(PARTIAL, collection(detection), collection(moved))


@pytest.mark.parametrize("key", ["target_lon", "target_lat"])
def test_same_id_and_marker_with_different_native_coordinates(key: str) -> None:
    detection = target()
    shifted = detection["properties"][key] + 1e-6
    refused(
        PARTIAL,
        collection(detection),
        collection(associated(detection, **{key: shifted})),
    )
    dropped = associated(detection)
    del dropped["properties"][key]
    refused(PARTIAL, collection(detection), collection(dropped))


@pytest.mark.parametrize("step", [math.inf, -math.inf])
def test_only_floating_point_rounding_is_tolerated(step: float) -> None:
    detection = target()
    rounded = associated(detection)
    ring = rounded["geometry"]["coordinates"][0]
    # The archive's GDAL writer changed one coordinate in 15,831 by one step.
    ring[0][0] = math.nextafter(ring[0][0], step)
    data = prepare_report_data(PARTIAL, collection(detection), collection(rounded))
    assert data["states"] == {"ais_associated": 1}
    ring[0][0] += 1e-9  # Under a tenth of a millimetre, but not rounding.
    refused(PARTIAL, collection(detection), collection(rounded))


@pytest.mark.parametrize(
    "key,other",
    [
        ("mission_id", "execution_other"),
        ("sar_product_id", "66d3167d-240a-459a-8066-75b9d2a458f2"),
        ("sar_product", "other.SAFE"),
        ("acquisition_group", "S1D_005097_009A65"),
        ("acquisition_time", "2026-10-19T21:51:04.250000Z"),
        ("acquisition_time", "not a time"),
    ],
)
@pytest.mark.parametrize("place", ["overlay", "record", "detections"])
def test_contradictory_provenance(key: str, other: str, place: str) -> None:
    payload = {**PARTIAL, **PRODUCT, "mission_id": "execution_this"}
    detection = target()
    detections = collection(detection, **PRODUCT)
    overlay = collection(associated(detection), **PRODUCT)
    data = prepare_report_data(payload, detections, overlay)
    assert data["states"] == {"ais_associated": 1}
    if place == "record":
        overlay["features"][0]["properties"][key] = other
    else:
        (overlay if place == "overlay" else detections)[key] = other
    refused(payload, detections, overlay)


def test_malformed_time_is_refused_without_other_evidence() -> None:
    detection = target()
    overlay = collection(associated(detection), acquisition_time="2026-10-19T21:47")
    refused(PARTIAL, collection(detection), overlay)


def test_equivalent_time_formats_are_not_a_contradiction() -> None:
    payload = {**PARTIAL, **PRODUCT}
    detection = target()
    overlay = collection(
        associated(detection), acquisition_time="2026-10-19T19:17:04.25-02:30"
    )
    data = prepare_report_data(payload, collection(detection, **PRODUCT), overlay)
    assert data["states"] == {"ais_associated": 1}


def test_overlay_is_bound_to_the_exact_detection_file() -> None:
    detection = target()
    detections = collection(detection)
    overlay = collection(associated(detection), detections_digest=digest(detections))
    data = prepare_report_data(PARTIAL, detections, overlay)
    assert data["states"] == {"ais_associated": 1}
    # A rerun that added a target changes the one-to-one assignment for all.
    refused(PARTIAL, collection(detection, target("b", lon=-52.4)), overlay)


def test_duplicate_and_unknown_overlay_ids() -> None:
    a, b = target("a"), target("b", lon=-52.4)
    detections = collection(a, b)
    refused(PARTIAL, detections, collection(associated(a), associated(a)))
    refused(PARTIAL, detections, collection(associated(a), associated(target("c"))))


def test_duplicate_detection_ids() -> None:
    a, twin = target("a"), target("a", lon=-52.4)
    data = refused(PARTIAL, collection(a, twin), collection(associated(a)))
    assert data["raw_detections"] == 2
    assert data["states"] == {"unassessable": 2}


@pytest.mark.parametrize("name", [None, "", " ", 0, 7, True, ["a"], {"id": "a"}])
def test_missing_or_untyped_ids_never_join(name: Any) -> None:
    detection = target(name)
    refused(PARTIAL, collection(detection), collection(associated(detection)))
    absent = target()
    del absent["properties"]["target_id"]
    refused(PARTIAL, collection(absent), collection(associated(absent)))
    refused(PARTIAL, collection(target("a")), collection(associated(absent)))


@pytest.mark.parametrize("value", [None, "-52.2", True, math.nan, math.inf, 1e400, []])
def test_malformed_and_nonfinite_overlay_coordinates(value: Any) -> None:
    detection = target()
    native = associated(detection, target_lon=value)
    refused(PARTIAL, collection(detection), collection(native))
    marker = associated(detection)
    marker["geometry"]["coordinates"][0][1][0] = value
    refused(PARTIAL, collection(detection), collection(marker))


@pytest.mark.parametrize(
    "overlay",
    [
        {"type": "FeatureCollection", "features": [None]},
        {"type": "FeatureCollection", "features": [{"type": "Feature"}]},
        {"type": "FeatureCollection", "features": None},
        {"type": "FeatureCollection"},
        collection({**associated(target()), "properties": [SHIP]}),
        collection({**associated(target()), "geometry": None}),
        collection({**associated(target()), "geometry": "POINT (0 0)"}),
        collection({**associated(target()), "geometry": {"type": "Polygon"}}),
    ],
)
def test_malformed_overlay_is_refused_without_crashing(overlay: Row) -> None:
    refused(PARTIAL, collection(target()), overlay)


def test_nonfinite_detection_is_excluded_and_never_associated() -> None:
    broken = target(lon=math.nan)
    data = prepare_report_data(
        PARTIAL, collection(broken), collection(associated(broken))
    )
    assert data["states"] == {"excluded_invalid_geometry": 1}


@pytest.mark.parametrize(
    "key,value",
    [
        ("surface", "land"),
        ("surface", None),
        ("physical_surface", "land"),
        ("in_study_area", False),
        ("coastal_zone", True),
        ("infrastructure_proximity", True),
        ("alert_eligible", False),
        ("confidence", 0.4),
    ],
)
def test_conflicting_mask_or_score(key: str, value: Any) -> None:
    detection = target()
    before = copy.deepcopy(detection)
    overlay = collection(associated(detection, **{key: value}))
    data = refused(PARTIAL, collection(detection), overlay)
    (shown,) = data["targets"]["features"]
    assert shown["properties"][key] == before["properties"][key]
    assert detection == before


def test_overlay_cannot_promote_an_excluded_detection() -> None:
    shore = target()
    shore["properties"].update(annotations("water", 20.0))
    data = prepare_report_data(
        PARTIAL, collection(shore), collection(associated(shore))
    )
    assert data["states"] == {"excluded_coastal": 1}
    assert SHIP not in json.dumps(data)


@pytest.mark.parametrize(
    "coverage", ["unknown", "unavailable", "none", "unreadable", "mock", "synthetic"]
)
def test_unusable_ais_coverage(coverage: str) -> None:
    detection = target()
    payload: Row = {"spatial_bounds": {"ais_coverage": coverage}}
    overlay = collection(associated(detection, ais_coverage=coverage))
    data = refused(payload, collection(detection), overlay)
    assert data["states"] == {"unassessable": 1}


def test_association_from_other_ais_coverage_is_refused() -> None:
    detection = target()
    overlay = collection(associated(detection, ais_coverage="mock"))
    refused(PARTIAL, collection(detection), overlay)


def test_detections_own_claims_do_not_replace_a_refused_overlay() -> None:
    annotated = associated(target(), association_mmsi="316000009")
    stray = collection(associated(target(lon=0, lat=0)))
    data = refused(PARTIAL, collection(annotated), stray)
    assert "316000009" not in json.dumps(data)
    # Records written before overlays existed keep their documented behaviour.
    alone = prepare_report_data(PARTIAL, collection(annotated))
    assert alone["states"] == {"ais_associated": 1}
    assert alone["association_overlay"] == "not supplied"


def test_legacy_records_need_equal_markers_and_masks() -> None:
    """The 38 archived missions predate native points and file binding."""
    old = target()
    for key in ("target_lon", "target_lat"):
        del old["properties"][key]
    overlay = collection(
        associated(old, operational_alert="False"),
        name="correlation",
        crs={"type": "name", "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"}},
    )
    data = prepare_report_data(PARTIAL, collection(old, **PRODUCT), overlay)
    assert data["states"] == {"ais_associated": 1}
    # It says nothing about a target that it does not list.
    refused(PARTIAL, collection(old, target("b", lon=-52.4)), overlay)


def test_correlation_binds_its_outputs_to_the_detections(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    detections = collection(
        target("a"), target("b", lon=-52.4), **PRODUCT, mission_id="run"
    )
    path = tmp_path / "detections.geojson"
    path.write_text(json.dumps(detections), encoding="utf-8")
    ais = tmp_path / "ais.csv"
    ais.write_text(
        "mmsi,lon,lat,timestamp,speed_knots,course_deg\n"
        f"{SHIP},-52.2,48.0,{PRODUCT['acquisition_time']},0,0\n"
    )
    payload: Row = {
        **PRODUCT,
        **PARTIAL,
        "mission_id": "run",
        "detections_geojson": str(path),
        "ais_telemetry": str(ais),
    }
    monkeypatch.setenv("TRITONEYE_TRACKING", "off")
    real = correlation_agent.correlate_targets

    def without_rasters(*args: Any, **kwargs: Any) -> Any:
        return real(*args, **{**kwargs, "sar_bands": None})

    monkeypatch.setattr(correlation_agent, "correlate_targets", without_rasters)

    def correlate(value: Row) -> Row:
        monkeypatch.setattr("sys.argv", ["correlation", "--payload", json.dumps(value)])
        correlation_agent.main()
        return dict(json.loads(capsys.readouterr().out))

    result = correlate(payload)
    for name in ("correlation", "candidates", "coastal_research"):
        written = report_agent.read_geojson_file(result[f"{name}_geojson"])
        assert written["detections_digest"] == digest(detections)
        assert written["mission_id"] == "run"
        assert written["sar_product_id"] == PRODUCT["sar_product_id"]
    overlay = report_agent.read_geojson_file(result["correlation_geojson"])
    data = prepare_report_data(result, detections, overlay)
    assert data["states"] == {"ais_associated": 1, "uncorrelated_candidate": 1}
    refused({**result, "mission_id": "another"}, detections, overlay)
    # Association must not start against another acquisition's detections.
    for key, other in (
        ("acquisition_time", "2026-10-19T21:51:04.250000Z"),
        ("mission_id", "another"),
    ):
        with pytest.raises(ValueError, match="do not belong"):
            correlate({**payload, key: other})


def test_replay_drops_every_stale_stage_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stale = {
        key: "E:/old/" + key
        for key in (
            "detections_geojson",
            "outside_study_area_geojson",
            "correlation_geojson",
            "candidates_geojson",
            "coastal_research_geojson",
            "dark_vessels_geojson",
            "report_html",
            "public_summary_json",
        )
    }
    completed: Row = {
        "mission_id": "old",
        **stale,
        "outside_study_area_count": 4,
        "correlation_summary": {"states": {"ais_associated": 9}},
        "processing": {"complete": True},
        "evaluation": {"scored": True},
        "landmask": {"status": "ok"},
        "detector": "xview3",
        "report_visibility": "private",
        "pipeline_status": "completed",
        "execution_dir": "E:/old",
        "spatial_bounds": {"ais_coverage": "partial"},
    }
    before = copy.deepcopy(completed)
    seen: list[Row] = []

    def execute(args: list[str], **kwargs: Any) -> CompletedProcess[str]:
        seen.append(json.loads(kwargs["input"]))
        return CompletedProcess(args, 0, kwargs["input"])

    monkeypatch.setattr(pipeline, "mission_directory", lambda _: tmp_path)
    monkeypatch.setattr(pipeline.subprocess, "run", execute)
    pipeline.run_pipeline(completed, env={"TRITONEYE_TRACKING": "off"})
    assert completed == before
    kept = {"mission_id", "spatial_bounds"}
    assert not (completed.keys() - kept) & seen[0].keys()
    assert "E:/old" not in json.dumps(seen[0])
    assert seen[0]["source_mission_id"] == "old"


# Completeness: matching is one-to-one, so every rival must have been considered

RIVAL = "316000002"
TIME = PRODUCT["acquisition_time"]


def fix(ship: str, lon: float, lat: float = 48.0, time: str = TIME) -> Row:
    return dict(mmsi=ship, lon=lon, lat=lat, timestamp=time, speed_knots=0)


class Scene:
    """Detections, an AIS file and the record that correlation makes of them."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder
        self.ais = folder / "ais.csv"
        self.payload: Row = {
            **PARTIAL,
            **PRODUCT,
            "mission_id": "run",
            "ais_telemetry": str(self.ais),
        }

    def observe(self, *fixes: Row) -> None:
        with self.ais.open("w", encoding="utf-8", newline="") as stream:
            writer = csv.DictWriter(stream, list(fix(SHIP, 0)) + ["course_deg"])
            writer.writeheader()
            writer.writerows({**row, "course_deg": 0} for row in fixes)

    def limit(self, west: float = -59.0, east: float = -45.0) -> None:
        """Narrow the study area to these longitudes."""
        area = mapping(box(west, 47.0, east, 49.0))
        self.payload["spatial_bounds"] = {
            "ais_coverage": "partial",
            "analysis_region": json.loads(json.dumps(area)),
        }

    def correlate(self, detections: Row, bound: bool = False) -> Row:
        """Run the real matching. Archived records carry no provenance."""
        source, written = self.folder / "in.geojson", self.folder / "out.geojson"
        source.write_text(json.dumps(detections), encoding="utf-8")
        targets = correlation_agent.correlate_targets(
            str(source),
            str(self.ais),
            TIME,
            ais_coverage="partial",
            analysis_region=self.payload["spatial_bounds"].get("analysis_region"),
        )
        members = provenance(self.payload, detections) if bound else None
        correlation_agent.write_targets(written, targets, members)
        return dict(json.loads(written.read_text(encoding="utf-8")))


@pytest.fixture
def scene(tmp_path: Path) -> Scene:
    result = Scene(tmp_path)
    result.observe(fix(SHIP, -52.1994))
    return result


def test_added_detection_invalidates_a_historical_association(scene: Scene) -> None:
    """The reviewer's counterexample: B lies closer to the ship than A does."""
    a, b = target("A", lon=-52.2), target("B", lon=-52.1995)
    historical = scene.correlate(collection(a))
    alone = prepare_report_data(scene.payload, collection(a), historical)
    assert alone["states"] == {"ais_associated": 1}
    both = collection(a, b)
    refused(scene.payload, both, historical)
    refused(PARTIAL, both, historical)  # Also without any AIS file to compare.

    data = prepare_report_data(scene.payload, both, scene.correlate(both))
    assert data["states"] == {"ambiguous_association": 2}
    first, second = (f["properties"] for f in data["targets"]["features"])
    assert (first["association_mmsi"], second["association_mmsi"]) == (None, SHIP)


@pytest.mark.parametrize("state", [None, "", "unassessable", "unknown", 7, ["a"]])
def test_listed_but_unassessed_rival_is_not_coverage(state: Any) -> None:
    a, b = target("A"), target("B", lon=-52.1995)
    rival = copy.deepcopy(b)
    rival["properties"]["correlation_status"] = state
    refused(PARTIAL, collection(a, b), collection(associated(a), rival))


@pytest.mark.parametrize("value", [["a"], {"a": 1}, 7, True])
def test_malformed_state_or_digest_never_crashes_the_report(
    scene: Scene, value: Any
) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    refused(scene.payload, detections, {**record, "ais_sha256": value})
    refused(scene.payload, detections, {**record, "detections_digest": value})
    record["features"][0]["properties"]["correlation_status"] = value
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"unassessable": 1}
    assert SHIP not in json.dumps(data)


def test_matching_digest_does_not_excuse_a_missing_target(scene: Scene) -> None:
    detections = collection(target("A"), target("B", lon=-52.6))
    record = scene.correlate(detections, bound=True)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1, "uncorrelated_candidate": 1}
    record["features"].pop()
    refused(scene.payload, detections, record)


def test_candidate_only_record_supplies_no_selected_ship(scene: Scene) -> None:
    """Genuine candidate files hold only review states and omit other targets."""
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -52.2004))
    detections = collection(target("A"), target("B", lon=-52.6), target("C", lon=-53.0))
    record = scene.correlate(detections)
    complete = prepare_report_data(scene.payload, detections, record)
    assert complete["states"] == {
        "ambiguous_association": 1,
        "uncorrelated_candidate": 2,
    }
    record["features"].pop()
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_overlay"] == "accepted"
    assert data["states"] == {
        "ambiguous_association": 1,
        "uncorrelated_candidate": 1,
        "unassessable": 1,
    }
    shown = data["targets"]["features"][0]["properties"]
    assert not set(ASSOCIATION[:4]) & shown.keys()
    assert shown["candidate_mmsis"] == [SHIP, RIVAL]


def test_one_ship_cannot_belong_to_two_targets() -> None:
    a, b = target("A"), target("B", lon=-52.6)
    refused(PARTIAL, collection(a, b), collection(associated(a), associated(b)))


# AIS observations: an association is only as good as the file it came from


@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize(
    "fixes",
    [
        [fix(RIVAL, -52.1994)],  # Another ship at the same place.
        [fix(SHIP, -52.1995)],  # The same ship about seven metres away.
        [fix(SHIP, -52.1994, time="2026-10-19T21:46:30Z")],
        [fix(SHIP, -52.1994), fix(RIVAL, -52.2004)],  # A competing ship.
        [fix(SHIP, -51.0)],
        [],
    ],
)
def test_changed_ais_removes_the_association(
    scene: Scene, fixes: list[Row], bound: bool
) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1}
    scene.observe(*fixes)
    refused(scene.payload, detections, record)
    # Observations handed over directly are held to the same rule.
    direct = {k: v for k, v in scene.payload.items() if k != "ais_telemetry"}
    data = prepare_report_data(direct, detections, record, fixes)
    assert data["states"] == {"unassessable": 1}


@pytest.mark.parametrize("bound", [True, False])
def test_missing_ais_file_removes_the_association(scene: Scene, bound: bool) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections, bound)
    scene.ais.unlink()
    refused(scene.payload, detections, record)


@pytest.mark.parametrize("bound", [True, False])
def test_added_ship_makes_an_old_candidate_obsolete(scene: Scene, bound: bool) -> None:
    detections = collection(target("A", lon=-52.6))
    record = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"uncorrelated_candidate": 1}
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -52.6))
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"unassessable": 1}


def test_report_states_whether_ais_confirmed_the_record(scene: Scene) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_ais"] == "confirmed"
    assert prepare_report_data(PARTIAL, detections, record)["association_ais"] == (
        "not supplied"
    )
    page = build_html_report(PARTIAL, detections, record)
    assert "association_ais" in page and "not supplied" in page


def test_unrelated_ais_change(scene: Scene) -> None:
    detections = collection(target("A"))
    old, new = scene.correlate(detections), scene.correlate(detections, bound=True)
    assert new["ais_sha256"] == sha256_file(scene.ais)
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -50.0))
    # An archived record is recomputed, and this file still gives its result.
    data = prepare_report_data(scene.payload, detections, old)
    assert data["states"] == {"ais_associated": 1}
    refused(scene.payload, detections, new)  # A bound record names another file.


@pytest.mark.parametrize(
    "path",
    [("replay_verified_inputs",), ("run_provenance", "dataset")],
)
def test_ais_digest_of_the_mission_is_checked(
    scene: Scene, path: tuple[str, ...]
) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    for value, expected in (
        (sha256_file(scene.ais), "ais_associated"),
        ("a" * 64, "unassessable"),
    ):
        evidence: Row = {"ais_sha256": value}
        for key in reversed(path):
            evidence = {key: evidence}
        data = prepare_report_data({**scene.payload, **evidence}, detections, record)
        assert data["states"] == {expected: 1}


@pytest.mark.parametrize(
    "key,value",
    [
        ("association_mmsi", RIVAL),
        ("association_mmsi", None),
        ("association_distance_m", 1.0),
        ("association_distance_m", None),
        ("association_uncertainty_m", 900.0),
        ("association_method", "interpolated"),
        ("candidate_mmsis", []),
        ("candidate_mmsis", None),
        ("candidate_mmsis", [SHIP, SHIP]),
        ("candidate_mmsis", [RIVAL]),
        ("edge_competitor_count", 1),
        ("edge_competitor_count", "many"),
        ("correlation_status", "uncorrelated_candidate"),
        ("correlation_status", "ambiguous_association"),
    ],
)
def test_edited_association_is_not_what_the_ais_file_gives(
    scene: Scene, key: str, value: Any
) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    record["features"][0]["properties"][key] = value
    record["features"][0]["properties"]["review_required"] = None
    refused(scene.payload, detections, record)


def test_repeated_row_cannot_replace_the_first() -> None:
    a = target("A")
    second = associated(a, association_mmsi=RIVAL, candidate_mmsis=[RIVAL])
    data = refused(PARTIAL, collection(a), collection(associated(a), second))
    assert RIVAL not in json.dumps(data)


def test_one_contradictory_row_refuses_the_other_targets() -> None:
    """A coastal target that was wrongly assessed may have taken a ship."""
    a, shore = target("A"), target("B", lon=-52.6)
    shore["properties"].update(annotations("water", 20.0))
    assessed = associated(
        shore, correlation_status="uncorrelated_candidate", association_mmsi=None
    )
    data = refused(PARTIAL, collection(a, shore), collection(associated(a), assessed))
    assert data["states"] == {"unassessable": 1, "excluded_coastal": 1}


def test_candidate_only_record_with_a_distant_ship(scene: Scene) -> None:
    detections = collection(target("A"), target("B", lon=-52.6))
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -52.2004))
    record = scene.correlate(detections)
    record["features"].pop()
    row = record["features"][0]["properties"]
    assert row["correlation_status"] == "ambiguous_association"
    row["candidate_mmsis"] = [SHIP, "316000009"]
    refused(scene.payload, detections, record)


def test_target_that_lost_the_ship_cannot_name_another(scene: Scene) -> None:
    detections = collection(target("A"), target("B", lon=-52.1995))
    record = scene.correlate(detections)
    loser = record["features"][0]["properties"]
    assert loser["association_mmsi"] is None
    loser.update(
        association_mmsi="316000009",
        association_distance_m=1.0,
        association_uncertainty_m=100.0,
        association_method="observed",
    )
    data = refused(scene.payload, detections, record)
    assert "316000009" not in json.dumps(data)


def test_repeating_a_candidate_cannot_hide_its_competitor(scene: Scene) -> None:
    detections = collection(target("A"))
    scene.observe(fix(SHIP, -52.2004), fix(RIVAL, -52.1994))
    record = scene.correlate(detections)
    row = record["features"][0]["properties"]
    assert row["correlation_status"] == "ambiguous_association"
    assert row["association_mmsi"] == SHIP
    row.update(
        correlation_status="ais_associated",
        candidate_mmsis=[SHIP, SHIP],
        review_required=False,
    )
    refused(scene.payload, detections, record)


def test_time_is_needed_to_confirm_an_association(scene: Scene) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    payload = {**PARTIAL, "ais_telemetry": str(scene.ais)}
    refused(payload, detections, record)
    data = prepare_report_data(
        {**payload, "acquisition_time": TIME}, detections, record
    )
    assert data["states"] == {"ais_associated": 1}


def test_fix_outside_the_image_is_counted_not_hidden(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Correlation counts nearby fixes that lack pixel support on both bands."""

    def masked(targets: Any, positions: Any, region: Any, bands: Any) -> Any:
        result = scene_support(targets, positions, region, bands)
        hidden = result.positions.mmsi == RIVAL
        result.excluded_positions = result.positions.loc[hidden]
        result.positions = result.positions.loc[~hidden].reset_index(drop=True)
        return result

    monkeypatch.setattr(correlation_agent, "scene_support", masked)
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -52.2004))
    detections = collection(target("A"))
    record = scene.correlate(detections, bound=True)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1}
    shown = data["targets"]["features"][0]["properties"]
    assert shown["edge_competitor_count"] == 1
    # Without its study area, an older boundary may have excluded this ship.
    refused(scene.payload, detections, scene.correlate(detections))
    # Older records have no count, so the second ship is unexplained.
    record["features"][0]["properties"]["edge_competitor_count"] = None
    refused(scene.payload, detections, record)


Command = Callable[..., tuple[str, Row, Row]]


@pytest.fixture
def command(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> Command:
    """Run the report command. Return its page, embedded data and public summary."""
    monkeypatch.setenv("TRITONEYE_TRACKING", "off")

    def execute(after_page: Callable[[], None] = lambda: None, **changes: Any) -> Any:
        payload = {
            **scene.payload,
            "detections_geojson": str(scene.folder / "in.geojson"),
            "correlation_geojson": str(scene.folder / "out.geojson"),
            **changes,
        }

        def directory(*_: Any) -> Path:
            after_page()  # The command asks for its folder once the page is ready.
            return scene.folder

        monkeypatch.setattr(report_agent, "mission_directory", directory)
        monkeypatch.setattr("sys.argv", ["report", "--payload", json.dumps(payload)])
        report_agent.main()
        result = json.loads(capsys.readouterr().out)
        page = Path(result["report_html"]).read_text(encoding="utf-8")
        embedded = page.split('id="report-data">')[1].split("</script>")[0]
        public = json.loads(Path(result["public_summary_json"]).read_bytes())
        return page, json.loads(embedded), public

    return execute


def test_report_command_withholds_an_obsolete_association(
    scene: Scene, command: Command
) -> None:
    assert scene.correlate(collection(target("A")), bound=True)["ais_sha256"]
    page, _, public = command()
    assert public["states"] == {"ais_associated": 1} and SHIP in page
    scene.observe(fix(RIVAL, -52.1994))
    page, _, public = command()
    assert public["states"] == {"unassessable": 1}
    assert SHIP not in page and "AIS associations withheld" in page


# Coastal policy: a record may not disagree with the flags it was derived from


@pytest.mark.parametrize(
    "key,value",
    [
        ("shore_distance_unbounded", True),
        ("alert_eligibility_reason", "coastal_buffer"),
        ("coastal_policy_version", "open_water_v1"),
        ("research_retained", False),
        ("distance_to_shore_m", 20.0),
        ("association_eligible", False),
        ("association_eligible", "False"),
        ("association_eligible", 1),
        ("coastal_review_required", True),
        ("coastal_review_required", "True"),
        ("review_required", True),
        ("operational_alert", True),
        ("unexpected_field", "coastal"),
    ],
)
def test_contradictory_coastal_flag(key: str, value: Any) -> None:
    detection = target()
    refused(
        PARTIAL,
        collection(detection),
        collection(associated(detection, **{key: value})),
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"coastal_zone": True},
        {"alert_eligibility_reason": "coastal_buffer"},
        {
            "distance_to_shore_m": None,
            "shore_distance_unbounded": True,
            "coastal_zone": 1,
        },
        {"coastal_buffer_m": "300"},
        {"coastal_policy_version": "open_water_v1"},
        annotations("water", 9000.0, True),  # A flag is not a distance.
        annotations("water", True, 0.5),
        {"in_study_area": 0},
        {"in_study_area": 1},
        {"in_study_area": "False"},
    ],
)
def test_detection_that_contradicts_its_own_coastal_flags(changes: Row) -> None:
    """Agreement between both files does not make an impossible flag true."""
    detection = target()
    detection["properties"].update(changes)
    data = refused(PARTIAL, collection(detection), collection(associated(detection)))
    assert data["states"] == {"excluded_unknown_surface": 1}
    data = prepare_report_data(PARTIAL, collection(associated(detection)))
    assert data["states"] == {"excluded_unknown_surface": 1}


@pytest.mark.parametrize("value", [["water"], {"a": 1}, 7])
def test_malformed_surface_never_crashes_the_report(value: Any) -> None:
    detection = target()
    detection["properties"]["surface"] = value
    row = associated(detection, correlation_status="excluded_unknown_surface")
    data = prepare_report_data(PARTIAL, collection(detection), collection(row))
    assert data["states"] == {"excluded_unknown_surface": 1}
    refused(PARTIAL, collection(detection), collection(associated(detection)))


@pytest.mark.parametrize("flag", ["coastal_zone", "infrastructure_proximity"])
def test_older_detection_with_a_contradictory_flag(flag: str) -> None:
    detection = target()
    detection["properties"] = {"target_id": "a", "surface": "water", flag: True}
    data = refused(PARTIAL, collection(detection), collection(associated(detection)))
    assert data["states"] == {"excluded_unknown_surface": 1}


@pytest.mark.parametrize(
    "state", ["excluded_land", "excluded_coastal", "excluded_unknown_surface"]
)
def test_open_water_target_with_a_policy_exclusion(state: str) -> None:
    """Hiding a rival behind a false exclusion would also hide the contest."""
    a, b = target("A"), target("B", lon=-52.1995)
    rival = associated(b, correlation_status=state, association_mmsi=None)
    refused(PARTIAL, collection(a, b), collection(associated(a), rival))


@pytest.mark.parametrize(
    "state", ["excluded_outside_region", "excluded_invalid_geometry"]
)
def test_rival_with_a_false_position_exclusion(state: str) -> None:
    a, b = target("A"), target("B", lon=-52.1995)
    rival = associated(b, correlation_status=state, association_mmsi=None)
    refused(PARTIAL, collection(a, b), collection(associated(a), rival))


def test_true_position_exclusion_is_accepted(scene: Scene) -> None:
    detections = collection(target("A"), target("B", lon=-71.06, lat=42.36))
    outside = target("C", lon=-52.6)
    outside["properties"]["in_study_area"] = False
    detections["features"].append(outside)
    record = scene.correlate(detections)
    states = [f["properties"]["correlation_status"] for f in record["features"]]
    assert states == ["ais_associated"] + ["excluded_outside_region"] * 2
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1, "excluded_outside_region": 2}


@pytest.mark.parametrize("bound", [True, False])
def test_every_genuine_surface_is_accepted(scene: Scene, bound: bool) -> None:
    """Real correlation output must pass, whatever its mixture of surfaces."""
    kinds = {
        "ais_associated": annotations("water", 9000.0),
        "uncorrelated_candidate": annotations("water", math.inf),
        "excluded_coastal": annotations("water", 20.0),
        "excluded_land": annotations("land", -500.0),
        "excluded_infrastructure": annotations("water", 9000.0, 300.0, True),
        "excluded_unknown_surface": annotations("unknown", None),
    }
    detections = collection(**PRODUCT, mission_id="run")
    for number, flags in enumerate(kinds.values()):
        feature = target(f"TRITON-{number:03d}", lon=-52.2 - number / 10)
        feature["id"] = number
        feature["properties"].update(
            class_id=-1,
            class_name="unknown",
            score_kind="uncalibrated_objectness",
            ice_discrimination="unvalidated",
            geometry_kind="nominal_display_marker",
            **flags,
        )
        detections["features"].append(feature)
    record = scene.correlate(detections, bound)
    assert [f["properties"]["correlation_status"] for f in record["features"]] == list(
        kinds
    )
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_overlay"] == "accepted"
    assert data["states"] == dict.fromkeys(kinds, 1)
    assert data["targets"]["features"][0]["properties"]["association_mmsi"] == SHIP
    # An older writer stored these flags as text.
    for row in record["features"]:
        for key in ("association_eligible", "review_required", "operational_alert"):
            row["properties"][key] = str(row["properties"][key])
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_overlay"] == "accepted"


def test_identity_inside_a_detection_file_has_no_record_behind_it() -> None:
    data = prepare_report_data(PARTIAL, collection(associated(target())))
    assert data["states"] == {"ais_associated": 1}
    assert SHIP not in json.dumps(data)


# Study area: correlation considers only the ships inside it


@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize("complete", [True, False])
def test_ship_outside_the_study_area_cannot_be_used(
    scene: Scene, monkeypatch: pytest.MonkeyPatch, complete: bool, bound: bool
) -> None:
    """The reviewer's counterexample: the nearer ship lies beyond the boundary."""
    scene.observe(fix(SHIP, -45.005), fix(RIVAL, -44.9995))
    detections = collection(target("A", lon=-45.002), target("B", lon=-45.5))
    with monkeypatch.context() as patch:
        # Repeat the real matching as if it had ignored the boundary.
        patch.setattr(correlation_agent, "load_region", lambda _: box(-60, 40, -40, 60))
        record = scene.correlate(detections, bound)
    row = record["features"][0]["properties"]
    assert row["correlation_status"] == "ambiguous_association"
    assert (row["association_mmsi"], row["edge_competitor_count"]) == (RIVAL, 0)
    if not complete:
        record["features"].pop()
    data = refused(scene.payload, detections, record)
    assert RIVAL not in json.dumps(data)

    record = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1, "uncorrelated_candidate": 1}
    shown = data["targets"]["features"][0]["properties"]
    assert (shown["association_mmsi"], shown["edge_competitor_count"]) == (SHIP, 1)


@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize("before,after", [(-45.0, -45.0035), (-45.0035, -45.0)])
def test_study_area_changed_after_correlation(
    scene: Scene, before: float, after: float, bound: bool
) -> None:
    """A narrower area loses the selected ship. A wider one gains a rival."""
    scene.observe(fix(SHIP, -45.0075), fix(RIVAL, -45.003))
    detections = collection(target("A", lon=-45.0045))
    scene.limit(east=before)
    old = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, old)
    assert data["association_overlay"] == "accepted"
    scene.limit(east=after)
    refused(scene.payload, detections, old)
    new = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, new)
    assert data["association_overlay"] == "accepted"


def test_record_names_the_study_area_it_used(scene: Scene) -> None:
    """A change far from every target is still another study area."""
    detections = collection(target("A"))
    scene.limit()
    record = scene.correlate(detections, bound=True)
    scene.limit(west=-58.0)
    refused(scene.payload, detections, record)
    # An equal area is recognized however its outline is written.
    ring = [[-45, 49], [-59, 49], [-59, 47], [-45, 47], [-45, 49]]
    scene.payload["spatial_bounds"]["analysis_region"] = {
        "type": "FeatureCollection",
        "features": [{"geometry": {"type": "Polygon", "coordinates": [ring]}}],
    }
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1}


@pytest.mark.parametrize("count", [1, None])
def test_ship_beyond_the_boundary_is_not_a_rival(scene: Scene, count: Any) -> None:
    """Older records have no count, but the current files explain this ship."""
    scene.observe(fix(SHIP, -45.005), fix(RIVAL, -44.9995))
    detections = collection(target("A", lon=-45.002))
    record = scene.correlate(detections)
    row = record["features"][0]["properties"]
    row["edge_competitor_count"] = count
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1}
    for wrong in (0, 2):
        row["edge_competitor_count"] = wrong
        refused(scene.payload, detections, record)


@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize("number,ship", [(0, RIVAL), (1, SHIP)])
def test_ship_cannot_be_hidden_from_one_target(
    scene: Scene, number: int, ship: str, bound: bool
) -> None:
    """A ship has radar pixels for every target or for none."""
    scene.observe(fix(SHIP, -52.1994), fix(RIVAL, -52.205))
    detections = collection(target("A", lon=-52.2), target("B", lon=-52.2045))
    record = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ambiguous_association": 2}
    row = record["features"][number]["properties"]
    row["candidate_mmsis"].remove(ship)
    row["edge_competitor_count"] = 1
    refused(scene.payload, detections, record)


def test_nothing_is_assessed_without_a_ship_inside_the_study_area(scene: Scene) -> None:
    scene.observe(fix(SHIP, -50.0))
    detections = collection(target("A", lon=-46.0))
    record = scene.correlate(detections)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"uncorrelated_candidate": 1}
    scene.limit(west=-47.0)
    refused(scene.payload, detections, record)
    row = scene.correlate(detections)["features"][0]["properties"]
    assert row["correlation_status"] == "unassessable"


# Private and public reports describe one validated result


@pytest.mark.parametrize("bound", [True, False])
@pytest.mark.parametrize(
    "evidence", ["same", "not named", "missing", "empty", "no rows", "another ship"]
)
def test_private_and_public_reports_agree(
    scene: Scene, command: Command, evidence: str, bound: bool
) -> None:
    scene.correlate(collection(target("A")), bound)
    changes: Row = {"ais_telemetry": None} if evidence == "not named" else {}
    if evidence == "missing":
        scene.ais.unlink()
    elif evidence == "empty":
        scene.ais.write_bytes(b"")
    elif evidence != "same":
        scene.observe(*[fix(RIVAL, -52.1994)] * (evidence == "another ship"))
    page, private, public = command(**changes)
    for key in ("states", "review_count", "raw_detections"):
        assert private[key] == public[key]
    kept = evidence == "same"
    assert public["states"] == {"ais_associated" if kept else "unassessable": 1}
    assert (SHIP in page) is kept


def test_file_changed_between_the_two_reports(scene: Scene, command: Command) -> None:
    scene.correlate(collection(target("A")))
    page, private, public = command(lambda: scene.observe(fix(RIVAL, -52.1994)))
    assert private["states"] == public["states"] == {"ais_associated": 1}
    assert SHIP in page and SHIP not in json.dumps(public)
    page, private, public = command(lambda: scene.observe(fix(SHIP, -52.1994)))
    assert private["states"] == public["states"] == {"unassessable": 1}


def test_equal_arguments_give_equal_reports(scene: Scene) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    for rows in (None, [], [fix(RIVAL, -52.1994)], [fix(SHIP, -52.1994)]):
        data = prepare_report_data(PARTIAL | PRODUCT, detections, record, rows)
        summary = public_summary(PARTIAL | PRODUCT, detections, record, rows)
        assert data["states"] == summary["states"]


def test_report_never_overstates_the_ais_evidence(scene: Scene) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    scene.observe(fix(RIVAL, -52.1994))
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_ais"] == "not confirmed"
    # An accepted record without any assessed target leaves nothing to confirm.
    detections["features"][0]["properties"].update(annotations("water", 20.0))
    record = scene.correlate(detections)
    scene.ais.unlink()
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_overlay"] == "accepted"
    assert data["states"] == {"excluded_coastal": 1}
    assert data["association_ais"] == "no target was assessed"


# Values: a number is not a flag, and a distance is a finite number


@pytest.mark.parametrize(
    "key", [k for k, v in target()["properties"].items() if isinstance(v, bool)]
)
@pytest.mark.parametrize("kind", [int, float])
def test_number_cannot_replace_a_flag(scene: Scene, key: str, kind: type) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    row = record["features"][0]["properties"]
    assert row[key] == kind(row[key])
    row[key] = kind(row[key])
    refused(scene.payload, detections, record)
    refused(PARTIAL, detections, record)


@pytest.mark.parametrize(
    "ours,theirs",
    [
        (True, 1),
        (0, False),
        (1.0, True),
        ([True, False], [1, 0]),
        ({"flag": True}, {"flag": 1}),
        ({"flags": [False]}, {"flags": [0.0]}),
        ({"a": 1}, {"a": 1, "b": None}),
        ("1", 1),
        (None, False),
    ],
)
def test_copied_value_keeps_its_type(ours: Any, theirs: Any) -> None:
    detection = target()
    detection["properties"]["note"] = ours
    data = prepare_report_data(
        PARTIAL, collection(detection), collection(associated(detection))
    )
    assert data["states"] == {"ais_associated": 1}
    changed = associated(detection, note=theirs)
    refused(PARTIAL, collection(detection), collection(changed))


def test_flag_on_some_detections_is_refused_after_correlation(scene: Scene) -> None:
    """The file reader then returns numbers, so correlation misses the flag."""
    a, b = target("A"), target("B", lon=-52.6)
    a["properties"]["in_study_area"] = False
    del b["properties"]["in_study_area"]
    detections = collection(a, b)
    record = scene.correlate(detections)
    row = record["features"][0]["properties"]
    assert (row["in_study_area"], row["correlation_status"]) == (0.0, "ais_associated")
    refused(scene.payload, detections, record)


@pytest.mark.parametrize(
    "value",
    [math.nan, math.inf, "nan", "inf", "-inf", -1.0, "-1", 10**400, True, [], "near"],
)
@pytest.mark.parametrize(
    "key",
    ["association_distance_m", "association_uncertainty_m", "edge_competitor_count"],
)
def test_unusable_measurement(scene: Scene, key: str, value: Any) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    record["features"][0]["properties"][key] = value
    refused(scene.payload, detections, record)
    refused(PARTIAL, detections, record)


@pytest.mark.parametrize("value", [math.nan, math.inf, [math.nan], {"note": -math.inf}])
@pytest.mark.parametrize("key", ASSOCIATION_FIELDS)
def test_nonfinite_value_in_any_association_field(
    scene: Scene, key: str, value: Any
) -> None:
    """The private page is strict JSON, so it could not hold such a value."""
    detections = collection(target("A"))
    record = scene.correlate(detections)
    record["features"][0]["properties"][key] = value
    refused(scene.payload, detections, record)
    refused(PARTIAL, detections, record)


def test_recheck_refuses_a_distance_that_is_not_a_number(scene: Scene) -> None:
    detections = collection(target("A"))
    record = scene.correlate(detections)
    accepted = associations(scene.payload, detections, record)
    assert confirm(scene.payload, detections, record, accepted) == "confirmed"
    accepted["A"]["association_distance_m"] = math.nan
    with pytest.raises(OverlayRefusedError, match="do not reproduce"):
        confirm(scene.payload, detections, record, accepted)


def test_measurements_that_an_older_writer_stored_as_text(scene: Scene) -> None:
    """All 32 archived associations have text distances and allowances."""
    detections = collection(target("A"))
    record = scene.correlate(detections)
    row = record["features"][0]["properties"]
    for key in ("association_distance_m", "association_uncertainty_m"):
        row[key] = str(row[key])
    del row["edge_competitor_count"]
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"ais_associated": 1}
    assert data["association_ais"] == "confirmed"


# Coastal review: the report repeats what correlation decided


def every_surface() -> Row:
    """One detection for each combination that the coastal policy distinguishes."""
    detections = collection()
    distances = (None, -50.0, 20.0, 300.0, 9000.0, math.inf)
    for physical, distance, platform in itertools.product(
        ("water", "land", "unknown"), distances, (False, True)
    ):
        number = len(detections["features"])
        feature = target(f"TRITON-{number:03d}", lon=-52.2 - number / 10)
        feature["properties"].update(annotations(physical, distance, 300.0, platform))
        detections["features"].append(feature)
    return detections


@pytest.mark.parametrize("bound", [True, False])
def test_report_flags_equal_the_correlation_flags(scene: Scene, bound: bool) -> None:
    detections = every_surface()
    record = scene.correlate(detections, bound)
    data = prepare_report_data(scene.payload, detections, record)
    assert data["association_overlay"] == "accepted"
    flagged = 0
    for shown, row in zip(data["targets"]["features"], record["features"], strict=True):
        for key in ("correlation_status", "review_required", "coastal_review_required"):
            assert shown["properties"][key] == row["properties"][key]
        flagged += row["properties"]["coastal_review_required"]
    assert flagged == 6  # Half of them are also near infrastructure.
    page = build_html_report(scene.payload, detections, record)
    assert f"Harbour and coastal research ({flagged})" in page
    # Every target appears in exactly one table, with or without a record.
    alone = build_html_report(scene.payload, detections)
    assert f"Harbour and coastal research ({flagged})" in alone
    for feature in detections["features"]:
        cell = f"<td>{feature['properties']['target_id']}</td>"
        assert page.count(cell) == alone.count(cell) == 1


def test_coastal_target_without_radar_pixels_needs_no_coastal_review(
    scene: Scene, monkeypatch: pytest.MonkeyPatch
) -> None:
    def masked(targets: Any, positions: Any, region: Any, bands: Any) -> Any:
        result = scene_support(targets, positions, region, bands)
        result.excluded[0] = "excluded_invalid_sar"
        del result.points[0]
        return result

    monkeypatch.setattr(correlation_agent, "scene_support", masked)
    detections = collection(target("A"))
    detections["features"][0]["properties"].update(annotations("water", 20.0))
    record = scene.correlate(detections)
    assert record["features"][0]["properties"]["coastal_review_required"] is False
    data = prepare_report_data(scene.payload, detections, record)
    assert data["states"] == {"excluded_invalid_sar": 1}
    shown = data["targets"]["features"][0]["properties"]
    assert shown["coastal_review_required"] is False
    page = build_html_report(scene.payload, detections, record)
    assert "Harbour and coastal research (0)" in page
    assert "Excluded in-area returns (1)" in page
