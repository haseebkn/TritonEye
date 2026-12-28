"""Review only the pinned, bounded VV/VH navigation window. Never creates labels."""

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

from agents.artifacts import REPO_ROOT as REPO_ROOT
from agents.artifacts import digest
from agents.ingest.storage import STORAGE_BLOCKED_EXIT as STORAGE_BLOCKED_EXIT
from agents.ingest.storage import StorageBlockedError as StorageBlockedError
from agents.navigation_annotation import ensure_annotation
from agents.navigation_compatibility import assess_compatibility
from agents.navigation_exposure import check_exposure
from agents.navigation_measurements import ensure_measurement
from agents.navigation_raster import Raster
from agents.navigation_refinement import _encode, _inputs
from agents.navigation_timing import estimate, return_clock
from agents.navigation_visibility import preview, screen
from agents.navigation_water import check_water
from agents.navigation_window import plan_window
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT as ROOT

CONFIG = REPO_ROOT / "configs/navigation_review_v1.json"
PROTOCOL = "3af20d7e2f2630cc2f3430ca7aeaa477d23c611f9bff2d3be9c9361319a01dc4"
Row = dict[str, Any]


def _load(path: Path) -> Row:
    return json.loads(read_metadata(path))  # type: ignore[no-any-return]


def _inputs_for_review(rules: Row) -> tuple[Row, Row, Row, Row]:
    folder = ROOT / "refinement" / rules["input_run"]
    receipt = _load(folder / "public_summary.json")
    private = _load(folder / "private.json")
    if (
        digest(receipt) != rules["input_run"]
        or digest(private) != receipt["private_evidence_sha256"]
    ):
        raise ValueError("Changed refinement evidence")
    _, candidates = _inputs()
    windows = private["windows"]
    compat = assess_compatibility(candidates, windows)
    (candidate,) = [
        c
        for group in candidates.values()
        for c in group
        if c["polarization"] == "VV/VH"
    ]
    (window,) = [
        row
        for group in windows.values()
        for row in group
        if row["polarization"] == "VV/VH"
    ]
    path = ensure_annotation(ROOT / "high_rate")
    timing = estimate(path, candidate, window)
    exposure = check_exposure(candidate)
    if (
        digest(timing) != digest(private["vv_vh_timing"])
        or digest(exposure) != digest(receipt["vv_vh_exposure"])
        or exposure["proposed_roi_conflict"]
        or exposure["known_identity_match"]
        or exposure["separation_guard_m"] != rules["nearest_prior_guard_m"]
        or exposure["proposed_roi_radius_m"] != rules["review_radius_m"]
    ):
        raise ValueError("Changed timing or split restrictions")
    return candidate, timing, _load(path), compat


def _check_water(candidate: Row, radius: int) -> Row:
    water = check_water(candidate["lon"], candidate["lat"], radius)
    if water["water_eligible"] is not True:
        raise ValueError("Water eligibility unresolved")
    return water


def bounded_chips(
    candidate: Row, timing: Row, annotation: Row, rules: Row, *, download: bool
) -> tuple[list[list[int]], list[list[int]], Row, Row, Row]:
    """Decode the exact authorized pair only after all storage and water checks."""
    paths = {}
    hashes = {}
    for band in rules["polarization"]:
        paths[band], hashes[band] = ensure_measurement(
            band, ROOT / "radar", offline=not download
        )
    info = annotation["timing"]
    spacing = float(info["azimuthPixelSpacing"])
    if spacing != float(info["rangePixelSpacing"]) or spacing != 10.0:
        raise ValueError("Unexpected native pixel spacing")
    with Raster(paths["VV"]) as vv, Raster(paths["VH"]) as vh:
        if any(
            (r.width, r.height)
            != (int(info["numberOfSamples"]), int(info["numberOfLines"]))
            for r in (vv, vh)
        ) or (vv.tile_width, vv.tile_height) != (vh.tile_width, vh.tile_height):
            raise ValueError("Mismatched native raster geometry")
        plan = plan_window(
            candidate,
            timing,
            annotation,
            block_width=vv.tile_width,
            block_height=vv.tile_height,
        )
        scope = plan["public"]
        if (
            scope["review_size_pixels"] != rules["window_side_px"]
            or scope["review_envelope_m"] != rules["review_radius_m"]
        ):
            raise ValueError("Changed review area")
        water = _check_water(candidate, scope["read_envelope_m"])
        allowed = {(i, j) for i, j in plan["tile_indices"]}
        a, b = (r.read_window(*plan["window"], allowed_tiles=allowed) for r in (vv, vh))
    return a, b, plan, water, hashes


def _read_pair(
    candidate: Row, timing: Row, annotation: Row, rules: Row, *, download: bool
) -> tuple[Row, Row, bytes | None]:
    a, b, plan, water, hashes = bounded_chips(
        candidate, timing, annotation, rules, download=download
    )
    scope = plan["public"]
    spacing = float(annotation["timing"]["azimuthPixelSpacing"])
    col, row = plan["window"][:2]
    result = screen(
        a,
        b,
        rules,
        center_xy=(timing["pixel"] - col, timing["line"] - row),
        spacing_m=spacing,
    )
    image = (
        preview(a, b, result["median_dn"])
        if result["public"]["valid_support"]
        else None
    )
    local = {
        "plan": plan,
        "measurements_sha256": hashes,
        "screen": result,
        "preview_sha256": hashlib.sha256(image).hexdigest() if image else None,
    }
    public = {
        "window_plan": scope,
        "water": water,
        "screen": result["public"],
        "measurements_sha256": hashes,
    }
    if result["public"]["outcome"] == "single_candidate_unverified":
        (peak,) = [p for p in result["peaks"] if p["inside_search"]]
        x, y = peak["peak_xy"]
        clock = return_clock(annotation, timing, col + x, row + y)
        local["peak_clock"] = clock
        public["single_peak_diagnostics"] = {
            "nominal_offset_nearest_10m": round(peak["nominal_offset_m"], -1),
            "grid_minus_line_ms": clock["grid_minus_line_ms"],
            "grid_minus_navigation_ms": clock["grid_minus_navigation_ms"],
            "motion_compensated": False,
        }
    return public, local, image


def assess(
    *, preflight: bool = False, download: bool = False
) -> tuple[Row, Row, bytes | None]:
    rules = _load(CONFIG)
    if digest(rules) != PROTOCOL or (preflight and download):
        raise ValueError("Unrecognized review protocol or mode")
    candidate, timing, annotation, compat = _inputs_for_review(rules)
    if preflight:
        # A provisional layout checks crop geometry only. Before reading, the
        # measurement path independently re-plans with both actual TIFF headers.
        plan = plan_window(
            candidate, timing, annotation, block_width=512, block_height=512
        )
        vv_vh = {
            "provisional_layout": plan["public"],
            "water": _check_water(candidate, rules["review_radius_m"]),
            "screen": None,
        }
        local = {"provisional_plan": plan}
        image = None
    else:
        vv_vh, local, image = _read_pair(
            candidate, timing, annotation, rules, download=download
        )
    private = {
        "input_run": rules["input_run"],
        "timing": timing,
        "vv_vh": local,
        "hh_hv": compat,
    }
    public = {
        "schema": "tritoneye.navigation_review.v1",
        "status": "preflight_only" if preflight else "development_screen_only",
        "input_run": rules["input_run"],
        "protocol_sha256": PROTOCOL,
        "private_evidence_sha256": digest(private),
        "hh_hv": {
            key: compat[key]
            for key in (
                "status",
                "candidates",
                "by_voyage",
                "by_platform",
                "native_groups",
                "prior_roi_conflicts",
                "same_ship_voyage_groups",
                "detector_eligible",
                "transfer_compatibility_established",
            )
        },
        "navigation_roi_pairs_within_guard": len(
            compat["navigation_roi_pairs_within_guard"]
        ),
        "vv_vh": vv_vh,
        "windows_read": int(not preflight),
        "independent_review": False,
        "identity_verified": False,
        "detector_run": False,
        "training_approved": False,
        "evaluation_approved": False,
        "labels_admitted": 0,
    }
    return public, private, image


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--download",
        action="store_true",
        help="Download the pinned pair if missing (1.12 GB)",
    )
    mode.add_argument("--verify", type=Path, help="Replay the saved aggregate offline")
    parser.add_argument(
        "--preflight",
        action="store_true",
        help="Use metadata and water references only",
    )
    args = parser.parse_args(argv)
    if args.download and args.preflight:
        parser.error("Preflight never downloads imagery")
    try:
        public, private, image = assess(
            preflight=args.preflight, download=args.download
        )
        key = digest(public)
        folder = ROOT / "review" / key
        files = {"private.json": _encode(private)}
        if image is not None:
            files["review.png"] = image
        files["public_summary.json"] = _encode(public)
        if args.verify:
            if digest(_load(args.verify)) != key or any(
                read_metadata(folder / k) != v for k, v in files.items()
            ):
                raise ValueError("Saved review differs from offline replay")
        else:
            for name, body in files.items():
                publish_once(folder / name, body)
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "status": public["status"],
                    "windows_read": public["windows_read"],
                    "labels_admitted": 0,
                }
            )
        )
        return 0
    except StorageBlockedError as exc:
        print(str(exc), file=sys.stderr)
        return STORAGE_BLOCKED_EXIT
    except (ValueError, OSError, KeyError, TypeError, IndexError, OverflowError) as exc:
        print(f"Navigation review incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
