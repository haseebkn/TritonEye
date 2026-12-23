"""Metadata-only regional conflict checks. Never grant imagery or split access.

The public targeted-collection lock binds a local snapshot of prior regions.
Verify its inputs, the current reservation inventory and the benchmark locks.
Keep scene overlap separate from proximity to protected annotation regions.
"""

import hashlib
import json
import math
import re
from collections import Counter
from datetime import UTC, datetime
from itertools import groupby, pairwise
from pathlib import Path
from typing import Any

from agents.acquisition import native_acquisition_group, product_id
from agents.ais_validation import parse_utc
from agents.artifacts import REPO_ROOT as REPO_ROOT
from agents.artifacts import digest
from agents.track_geometry import (
    _intersect,
)
from agents.track_geometry import (
    _location as _location,
)
from agents.track_geometry import (
    boundary_distance_m as boundary_distance_m,
)
from agents.track_geometry import (
    covers as covers,
)
from agents.track_geometry import (
    validate_geometry as validate_geometry,
)

_LOCK = "configs/reservations/targeted_collection_v010.lock.json"
_TARGET = "reservations/targeted_collection/v0.1.0/manifest.json"
_FROZEN = "data/research/targeted_passes_v010_01/priors.json"
_ALLEN = "datasets/allenai_nl/v0.1.0/release.json"
_GUARD_M = 10_000  # source_reservation.assign
_Point = tuple[float, float]
_Ring = tuple[_Point, ...]
_Record = dict[str, Any]


def _read(name: str, expected: str = "") -> bytes:
    """Resolve only local JSON metadata and check the exact bytes consumed."""
    path = REPO_ROOT / name
    if (
        path.resolve() != path
        or not path.is_relative_to(REPO_ROOT)
        or path.relative_to(REPO_ROOT).as_posix() != name
        or path.suffix != ".json"
    ):
        raise ValueError("Unsafe exposure metadata path")
    data = path.read_bytes()
    trusted = not expected and (
        name == _LOCK
        or re.fullmatch(r"datasets/nl_benchmark/v[0-9.]+/release\.json", name)
    )
    if not trusted and hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Exposure metadata hash mismatch")
    return data


def _bound(ref: _Record, path: str) -> _Record:
    if ref["path"] != path:
        raise ValueError("Unexpected exposure metadata reference")
    document = json.loads(_read(path, ref["sha256"]))
    if not isinstance(document, dict):
        raise ValueError("Expected an exposure metadata object")
    return document


def _native(name: str) -> str:
    group = native_acquisition_group(name)
    if not group:
        raise ValueError("Unresolved native acquisition")
    return group


def _identity(candidate: _Record, polarization: str) -> tuple[str, set[str]]:
    modes = {"VV/VH": "1SDV", "HH/HV": "1SDH"}
    if polarization not in modes:
        raise ValueError("Unsupported review polarization")
    record = candidate["catalogue_record"]
    name, uid = record["Name"], product_id(record["Id"])
    native = _native(name)
    dates = record["ContentDate"]
    start, end = parse_utc(dates["Start"]), parse_utc(dates["End"])
    if (
        name != candidate["product_name"]
        or uid != product_id(candidate["product_id"])
        or native != candidate["acquisition_group"]
        or name.split("_")[1:4] != ["IW", "GRDH", modes[polarization]]
        or candidate["polarization"] != polarization
        or candidate["classification"] != "interior"
        or not start
        or not end
        or start >= end
        or parse_utc(candidate["start_utc"]) != start
        or parse_utc(candidate["end_utc"]) != end
        or parse_utc(candidate["midpoint_utc"]) != start + (end - start) / 2
    ):
        raise ValueError(f"Expected a consistent interior {polarization} candidate")
    for token, timestamp in zip(name.split("_")[4:6], (start, end), strict=True):
        named = datetime.fromisoformat(token).replace(tzinfo=UTC)
        if abs((named - timestamp).total_seconds()) >= 1:
            raise ValueError("Acquisition interval conflicts with native identity")
    ids: set[str] = set()
    for alias in record.get("catalogue_aliases", [record]):
        key = product_id(alias["Id"])
        if (
            _native(alias["Name"]) != native
            or alias["Name"].split("_")[:8] != name.split("_")[:8]
            or (key == uid and alias["Name"] != name)
            or key in ids
        ):
            raise ValueError("Conflicting catalogue aliases")
        ids.add(key)
    if uid not in ids:
        raise ValueError("Missing selected catalogue identity")
    return native, ids


def _benchmarks(
    hashes: dict[str, str], priors: list[_Record]
) -> tuple[set[str], list[_Record]]:
    """Check both locked assignment and hashed selection, without reading labels."""
    roots = sorted((REPO_ROOT / "datasets/nl_benchmark").glob("v*"))
    held: list[_Record] = []
    groups: set[str] = set()
    available = Counter(
        (a["split"], a.get("acquisition_group"), a["group"], digest(a["geometry"]))
        for a in priors
        if not a["quarantine"]
    )
    for root in roots:
        base = root.relative_to(REPO_ROOT).as_posix()
        path = f"{base}/manifest.json"
        manifest = json.loads(_read(path, hashes[path]))
        selection = json.loads(
            _read(f"{base}/selection.json", manifest["selection_sha256"])
        )
        files = json.loads(_read(f"{base}/release.json"))["files"]
        lock = json.loads(_read(f"{base}/split_lock.json", files["split_lock.json"]))
        if (
            files["manifest.json"] != hashes[path]
            or files["selection.json"] != manifest["selection_sha256"]
            or lock["dataset_version"] != manifest["dataset_version"]
            or lock["selection_digest"] != digest(selection)
            or not 0 < manifest["separation_m"] <= _GUARD_M
            or not lock["assignments"]
        ):
            raise ValueError("Benchmark lock differs from selection")
        for scene, assigned, original in zip(
            manifest["scenes"], lock["assignments"], selection["scenes"], strict=True
        ):
            native = _native(scene["name"])
            rois = [
                {k: roi[k] for k in ("id", "group", "regime", "center", "size")}
                for roi in scene["rois"]
            ]
            if (
                not rois
                or native != scene["acquisition_group"]
                or scene["name"] != original["name"]
                or scene["split"] != original["split"]
                or original["rois"] != rois
                or assigned["rois"] != rois
                or any(
                    scene[k] != assigned[k]
                    for k in ("name", "split", "acquisition_group")
                )
            ):
                raise ValueError("Benchmark split assignment mismatch")
            for roi in scene["rois"]:
                key = (scene["split"], native, roi["group"], digest(roi["geometry"]))
                if not available[key]:
                    raise ValueError("Missing or altered benchmark region")
                available[key] -= 1
            groups.add(native)
            if scene["split"] == "test":
                held.append(scene["footprint"])
    if not held:
        raise ValueError("No held-out scene metadata")
    return groups, held


def _inventory(ids: set[str]) -> tuple[list[_Record], list[_Record], set[str], _Record]:
    target = _bound(json.loads(_read(_LOCK))["manifest"], _TARGET)
    snapshot = _bound(target["private_priors"], _FROZEN)
    hashes = snapshot["prior_metadata_hashes"]
    current = {
        p.relative_to(REPO_ROOT).as_posix()
        for pattern in (
            "reservations/*/*/manifest.json",
            "datasets/nl_benchmark/*/manifest.json",
            "datasets/allenai_nl/*/release.json",
        )
        for p in REPO_ROOT.glob(pattern)
    }
    if current != {
        p for p in hashes if p.startswith(("reservations/", "datasets/"))
    } | {_TARGET}:
        raise ValueError("Stale reservation or benchmark inventory")
    uuid_match = False
    for name, checksum in hashes.items():
        if Path(name).name not in {
            "manifest.json",
            "release.json",
            "selection.json",
            "selection_private.json",
        }:
            raise ValueError("Unexpected prior metadata file")
        data = _read(name, checksum).lower()
        uuid_match |= any(
            key.encode() in data or key.replace("-", "").encode() in data for key in ids
        )
    areas = snapshot["priors"]
    groups, held = _benchmarks(hashes, areas)
    raw = {
        _native(entry.name)
        for entry in (REPO_ROOT / "data/raw").iterdir()
        if entry.name.upper().startswith("S1") and entry.name.upper().endswith(".SAFE")
    }
    groups.update(raw)
    groups.update(snapshot["exposed"])
    for area in areas:
        if area["quarantine"] is not (area["split"] == "quarantine"):
            raise ValueError("Inconsistent quarantine role")
        if not area["quarantine"]:
            groups.add(area["acquisition_group"])
    counts = Counter(area["split"] for area in areas)
    if set(counts) != {"train", "validation", "test", "quarantine"}:
        raise ValueError("Incomplete or ambiguous prior roles")
    release = json.loads(_read(_ALLEN, hashes[_ALLEN]))
    local = release["local_manifest"]
    if (
        release["status"] != "quarantined_qa"
        or hashes[local["path"]] != local["sha256"]
    ):
        raise ValueError("Quarantine reference mismatch")
    if not local["path"].startswith("data/model_research/"):
        raise ValueError("Unexpected quarantine metadata location")
    quarantine = _bound(local, local["path"])
    if not quarantine["sources"]:
        raise ValueError("Missing quarantine source identities")
    groups.update(_native(s["name"]) for s in quarantine["sources"])
    if Counter(digest(c["physical_geometry"]) for c in quarantine["cases"]) != Counter(
        digest(a["geometry"]) for a in areas if a["quarantine"]
    ):
        raise ValueError("Missing or altered quarantine extents")
    plans = target["passes"]
    if not plans or len(plans) != target["reserved"]:
        raise ValueError("Incomplete planned reservation inventory")
    groups.update(p["planned_native_group"] for p in plans)
    if not all(re.fullmatch(r"S1[A-D]_\d{6}_[0-9A-F]{6}", g) for g in groups):
        raise ValueError("Invalid prior acquisition identity")
    planned = [
        {"split": "planned", "geometry": p["target_cell"]["geometry"]} for p in plans
    ]
    return (
        areas + planned,
        held,
        groups,
        {
            "prior_metadata_files": len(hashes),
            "prior_areas_by_split": dict(counts),
            "planned_cells": len(plans),
            "raw_native_groups": len(raw),
            "frozen_exposed_groups": len(snapshot["exposed"]),
            "prior_metadata_uuid_match": uuid_match,
        },
    )


# GRS80 Lambert conformal conic, EPSG:3347. As in source_reservation.assign,
# project vertices and join with straight edges. Omit the false origin since
# this screen needs only distances. No datum/grid correction or image access.
_FLATTENING = 1 / 298.257222101
_E = math.sqrt(_FLATTENING * (2 - _FLATTENING))


def _m(phi: float) -> float:
    return math.cos(phi) / math.sqrt(1 - (_E * math.sin(phi)) ** 2)


def _t(phi: float) -> float:
    u = _E * math.sin(phi)
    return math.tan(math.pi / 4 - phi / 2) * ((1 + u) / (1 - u)) ** (_E / 2)  # type: ignore[no-any-return]


_FIRST, _SECOND = math.radians(49), math.radians(77)
_N = math.log(_m(_FIRST) / _m(_SECOND)) / math.log(_t(_FIRST) / _t(_SECOND))
_FACTOR = 6_378_137 * _m(_FIRST) / (_N * _t(_FIRST) ** _N)


def _xy(lon: float, lat: float) -> _Point:
    if not (-80 <= lon <= -35 and 40 <= lat <= 70):
        raise ValueError("Outside regional projection scope")
    rho = _FACTOR * _t(math.radians(lat)) ** _N
    angle = _N * math.radians(lon + 91 + 52 / 60)
    return rho * math.sin(angle), -rho * math.cos(angle)


def _ring(geometry: _Record) -> _Ring:
    if geometry["type"] != "Polygon" or len(geometry["coordinates"]) != 1:
        raise ValueError("Expected a simple regional polygon")
    # Densified benchmark edges repeat their common corner. Dropping only
    # consecutive duplicates preserves the original polygon and its closure.
    points = [p for p, _ in groupby(geometry["coordinates"][0])]
    validate_geometry({"type": "Polygon", "coordinates": [points]})
    return tuple(_xy(x, y) for x, y in points)


def _edge_gap(point: _Point, ring: _Ring) -> float:
    x, y = point
    best = math.inf
    for (u, v), (s, t) in pairwise(ring):
        dx, dy = s - u, t - v
        fraction = ((x - u) * dx + (y - v) * dy) / (dx * dx + dy * dy)
        fraction = max(0.0, min(1.0, fraction))
        best = min(best, math.dist(point, (u + fraction * dx, v + fraction * dy)))
    return best


def _gap(point: _Point, ring: _Ring) -> float:
    return 0.0 if _location(ring, point) >= 0 else _edge_gap(point, ring)


def _distance(first: _Ring, second: _Ring) -> float:
    if any(
        _intersect(a, b, c, d) for a, b in pairwise(first) for c, d in pairwise(second)
    ):
        return 0.0
    return min(
        min(_gap(p, second) for p in first[:-1]),
        min(_gap(p, first) for p in second[:-1]),
    )


def proposal_radius(motion: float) -> int:
    """Enclose a 512 x 512 chip at 10 m and the original movement allowance."""
    if not math.isfinite(motion) or motion <= 0:
        raise ValueError("Invalid proposal movement allowance")
    return 1000 * math.ceil((math.hypot(2560, 2560) + motion) / 1000)


def _screen(candidate: _Record, polarization: str) -> _Record:
    native, ids = _identity(candidate, polarization)
    footprint = candidate["catalogue_record"]["GeoFootprint"]
    scene = _ring(footprint)
    x, y = candidate["lon"], candidate["lat"]
    motion = candidate["movement_buffer_m"]
    if (
        not covers(footprint, x, y)
        or type(motion) not in (int, float)
        or not 0 < motion < boundary_distance_m(footprint, x, y)
    ):
        raise ValueError("Inconsistent interior candidate or movement allowance")
    center = _xy(x, y)
    # Enclose a nominal 512 x 512 chip at 10 m plus the Phase 2 allowance.
    # Round the *radius* up, then report distances rounded down. Larger
    # movement allowances expand the screen, never narrow it.
    radius = proposal_radius(motion)
    areas, held, groups, summary = _inventory(ids)
    test_scenes = [_ring(g) for g in held]
    overlap = any(_distance(scene, test) == 0 for test in test_scenes)
    test_gap = max(0.0, min(_gap(center, test) for test in test_scenes) - radius)
    full: dict[str, float] = {}
    roi: dict[str, float] = {}
    for area in areas:
        role, polygon = area["split"], _ring(area["geometry"])
        full[role] = min(full.get(role, math.inf), _distance(scene, polygon))
        gap = max(0.0, _gap(center, polygon) - radius)
        roi[role] = min(roi.get(role, math.inf), gap)
    identity = native in groups or summary["prior_metadata_uuid_match"]
    contained = _location(scene, center) > 0 and _edge_gap(center, scene) > radius
    return {
        **summary,
        "known_identity_match": identity,
        "full_scene_intersects_held_out_scene": overlap,
        "full_scene_to_prior_km_floor": {k: int(v // 1000) for k, v in full.items()},
        "proposed_roi_radius_m": radius,
        "proposed_roi_inside_footprint": contained,
        "proposed_roi_to_prior_km_floor": {k: int(v // 1000) for k, v in roi.items()},
        "proposed_roi_to_held_out_scene_km_floor": int(test_gap // 1000),
        "separation_guard_m": _GUARD_M,
        "proposed_roi_conflict": (
            identity or not contained or min(test_gap, *roi.values()) <= _GUARD_M
        ),
        "imagery_cleared": False,
        "training_cleared": False,
    }


def check_exposure(
    candidate: dict[str, Any], *, polarization: str = "VV/VH"
) -> dict[str, Any]:
    """Return aggregate flags only. Missing or inconsistent inputs halt screening."""
    try:
        return _screen(candidate, polarization)
    except (KeyError, TypeError, OSError, ArithmeticError, AttributeError) as exc:
        raise ValueError("Incomplete or malformed exposure evidence") from exc
