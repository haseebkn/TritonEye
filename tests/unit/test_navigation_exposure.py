"""Synthetic, metadata-only split protection for a public navigation candidate."""

import hashlib
import json
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_exposure as exposure
from agents.artifacts import digest

_NAME = "S1C_IW_GRDH_1SDV_20250730T082430_20250730T082450_003929_007D3B_AAAA.SAFE"
_ALIAS = _NAME.replace("AAAA.SAFE", "BBBB_COG.SAFE")
_UUID = "f206d019-17c1-4eb8-a837-1731c83619cd"
_COG = "d33412f7-f942-4d39-8436-2c92ef563127"
_BASE = "datasets/nl_benchmark/v0.1.0"
_LOCAL = "data/model_research/example/manifest.json"
_NATIVE = "S1C_003929_007D3C"
_Record = dict[str, Any]


def _box(west: float, east: float, south: float = 48, north: float = 50) -> _Record:
    points = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [points]}


def _candidate() -> _Record:
    start, end = "2025-07-30T08:24:30Z", "2025-07-30T08:24:50Z"
    return {
        "lon": -54.1234,
        "lat": 49.125,
        "movement_buffer_m": 1200,
        "classification": "interior",
        "acquisition_group": "S1C_003929_007D3B",
        "polarization": "VV/VH",
        "product_id": _UUID,
        "product_name": _NAME,
        "start_utc": start,
        "end_utc": end,
        "midpoint_utc": "2025-07-30T08:24:40Z",
        "catalogue_record": {
            "Name": _NAME,
            "Id": _UUID,
            "ContentDate": {"Start": start, "End": end},
            "GeoFootprint": _box(-55, -53),
            "catalogue_aliases": [
                {"Name": _NAME, "Id": _UUID},
                {"Name": _ALIAS, "Id": _COG.upper()},
            ],
        },
    }


def _put(path: str, value: _Record) -> _Record:
    target = exposure.REPO_ROOT / path
    target.parent.mkdir(parents=True, exist_ok=True)
    data = json.dumps(value).encode()
    target.write_bytes(data)
    return {"path": path, "sha256": hashlib.sha256(data).hexdigest()}


def _evidence(
    *,
    held: _Record | None = None,
    quarantine: _Record | None = None,
    prior_id: str = "",
    omit: str = "",
) -> None:
    extent = _box(-52, -51)
    handle = {
        "id": "a",
        "group": "b",
        "regime": "sea",
        "center": [-51.5, 49],
        "size": 512,
    }
    original = {
        "name": _NAME.replace("007D3B", "007D3C"),
        "split": "test",
        "rois": [handle],
    }
    selection = {"scenes": [original]}
    selected = _put(f"{_BASE}/selection.json", selection)
    assignment = {**original, "acquisition_group": _NATIVE}
    locked = _put(
        f"{_BASE}/split_lock.json",
        {
            "dataset_version": "0.1.0",
            "selection_digest": digest(selection),
            "assignments": [assignment],
        },
    )
    manifest = _put(
        f"{_BASE}/manifest.json",
        {
            "dataset_version": "0.1.0",
            "selection_sha256": selected["sha256"],
            "separation_m": 1000,
            "scenes": [
                {
                    **assignment,
                    "rois": [{**handle, "geometry": extent}],
                    "footprint": held or _box(-53.25, -50),
                    "product_id": prior_id,
                }
            ],
        },
    )
    _put(
        f"{_BASE}/release.json",
        {
            "files": {
                "manifest.json": manifest["sha256"],
                "split_lock.json": locked["sha256"],
                "selection.json": selected["sha256"],
            }
        },
    )
    quarantine = quarantine or _box(-61, -60)
    local = _put(
        _LOCAL,
        {
            "cases": [{"physical_geometry": quarantine}],
            "sources": [{"name": original["name"]}],
        },
    )
    release = _put(
        exposure._ALLEN, {"status": "quarantined_qa", "local_manifest": local}
    )
    prior = _put(
        exposure._FROZEN,
        {
            "exposed": [_NATIVE],
            "prior_metadata_hashes": {
                f["path"]: f["sha256"] for f in (manifest, release, local)
            },
            "priors": [
                {
                    "split": role,
                    "quarantine": role == "quarantine",
                    "acquisition_group": _NATIVE,
                    "group": "b",
                    "geometry": quarantine if role == "quarantine" else extent,
                }
                for role in ("train", "validation", "test", "quarantine")
                if role != omit
            ],
        },
    )
    target = _put(
        exposure._TARGET,
        {
            "private_priors": prior,
            "reserved": 1,
            "passes": [
                {"planned_native_group": _NATIVE, "target_cell": {"geometry": extent}}
            ],
        },
    )
    _put(exposure._LOCK, {"manifest": target})


@pytest.fixture
def root(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(exposure, "REPO_ROOT", tmp_path.resolve())
    (tmp_path / "data/raw").mkdir(parents=True)
    return tmp_path


def test_scene_intersection_is_distinct_from_review_area(root: Path) -> None:
    _evidence()
    report = exposure.check_exposure(_candidate())
    assert report["full_scene_intersects_held_out_scene"] is True
    assert report["proposed_roi_radius_m"] == 5000
    assert report["proposed_roi_inside_footprint"] is True
    assert report["proposed_roi_to_held_out_scene_km_floor"] > 45
    assert report["proposed_roi_conflict"] is False
    assert report["known_identity_match"] is False
    assert report["imagery_cleared"] is report["training_cleared"] is False
    text = json.dumps(report, allow_nan=False)
    for private in (_NAME, _UUID, _COG, _NATIVE, "007D3B", "2025", "54.1234", "49.125"):
        assert private not in text


@pytest.mark.parametrize("source", ["raw", "uuid", "quarantine", "held", "edge"])
def test_any_conflict_stops_review(root: Path, source: str) -> None:
    near = _box(-54.3, -54.25)
    _evidence(
        held=near if source == "held" else None,
        quarantine=near if source == "quarantine" else None,
        prior_id=_COG if source == "uuid" else "",
    )
    candidate = _candidate()
    if source == "raw":
        (root / "data/raw" / _ALIAS).mkdir()
    if source == "edge":
        candidate["lon"] = -54.96
    report = exposure.check_exposure(candidate)
    assert report["known_identity_match"] is (source in ("raw", "uuid"))
    assert report["proposed_roi_inside_footprint"] is (source != "edge")
    assert report["proposed_roi_conflict"] is True
    assert report["imagery_cleared"] is False


@pytest.mark.parametrize(
    "file",
    [
        exposure._LOCK,
        exposure._TARGET,
        exposure._FROZEN,
        exposure._ALLEN,
        _LOCAL,
        f"{_BASE}/split_lock.json",
        f"{_BASE}/manifest.json",
        f"{_BASE}/selection.json",
        "reservations/extra/v0.2.0/manifest.json",
    ],
)
def test_changed_or_stale_inventory_fails_closed(root: Path, file: str) -> None:
    _evidence()
    _put(file, {})
    with pytest.raises(ValueError):
        exposure.check_exposure(_candidate())


def test_missing_or_partial_frozen_data_stops_screen(root: Path) -> None:
    with pytest.raises(ValueError):
        exposure.check_exposure(_candidate())
    _evidence(omit="quarantine")
    with pytest.raises(ValueError):
        exposure.check_exposure(_candidate())
    _evidence(omit="test")
    with pytest.raises(ValueError, match="benchmark region"):
        exposure.check_exposure(_candidate())


def test_rehashed_but_conflicting_split_is_rejected(root: Path) -> None:
    _evidence()
    path = f"{_BASE}/split_lock.json"
    changed = json.loads((root / path).read_bytes())
    changed["assignments"][0]["split"] = "train"
    release = json.loads((root / _BASE / "release.json").read_bytes())
    release["files"]["split_lock.json"] = _put(path, changed)["sha256"]
    _put(f"{_BASE}/release.json", release)
    with pytest.raises(ValueError, match="assignment mismatch"):
        exposure.check_exposure(_candidate())


def test_alias_must_refer_to_same_slice(root: Path) -> None:
    _evidence()
    row = _candidate()
    row["catalogue_record"]["catalogue_aliases"][1]["Name"] = _ALIAS.replace(
        "082450", "082510"
    )
    with pytest.raises(ValueError, match="aliases"):
        exposure.check_exposure(row)


@pytest.mark.parametrize(
    "change",
    [
        {"product_id": _COG},
        {"movement_buffer_m": float("nan")},
        {"polarization": "HH/HV"},
        {"lon": -51},
        {"acquisition_group": _NATIVE},
    ],
)
def test_identity_and_position_fail_closed(root: Path, change: _Record) -> None:
    _evidence()
    with pytest.raises(ValueError):
        exposure.check_exposure({**_candidate(), **change})


def test_projection_intersection_and_boundary_cases() -> None:
    # Cross without vertex containment, contain completely, and touch.
    source = _box(-55, -53)
    points = source["coordinates"][0]
    points.insert(2, points[1])  # Densified corner
    ring = exposure._ring(source)
    for other in (_box(-54.5, -54, 47, 51), _box(-54.5, -54, 48.5, 49), _box(-53, -52)):
        assert exposure._distance(ring, exposure._ring(other)) == 0
    assert exposure._distance(ring, exposure._ring(_box(-52, -51))) > 60_000
    with pytest.raises(ValueError):
        exposure._ring(_box(-55, -53, -5, 10))
