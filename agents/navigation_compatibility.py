"""Metadata-only HH/HV assessment for the frozen public navigation candidates.

Compare the *requirements* of the separate research and production paths.
Do not run a detector, read SAR bands, or assign a split. The exposure screen
uses the original movement envelope, even after refining the midpoint.
"""

import hashlib
import json
import math
from collections import Counter
from itertools import combinations
from typing import Any

from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import REPO_ROOT, digest
from agents.mastertrack import bracket, refine
from agents.navigation_exposure import _xy, check_exposure
from agents.public_cache import read_metadata
from agents.public_navigation import AREA
from agents.public_tracks import SOURCES

Row = dict[str, Any]
_MODEL = "c887d7f1a14b51bfb93ee3f198a4821fb7de764deeaf647fbdbcf80cdd12f7f0"
_HH_COUNTS = {"MSM123": 5, "M212": 2, "M213": 1}


def _metadata(path: str, expected: str) -> Row:
    data = read_metadata(REPO_ROOT / path)
    if hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("HH/HV reference metadata changed")
    obj: Row = json.loads(data)
    return obj


def _contracts() -> tuple[Row, Row]:
    # Pin the exact reviewed model.yaml (only newline differences allowed).
    # This keeps metadata replay independent of model and YAML dependencies.
    model = read_metadata(REPO_ROOT / "configs/model.yaml").replace(b"\r\n", b"\n")
    if hashlib.sha256(model).hexdigest() != _MODEL:
        raise ValueError("Review the changed detector configuration")
    lock = json.loads(
        read_metadata(
            REPO_ROOT / "configs/reservations/hh_hv_collection_v010.lock.json"
        )
    )
    base = "datasets/hh_hv_transfer/v0.1.0"
    seal = _metadata(f"{base}/seal.json", lock["seal_sha256"])
    reference = _metadata(f"{base}/collection.json", seal["collection"]["sha256"])
    protocol = _metadata(
        "configs/reservations/hh_hv_transfer_v010.json", reference["protocol"]["sha256"]
    )
    reservation = _metadata(
        "reservations/hh_hv/v0.1.0/seal.json", reference["reservation_seal_sha256"]
    )
    manifest = _metadata(
        "reservations/hh_hv/v0.1.0/manifest.json", reservation["files"]["manifest.json"]
    )
    generator = _metadata(
        "configs/candidates/hh_hv_local_contrast_v010.json",
        manifest["generator_config_sha256"],
    )
    bands = [band for a in reference["areas"] for band in a["native_bands"]]
    angles = [band["incidence_mid_swath_deg"] for band in bands]
    if (
        seal["status"] != "provisional_unscored_not_benchmark"
        or protocol["bands"] != generator["polarizations"]
        or protocol["bands"] != ["HH", "HV"]
        or protocol["roi_size_px"] ** 2 > generator["maximum_roi_pixels"]
        or reference["compatibility_established"]
        or reference["classifier_scored"]
        or any(
            b["mode"] != "IW"
            or b["range_spacing_m"] != 10
            or b["azimuth_spacing_m"] != 10
            or b["thermal_noise_corrected"] != "false"
            for b in bands
        )
    ):
        raise ValueError("Inconsistent HH/HV reference contracts")
    return {
        "detector": "xview3",
        "detector_bands": ["VV", "VH"],
        "model_yaml_lf_sha256": _MODEL,
        "research_generator": generator["version"],
        "research_bands": protocol["bands"],
        "units": generator["input_units"],
        "calibration": protocol["calibration"],
        "resampling": protocol["resampling"],
        "roi_size_px": protocol["roi_size_px"],
        "background_support": generator["support"],
        "background_ring_outer_px": generator["outer_window_px"],
        "background_guard_px": generator["guard_window_px"],
        "separate_classifier_chip_px": protocol["target_chip_size_px"],
        "reference_seal_sha256": lock["seal_sha256"],
        "reference_status": seal["status"],
        "reference_areas": len(reference["areas"]),
        "reference_spacing_m": 10,
        "reference_incidence_mid_swath_deg": [min(angles), max(angles)],
        "reference_thermal_noise_corrected": False,
        "reference_confirmed_vessels": reference["confirmed_vessels"],
        "reference_plausible_icebergs": reference["plausible_icebergs"],
    }, manifest


def _verify_window(candidate: Row, window: Row, area: Row) -> None:
    """Reproduce the exact direct-fix assessment before using aggregate fields."""
    times = bracket(candidate)
    if window.get("status") != "direct_navigation" or not window.get("fixes"):
        raise ValueError("Expected direct navigation")
    fixes = {}
    for t, record in zip(times, window["fixes"], strict=True):
        if record["time"] != utc_string(t):
            raise ValueError("Unexpected one-second timestamp")
        fixes[t] = {k: record[k] for k in ("lon", "lat", "flag")}
    if digest(refine(candidate, fixes, area)) != digest(window):
        raise ValueError("Navigation window differs from direct fixes or candidate")


def assess_compatibility(
    candidates: dict[str, list[Row]], windows: dict[str, list[Row]]
) -> Row:
    """Screen the eight HH/HV overlaps. Publish no coordinates or product IDs."""
    if candidates.keys() != windows.keys() or candidates.keys() != _HH_COUNTS.keys():
        raise ValueError("Unexpected voyage set")
    contracts, manifest = _contracts()
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    guard = manifest["policy"]["minimum_group_separation_m"]
    reserved = {scene["acquisition_group"] for scene in manifest["scenes"]}
    rows: list[Row] = []
    proposals: dict[str, tuple[tuple[float, float], float]] = {}
    groups: set[str] = set()
    ids: set[str] = set()
    for voyage, count in _HH_COUNTS.items():
        hits = candidates[voyage]
        if sum(c["polarization"] == "HH/HV" for c in hits) != count or len(
            hits
        ) != count + int(voyage == "MSM123"):
            raise ValueError("Unexpected frozen candidate population")
        for index, (c, window) in enumerate(zip(hits, windows[voyage], strict=True), 1):
            _verify_window(c, window, area)
            stamp = parse_utc(c["midpoint_utc"])
            source = SOURCES[voyage]
            if not stamp or not source.start <= stamp.date() <= source.end:
                raise ValueError("Navigation candidate outside voyage")
            group = c["acquisition_group"]
            if group in groups or c["product_id"] in ids:
                raise ValueError("Repeated navigation acquisition group")
            groups.add(group)
            ids.add(c["product_id"])
            pol = c["polarization"]
            exposure = check_exposure(c, polarization=pol)
            key = f"{voyage}/{index}"
            proposals[key] = (
                _xy(c["lon"], c["lat"]),
                exposure["proposed_roi_radius_m"],
            )
            if pol == "VV/VH":
                continue
            rows.append(
                {
                    "candidate": key,
                    "voyage": voyage,
                    "platform": group.split("_")[0],
                    "direct_samples": window["sample_count"],
                    "midpoint_shift_m": round(window["midpoint_shift_m"], 1),
                    "displacement_during_slice_m": round(window["displacement_m"], 1),
                    "reference_datatake": group in reserved,
                    "known_identity_match": exposure["known_identity_match"],
                    "full_scene_intersects_held_out_scene": exposure[
                        "full_scene_intersects_held_out_scene"
                    ],
                    "proposed_roi_radius_m": exposure["proposed_roi_radius_m"],
                    "proposed_roi_inside_footprint": exposure[
                        "proposed_roi_inside_footprint"
                    ],
                    "prior_roi_conflict": exposure["proposed_roi_conflict"],
                    "prior_gap_km_floor": exposure["proposed_roi_to_prior_km_floor"],
                    "held_out_scene_gap_km_floor": exposure[
                        "proposed_roi_to_held_out_scene_km_floor"
                    ],
                }
            )
    # The VV/VH proposal is a potential neighbour too. Do not count it as
    # HH/HV. Sharing a hull is another dependence even across distant passes.
    pairs = []
    for (a, (x, r)), (b, (y, s)) in combinations(proposals.items(), 2):
        if math.dist(x, y) - r - s <= guard:
            pairs.append([a, b])
    return {
        "schema": "tritoneye.navigation_compatibility.v1",
        "status": "hh_hv_catalogue_only",
        "contracts": contracts,
        "candidates": len(rows),
        "by_voyage": dict(Counter(r["voyage"] for r in rows)),
        "by_platform": dict(Counter(r["platform"] for r in rows)),
        "native_groups": len(rows),
        "by_candidate": rows,
        "candidate_key": "Voyage and one-based Phase 2 ordinal including VV/VH",
        "prior_roi_conflicts": sum(r["prior_roi_conflict"] for r in rows),
        "navigation_roi_pairs_within_guard": pairs,
        "separation_guard_m": guard,
        "same_ship_voyage_groups": [["MSM123"], ["M212", "M213"]],
        "research_mode_and_band_matches": len(rows),
        "unverified": [
            "native annotation, line time, incidence angle and pixel spacing",
            "thermal noise handling, calibration LUT and native offsets",
            "finite co-registered bands, complete background ring and target chip",
            "valid water, competing returns, target identity and independent review",
        ],
        "detector_eligible": 0,
        "transfer_compatibility_established": False,
        "classifier_scored": False,
        "split_assigned": False,
        "imagery_cleared": False,
        "training_approved": False,
        "labels_admitted": 0,
    }
