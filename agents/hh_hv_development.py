"""Offline native HH/HV research detector for the sealed development windows.

Run with no arguments to create local evidence, or --verify <aggregate> to
reproduce it. Never scores a vessel classifier or reads a held-out test ROI.
"""

import argparse
import hashlib
import io
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np

from agents.artifacts import REPO_ROOT as REPO_ROOT
from agents.artifacts import digest
from agents.calibration import CalibrationError
from agents.hh_hv_candidates import CONFIG_SHA256
from agents.hh_hv_candidates import frozen_settings as frozen_settings
from agents.hh_hv_native import BANDS, Band, detect, prepare_band
from agents.hh_hv_native import check_window as check_window
from agents.navigation_compatibility import _contracts
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

Row = dict[str, Any]
OUTPUT = ROOT / "hh_development"
BASE = REPO_ROOT / "data/hh_hv_transfer/v010_native_01"
COLLECTION = REPO_ROOT / "datasets/hh_hv_transfer/v0.1.0/collection.json"
RASTERS = REPO_ROOT / "configs/candidates/hh_hv_calibrated_windows_v1.json"
SEAL = "52db14c54ac0fcf3f83187e2dd17d6dfc547ee30b83a9d2c2caac0ccdefe5d57"
GRID_HASH = "73c0ecabd0daa8c241b4c199bfe52847a944f654b567ed7e26b5508798997bd5"


def _bound(ref: Row) -> tuple[Path, bytes]:
    path = REPO_ROOT / ref["path"]
    if (
        not path.is_relative_to(BASE)
        or path.resolve() != path.absolute()
        or ".." in path.parts
        or not path.resolve().is_relative_to(BASE.resolve())
    ):
        raise ValueError("Source outside the frozen native release")
    raw = read_metadata(path)
    if hashlib.sha256(raw).hexdigest() != ref["sha256"]:
        raise ValueError("Native source changed")
    return path, raw


def _release() -> tuple[Row, Row, Row]:
    contract, reservation = _contracts()
    seal = read_metadata(COLLECTION.parent / "seal.json")
    collection = read_metadata(COLLECTION)
    hashes = json.loads(read_metadata(RASTERS))
    if (
        contract["reference_seal_sha256"] != SEAL
        or hashlib.sha256(seal).hexdigest() != SEAL
        or hashlib.sha256(collection).hexdigest()
        != json.loads(seal)["collection"]["sha256"]
        or digest(hashes) != GRID_HASH
        or hashes["collection_seal_sha256"] != SEAL
        or hashes["format"] != "CHW <f4"
    ):
        raise ValueError("Unrecognized development release")
    return json.loads(collection), reservation, hashes["windows"]


def _plan(release: Row, reservation: Row, prepared: Row, hashes: Row) -> list[Row]:
    """Check the complete set of exact authorized geometries before loading arrays."""
    expected = {s["product_id"]: s for s in reservation["scenes"]}
    areas = {a["id"]: a for a in release["areas"]}
    records = prepared["scenes"]
    if (
        prepared["scored"] is not False
        or prepared["failures"]
        or len(expected) != 8
        or len(records) != 8
        or {s["scene"]["product_id"] for s in records} != expected.keys()
        or len(areas) != 16
        or len(release["areas"]) != 16
        or areas.keys() != hashes.keys()
    ):
        raise ValueError("Incomplete development inventory")
    for record in records:
        scene = record["scene"]
        if (
            scene != expected[scene["product_id"]]
            or scene["split"] not in ("train", "validation")
            or scene["polarizations"] != ["hh", "hv"]
            or record["scored"] is not False
            or record["resampled"] is not False
            or [b["polarization"] for b in record["native_bands"]] != list(BANDS)
            or sorted(r["regime"] for r in record["rois"]) != ["coastal", "offshore"]
        ):
            raise ValueError("Development scene mismatch")
        for roi in record["rois"]:
            area = areas.pop(roi["id"], None)
            if (
                area is None
                or area["product_id"] != scene["product_id"]
                or area["split"] != scene["split"]
                or area["group"] != scene["geographic_group"]
                or area["native_bands"] != record["native_bands"]
                or any(area[k] != roi[k] for k in ("geometry", "window", "chip"))
                or len(roi["bands"]) != 2
            ):
                raise ValueError("Unapproved area or band alignment")
    if areas:
        raise ValueError("Missing development window")
    return list(records)


def _prepare(record: Row, index: int) -> Band:
    band = record["native_bands"][index]
    return prepare_band(
        record["scene"]["name"],
        BANDS[index],
        _bound(band["annotation"])[0],
        _bound(band["calibration"])[0],
    )


def _measure(roi: Row, index: int) -> np.ndarray[Any, Any]:
    # Load only the exact authorized bytes, with no pickle or path indirection.
    data = _bound(roi["bands"][index]["dn"])[1]
    values = np.load(io.BytesIO(data), allow_pickle=False)
    if not isinstance(values, np.ndarray):
        raise ValueError("Expected a single NPY measurement")
    return values


def _summary(rows: list[Row]) -> Row:
    counts: Counter[str] = Counter()
    triggers: Counter[str] = Counter()
    contexts: Counter[str] = Counter()
    single_pixel = 0
    for row in rows:
        support = row["support"]
        for key in (
            "roi_pixels",
            "valid_pixels",
            "evaluated_pixels",
            "bright_pixels",
            "candidate_count",
        ):
            counts[key] += support[key]
        for point in row["candidates"]:
            single_pixel += int(point["component_pixels"] == 1)
            contexts[point["classifier_context_status"]] += 1
            triggers["+".join(point["triggered_polarizations"])] += 1
    return {
        "windows": len(rows),
        "acquisitions": len({r["acquisition_group"] for r in rows}),
        **counts,
        "single_pixel_components": single_pixel,
        "trigger_at_peak": dict(triggers),
        "context": dict(contexts),
        "windows_with_candidates": sum(bool(r["candidates"]) for r in rows),
    }


def assess() -> tuple[Row, Row]:
    release, reservation, hashes = _release()
    native = json.loads(_bound(release["prepared"])[1])
    records = _plan(release, reservation, native, hashes)
    settings, _ = frozen_settings()
    rows = []
    for record in records:
        scene = record["scene"]
        bands = (_prepare(record, 0), _prepare(record, 1))
        for roi in record["rois"]:
            check_window(bands, roi["window"])
            _bound(roi["chip"])
            result = detect(
                bands,
                roi["window"],
                (_measure(roi, 0), _measure(roi, 1)),
                expected_sha256=hashes[roi["id"]],
            )
            rows.append(
                {
                    "id": roi["id"],
                    "regime": roi["regime"],
                    "split": scene["split"],
                    "acquisition_group": scene["acquisition_group"],
                    "window": roi["window"],
                    **result,
                }
            )
    private = {"windows": rows, "manifest_sha256": release["prepared"]["sha256"]}
    return {
        "schema": "tritoneye.hh_hv_development.v1",
        "status": "candidate_generation_only",
        "collection_seal_sha256": SEAL,
        "raster_digests_sha256": GRID_HASH,
        "generator": settings.version,
        "generator_config_sha256": CONFIG_SHA256,
        "private_evidence_sha256": digest(private),
        "bands": list(BANDS),
        "units": "sigma0_db",
        "verified_calibrated_bands": 2 * len(rows),
        "totals": _summary(rows),
        "by_regime": {
            v: _summary([r for r in rows if r["regime"] == v])
            for v in ("coastal", "offshore")
        },
        "by_split": {
            v: _summary([r for r in rows if r["split"] == v])
            for v in ("train", "validation")
        },
        "classifier_scored": False,
        "xview3_run": False,
        "shoreline_filter_applied": False,
        "test_windows_read": 0,
        "labels_admitted": 0,
        "operational_alerts": 0,
        "promotion_eligible": False,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="Replay both saved outputs offline")
    args = parser.parse_args(argv)
    try:
        public, private = assess()
        key = digest(public)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Unexpected development result")
        for name, item in (("private", private), ("public_summary", public)):
            path = OUTPUT / key / (name + ".json")
            if args.verify:
                if read_metadata(path, 128 * 1024**2) != _json(item):
                    raise ValueError("Saved evidence differs from replay")
            else:
                publish_once(path, _json(item))
        print(
            json.dumps({"run": key, "verified": bool(args.verify), **public["totals"]})
        )
        return 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        CalibrationError,
        ET.ParseError,
    ) as exc:
        print(f"HH/HV development replay incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
