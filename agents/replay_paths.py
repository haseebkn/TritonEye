"""Relocate archived mission inputs only when their original evidence still matches.

Radar and AIS hashes are required. Acquisition time and calibration tables are
checked against every record in the mission folder. Any record can contradict them,
but only the mission's own processing records can verify them. Older missions recorded
less, so they stay usable but are labelled ``historically_unverifiable``. A replay
never fills in a missing time or presents a table's current hash as original evidence.
"""

import json
import re
from collections.abc import Iterable, Iterator, Mapping
from datetime import datetime
from pathlib import Path, PurePath, PurePosixPath, PureWindowsPath
from typing import Any

from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import sha256_file
from agents.calibration import find_calibration_xml

VERIFIED = "verified"
PARTIAL = "partially_verified"
UNVERIFIABLE = "historically_unverifiable"
PRODUCT_KEYS = ("sar_product_id", "selected_product_id", "processed_product_id")


def _local(path: Path) -> Path:
    # Reject junctions, directory links and file links before reading any bytes.
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError(f"Unsafe replay path {path}")
    return path


def _object(value: Any) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ValueError("Expected a JSON object in archived evidence")
    return value


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    # JSON parsers silently keep the last value, which would hide the first.
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Repeated key in archived evidence")
    return result


def _read(path: Path) -> dict[str, Any]:
    return _object(json.loads(_local(path).read_bytes(), object_pairs_hook=_unique))


def _statements(value: Any) -> Iterator[dict[str, Any]]:
    """Yield every object in a record, however deeply a stage nested it."""
    if isinstance(value, dict):
        yield value
        value = list(value.values())
    if isinstance(value, list):
        for item in value:
            yield from _statements(item)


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


def _instant(value: Any) -> datetime:
    """Parse one recorded acquisition time, which must state its UTC offset."""
    parsed = parse_utc(value)
    # datetime holds microseconds. Refuse finer digits instead of dropping them.
    if parsed is None or re.search(r"[.,]\d{6}0*[1-9]", value):
        raise ValueError("Unusable archived acquisition time")
    return parsed


def _times(records: Iterable[dict[str, Any]]) -> set[datetime]:
    """Collect acquisition times. Execution and download times are not used."""
    found = set()
    for record in records:
        for value in (
            record.get("acquisition_time"),
            _object(record.get("acquisition") or {}).get("acquired"),
            _object(record.get("catalogue_content_date") or {}).get("Start"),
            _object(record.get("ContentDate") or {}).get("Start"),
        ):
            if value is not None:
                found.add(_instant(value))
    return found


def _tables(records: Iterable[dict[str, Any]]) -> dict[str, str]:
    """Reconcile the calibration digests recorded for each band."""
    found: dict[str, str] = {}
    for record in records:
        tables = record.get("calibration_sha256")
        if tables is None:
            continue
        if not isinstance(tables, dict) or not tables.keys() <= {"VV", "VH"}:
            raise ValueError("Invalid archived calibration evidence")
        for band, value in tables.items():
            # A null digest states that no table was found. It proves nothing.
            if value is not None and found.setdefault(band, _digest(value)) != _digest(
                value
            ):
                raise ValueError(f"Contradictory {band} calibration SHA-256 evidence")
    return found


def calibration_digests(paths: Mapping[str, str | Path]) -> dict[str, str | None]:
    """Hash the tables that inference would load, without following redirects."""
    result: dict[str, str | None] = {}
    for band, path in paths.items():
        found = find_calibration_xml(str(path))
        result[band] = sha256_file(_local(Path(found))) if found else None
    return result


def check_calibration(verified: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse tables that changed since this replay was verified."""
    current = verified.get("calibration_current_sha256")
    if current is not None and calibration_digests(payload["sar_bands"]) != current:
        raise ValueError("Calibration tables changed after replay verification")


def check_times(verified: dict[str, Any], payload: dict[str, Any]) -> None:
    """Refuse any acquisition time that differs from the verified one."""
    expected = verified.get("acquisition_time")
    if expected and _times(_statements(payload)) - {_instant(expected)}:
        raise ValueError("A stage reported another acquisition time than verified")


def check_inference(verified: dict[str, Any], payload: dict[str, Any]) -> None:
    """Compare what inference says it read with what this replay verified."""
    processing = _object(payload.get("processing") or {})
    if processing.get("input_sha256") != verified.get("input_sha256"):
        raise ValueError("Verified radar input changed before inference")
    if verified.get("acquisition_time") is not None:
        used = processing.get("acquisition_time")
        if used is None or _instant(used) != _instant(verified["acquisition_time"]):
            raise ValueError("Inference did not use the verified acquisition time")
    check_calibration(verified, payload)
    current = verified.get("calibration_current_sha256")
    tables = processing.get("calibration_sha256")
    # Detectors that apply no calibration record no digests. That is acceptable
    # only while the original mission recorded none either.
    if (
        current is not None
        and tables != current
        and (tables is not None or verified.get("calibration_verified_bands"))
    ):
        raise ValueError("Inference did not use the verified calibration tables")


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
    # What this mission itself says it processed. Only this can verify anything.
    evidence: list[dict[str, Any]] = []
    # Every stage repeats the mission facts. Each repetition must agree.
    adjacent = [
        _read(path)
        for path in sorted(folder.iterdir())
        if path.suffix.lower() in {".json", ".geojson"}
    ]
    for record in adjacent:
        identity({"sar_product_id": product, **record})
    own_records = [payload, *adjacent]
    records = list(own_records)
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

    watched = root / "data" / "watch" / "records"
    found = False
    for filename in watched.glob(f"*/{product}.json"):
        record = _read(filename)
        attempts = record.pop("attempts", None)
        records.append(record)
        if record.get("product_id") != product or not isinstance(attempts, list):
            raise ValueError("Invalid watcher record")
        for item in attempts:
            attempt = _object(item)
            # Another run of this product can contradict this one, not verify it.
            if attempt.get("processed_product_id") == product:
                records.append(attempt)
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
            # Only this attempt shares the mission's original paths and AIS
            # snapshot. Other attempts may have run in a different checkout.
            own_records.append(attempt)
            ais_hashes.add(_digest(attempt.get("filtered_ais_sha256")))
            if "actual_processing" in attempt:
                evidence.append(_object(attempt["actual_processing"]))
    for statement in _statements(own_records):
        facts = {k: v for k, v in statement.items() if v is not None}
        identity({"sar_product_id": product, **facts})
    statements = list(_statements(records))
    if any(s.get(k) not in (None, product) for s in statements for k in PRODUCT_KEYS):
        raise ValueError("Contradictory replay mission, product or band paths")
    processed = _times(evidence)
    times = processed | _times(statements)
    if len(times) > 1:
        raise ValueError("Contradictory archived acquisition times")
    timed = bool(processed) and payload.get("acquisition_time") is not None
    if len(ais_hashes) != 1 or sha256_file(ais) not in ais_hashes:
        raise ValueError("Missing or mismatched archived AIS SHA-256")
    repeated = {
        _digest(value)
        for statement in _statements(own_records)
        for key in ("ais_sha256", "filtered_ais_sha256")
        if (value := statement.get(key)) is not None
    }
    if not repeated <= ais_hashes:
        raise ValueError("Contradictory archived AIS SHA-256 evidence")
    expected: dict[str, str] = {}
    for source in evidence:
        identity(source)
        hashes = _object(source.get("input_sha256"))
        checked = {k: _digest(v) for k, v in hashes.items()}
        if hashes.keys() != paths.keys() or (expected and checked != expected):
            raise ValueError("Contradictory SAR SHA-256 evidence")
        expected = checked
    for statement in statements:
        stated = statement.get("input_sha256")
        if (
            stated is not None
            and {k: _digest(v) for k, v in _object(stated).items()} != expected
        ):
            raise ValueError("Contradictory SAR SHA-256 evidence")
    for band, path in paths.items():
        if sha256_file(path) != expected[band]:
            raise ValueError(f"Archived {band} SHA-256 mismatch")
    current = calibration_digests(paths)
    for band, value in _tables([*evidence, *statements]).items():
        if current[band] is None:
            raise ValueError(f"Missing {band} calibration table")
        if current[band] != value:
            raise ValueError(f"Archived {band} calibration SHA-256 mismatch")
    recorded = _tables(evidence)
    return {
        **payload,
        "ais_telemetry": str(ais),
        "sar_bands": {k: str(v) for k, v in paths.items()},
        "replay_verified_inputs": {
            "source_root": old_root,
            "input_sha256": expected,
            "ais_sha256": ais_hashes.pop(),
            "acquisition_time": utc_string(times.pop()) if timed else None,
            "acquisition_time_status": VERIFIED if timed else UNVERIFIABLE,
            "calibration_status": (
                VERIFIED
                if recorded.keys() == paths.keys()
                else PARTIAL if recorded else UNVERIFIABLE
            ),
            "calibration_verified_bands": sorted(recorded),
            # Used only to notice later changes. Not original evidence for a band
            # that calibration_verified_bands does not list.
            "calibration_current_sha256": current,
        },
    }
