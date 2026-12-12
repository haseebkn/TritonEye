"""Verified checkout relocation fixtures. No GIS runtime or satellite data needed."""

import json
from pathlib import Path, PureWindowsPath
from typing import Any

import pytest

from agents.artifacts import sha256_file, write_json
from agents.replay_paths import rebase_inputs

OLD = PureWindowsPath(r"E:\TritonEye")
MISSION = Path("missions/run1")
WATCH = Path("data/watch/records/coast/product.json")


@pytest.fixture
def archive(tmp_path: Path) -> dict[str, Any]:
    folder = tmp_path / MISSION
    folder.mkdir(parents=True)
    ais = folder / "ais_filtered.csv"
    ais.write_bytes(b"sample")
    raw = tmp_path / "data/raw"
    raw.mkdir(parents=True)
    bands = {}
    hashes = {}
    for band in ("VV", "VH"):
        path = raw / f"{band}.tiff"
        path.write_bytes(band.encode())
        hashes[band] = sha256_file(path)
        bands[band] = str(OLD / path.relative_to(tmp_path))
    payload = {
        "mission_id": "run1",
        "sar_product_id": "product",
        "sar_bands": bands,
        "ais_telemetry": str(OLD / MISSION / ais.name),
    }
    processing = {
        "sar_product_id": "product",
        "input_sha256": hashes,
        "input_paths": bands,
    }
    write_json(folder / "ingest.json", payload)
    write_json(folder / "inference.json", {**payload, "processing": processing})
    write_json(folder / "processing.json", processing)
    attempt = {
        "execution_dir": str(OLD / MISSION),
        "filtered_ais_sha256": sha256_file(ais),
        "selected_product_id": "product",
        "processed_product_id": "product",
    }
    (tmp_path / WATCH).parent.mkdir(parents=True)
    write_json(tmp_path / WATCH, {"product_id": "product", "attempts": [attempt]})
    return payload


def replay(root: Path, payload: dict[str, Any]) -> dict[str, Any]:
    return rebase_inputs(payload, root / MISSION / "ingest.json", str(OLD), root)


@pytest.mark.parametrize("remove", ["inference.json", "processing.json"])
def test_rebase(tmp_path: Path, archive: dict[str, Any], remove: str) -> None:
    (tmp_path / MISSION / remove).unlink()
    manifest = tmp_path / MISSION / "ingest.json"
    original = manifest.read_bytes()
    result = replay(tmp_path, archive)
    assert archive == json.loads(original)
    assert manifest.read_bytes() == original
    assert Path(result["sar_bands"]["VV"]) == tmp_path / "data/raw/VV.tiff"
    ais = tmp_path / MISSION / "ais_filtered.csv"
    assert Path(result["ais_telemetry"]) == ais
    assert result["replay_verified_inputs"]["ais_sha256"] == sha256_file(ais)


def test_ais_provenance(tmp_path: Path, archive: dict[str, Any]) -> None:
    (tmp_path / WATCH).unlink()
    with pytest.raises(ValueError, match="AIS"):
        replay(tmp_path, archive)
    digest = sha256_file(tmp_path / MISSION / "ais_filtered.csv")
    archive["run_provenance"] = {"dataset": {"ais_sha256": digest}}
    assert replay(tmp_path, archive)["replay_verified_inputs"]["ais_sha256"] == digest


@pytest.mark.parametrize(
    "name", ["data/raw/VH.tiff", "data/raw/VV.tiff", "missions/run1/ais_filtered.csv"]
)
def test_changed_file(tmp_path: Path, archive: dict[str, Any], name: str) -> None:
    (tmp_path / name).write_bytes(b"changed")
    with pytest.raises(ValueError, match="SHA-256"):
        replay(tmp_path, archive)


@pytest.mark.parametrize(
    "name",
    [
        r"E:\TritonEye\data\raw\..\raw\VV.tiff",
        r"E:\TritonEyeOther\data\raw\VV.tiff",
        r"E:\TritonEye\data\raw\VV.tiff:stream",
        r"\\server\TritonEye\data\raw\VV.tiff",
        r"data\raw\VV.tiff",
    ],
)
def test_unsafe_path(tmp_path: Path, archive: dict[str, Any], name: str) -> None:
    archive["sar_bands"]["VV"] = name
    with pytest.raises(ValueError, match="path"):
        replay(tmp_path, archive)


def test_conflicting_evidence(tmp_path: Path, archive: dict[str, Any]) -> None:
    path = tmp_path / MISSION / "processing.json"
    data = json.loads(path.read_bytes())
    data["input_sha256"]["VH"] = "a" * 64
    write_json(path, data)
    with pytest.raises(ValueError, match="Contradictory SAR"):
        replay(tmp_path, archive)
    data["sar_product_id"] = "other"
    write_json(path, data)
    with pytest.raises(ValueError, match="product"):
        replay(tmp_path, archive)


def test_duplicate_watch(tmp_path: Path, archive: dict[str, Any]) -> None:
    second = tmp_path / WATCH.parent.parent / "other" / WATCH.name
    second.parent.mkdir()
    second.write_bytes((tmp_path / WATCH).read_bytes())
    with pytest.raises(ValueError, match="Ambiguous"):
        replay(tmp_path, archive)


def test_missing_sar_proof(tmp_path: Path, archive: dict[str, Any]) -> None:
    (tmp_path / MISSION / "processing.json").unlink()
    (tmp_path / MISSION / "inference.json").unlink()
    with pytest.raises(ValueError, match="Missing adjacent SAR"):
        replay(tmp_path, archive)


def test_conflicting_ais_proof(tmp_path: Path, archive: dict[str, Any]) -> None:
    archive["provenance"] = {"dataset": {"ais_sha256": "b" * 64}}
    with pytest.raises(ValueError, match="AIS"):
        replay(tmp_path, archive)


def test_symlink(tmp_path: Path, archive: dict[str, Any]) -> None:
    path = tmp_path / "data/raw/VV.tiff"
    other = tmp_path / "elsewhere"
    path.rename(other)
    try:
        path.symlink_to(other)
    except OSError:
        pytest.skip("Creating symlinks requires local privileges")
    with pytest.raises(ValueError, match="Unsafe"):
        replay(tmp_path, archive)
