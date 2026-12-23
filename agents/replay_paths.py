"""Relocate archived mission inputs only when their original hashes still match."""

import json
import re
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Any

from agents.artifacts import sha256_file


def _local(path: Path) -> Path:
    # Reject junctions, directory links and file links before reading any bytes.
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Unsafe replay path {path}")
    return path


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object in archived evidence")
    return value


def _read(path: Path) -> dict[str, Any]:
    return _object(json.loads(_local(path).read_bytes()))


def _old_path(value: Any, windows: bool) -> PurePath:
    if not isinstance(value, str):
        raise ValueError("Expected an archived path")
    path = PureWindowsPath(value) if windows else PurePosixPath(value)
    if (
        not path.is_absolute()
        or (windows and not re.fullmatch("[A-Za-z]:", path.drive))
        or len(path.parts) < 2
        or any(
            ":" in part or "\\" in part or part.endswith((".", " "))
            for part in path.parts[1:]
        )
    ):
        raise ValueError(f"Unsafe archived path {value}")
    return path


def _digest(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch("[0-9a-fA-F]{64}", value):
        raise ValueError("Missing or invalid archived SHA-256")
    return value.lower()


def _identifier(value: Any) -> str:
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9][\w.-]*", value):
        raise ValueError("Invalid replay mission or product")
    return value


def rebase_inputs(
    payload: dict[str, Any], manifest_path: Path, old_root: str, root: Path
) -> dict[str, Any]:
    """Verify an explicit checkout move. Never search for replacement input files."""
    root = root.resolve(strict=True)
    mission = _identifier(payload.get("mission_id"))
    product = _identifier(payload.get("sar_product_id"))
    folder = root / "missions" / mission
    if manifest_path.absolute().parent != folder:
        raise ValueError("Replay manifest does not belong to this mission")
    _local(manifest_path.absolute())
    windows = bool(PureWindowsPath(old_root).drive)
    old = _old_path(old_root, windows)
    source_folder = old / "missions" / mission

    def relocate(value: Any, prefix: PurePath) -> Path:
        archived = _old_path(value, windows)
        if not archived.is_relative_to(prefix):
            raise ValueError(f"Unexpected archived input path {value}")
        return _local(root.joinpath(*archived.relative_to(old).parts))

    bands = _object(payload.get("sar_bands"))
    if set(bands) != {"VV", "VH"}:
        raise ValueError("Expected archived VV and VH inputs")
    raw = old / "data" / "raw"
    paths = {band: relocate(value, raw) for band, value in bands.items()}
    ais = relocate(payload.get("ais_telemetry"), source_folder)

    def identity(record: dict[str, Any]) -> None:
        if (
            record.get("mission_id", mission) != mission
            or record.get("sar_product_id") != product
            or record.get("selected_product_id", product) != product
            or record.get("sar_product", payload.get("sar_product"))
            != payload.get("sar_product")
            or record.get("sar_bands", bands) != bands
            or record.get("input_paths", bands) != bands
            or record.get("ais_telemetry", payload["ais_telemetry"])
            != payload["ais_telemetry"]
        ):
            raise ValueError("Contradictory replay mission, product or band paths")

    identity(payload)
    evidence: list[dict[str, Any]] = []
    ais_hashes: set[str] = set()
    inference = folder / "inference.json"
    processing = folder / "processing.json"
    if inference.exists():
        result = _read(inference)
        identity(result)
        if result.get("mission_id") != mission:
            raise ValueError("Missing inference mission")
        evidence.append(_object(result.get("processing")))
    if processing.exists():
        # Historical standalone processing records inherit the enclosing mission ID.
        evidence.append(_read(processing))
    if not evidence:
        raise ValueError("Missing adjacent SAR processing evidence")
    for name in ("run_provenance", "provenance"):
        dataset = _object(_object(payload.get(name, {})).get("dataset", {}))
        if "ais_sha256" in dataset:
            ais_hashes.add(_digest(dataset["ais_sha256"]))

    records = root / "data" / "watch" / "records"
    found = False
    for filename in records.glob(f"*/{product}.json"):
        record = _read(filename)
        attempts = record.get("attempts")
        if record.get("product_id") != product or not isinstance(attempts, list):
            raise ValueError("Invalid watcher record")
        for item in attempts:
            attempt = _object(item)
            execution = attempt.get("execution_dir")
            if not execution:
                continue
            if not isinstance(execution, str):
                raise ValueError("Invalid watcher execution path")
            if type(old)(execution) != source_folder:
                continue
            if (
                found
                or attempt.get("selected_product_id") != product
                or attempt.get("processed_product_id") != product
            ):
                raise ValueError("Ambiguous or contradictory watcher evidence")
            found = True
            ais_hashes.add(_digest(attempt.get("filtered_ais_sha256")))
            if "actual_processing" in attempt:
                evidence.append(_object(attempt["actual_processing"]))
    if len(ais_hashes) != 1 or sha256_file(ais) not in ais_hashes:
        raise ValueError("Missing or mismatched archived AIS SHA-256")
    expected: dict[str, str] = {}
    for source in evidence:
        identity(source)
        hashes = _object(source.get("input_sha256"))
        checked = {k: _digest(v) for k, v in hashes.items()}
        if hashes.keys() != paths.keys() or (expected and checked != expected):
            raise ValueError("Contradictory SAR SHA-256 evidence")
        expected = checked
    for band, path in paths.items():
        if sha256_file(path) != expected[band]:
            raise ValueError(f"Archived {band} SHA-256 mismatch")
    return {
        **payload,
        "ais_telemetry": str(ais),
        "sar_bands": {k: str(v) for k, v in paths.items()},
        "replay_verified_inputs": {
            "source_root": old_root,
            "input_sha256": expected,
            "ais_sha256": ais_hashes.pop(),
        },
    }
