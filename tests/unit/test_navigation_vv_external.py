"""Test external metadata integrity without any real vessel record."""

import csv
import hashlib
import io
import json
from pathlib import Path

import pytest

from agents import navigation_vv_external as ext
from agents.artifacts import digest

_BOX = "POLYGON ((-71 34, -69 34, -69 36, -71 36, -71 34))"
_AREA = {
    "type": "Polygon",
    "coordinates": [[[-54, 47], [-53, 47], [-53, 48], [-54, 48], [-54, 47]]],
}
_SAMPLE = {
    "loc_id": "lat03500000lon-7000000",
    "time_id": "time20240102",
    "timestamp_s1": "1704067200",
    "vessel_imo": "IMO0000000",
    "vessel_mmsi": "123456789.0",
    "vessel_type": "32.0",
    "vessel_name": "Synthetic, vessel",
    "vessel_length": "28.0",
    "vessel_width": "7",
    "vessel_draft": "",
    "vessel_cargo": "",
    "vessel_longitude": "-70",
    "vessel_latitude": "35",
    "geometry": _BOX,
    "vessel_x": "45",
    "vessel_y": "124",
    "file_name": "lat03500000lon-7000000__time20240102",
}


def _csv(*rows: dict[str, str]) -> bytes:
    out = io.StringIO()
    writer = csv.DictWriter(out, fieldnames=ext._HEADER)
    writer.writeheader()
    writer.writerows(rows)
    return out.getvalue().encode()


@pytest.fixture
def source(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    data = _csv(_SAMPLE)
    monkeypatch.setattr(ext, "OUTPUT", tmp_path / "external")
    monkeypatch.setattr(ext, "_SHA", hashlib.sha256(data).hexdigest())
    monkeypatch.setattr(ext, "_SIZE", len(data))
    monkeypatch.setattr(ext, "_COUNT", 1)
    path = tmp_path / "original.csv"
    path.write_bytes(data)
    return path


def test_only_external_counts_and_discrepancies(source: Path) -> None:
    public, private = ext._profile(source.read_bytes(), _AREA)
    assert public["private_evidence_sha256"] == digest(private)
    assert (
        public["valid_centered_rectangles"]
        == public["pixel_indices_in_declared_bounds"]
        == 1
    )
    assert public["exceptions"]["date_differs_from_unix_utc"] == 1
    assert public["date_code_minus_utc_days"] == {"1": 1}
    assert public["exceptions"]["imo_zero_sentinel"] == 1
    assert public["exceptions"]["missing_draft"] == 1
    assert public["exceptions"]["missing_cargo"] == 1
    assert not any(
        public[k]
        for k in (
            "identity_verified",
            "images_read",
            "split_assigned",
            "training_approved",
            "evaluation_approved",
            "labels_admitted",
            "nl_pooled",
            "georeferencing_verified",
            "band_order_verified",
        )
    )
    for key in (
        "vessel_mmsi",
        "vessel_imo",
        "vessel_name",
        "file_name",
        "timestamp_s1",
        "time_id",
        "loc_id",
        "geometry",
    ):
        assert _SAMPLE[key] not in json.dumps(public)


@pytest.mark.parametrize(
    "field,value",
    [
        ("vessel_x", "264"),
        ("vessel_y", "-1"),
        ("vessel_width", "nan"),
        ("timestamp_s1", "0"),
        ("vessel_latitude", "35.001"),
        ("vessel_longitude", "-65"),
        ("file_name", "unmatched"),
        ("geometry", "POLYGON ((-71 34, -69 36, -71 36, -69 34, -71 34))"),
        ("geometry", "POLYGON ((-71 34, -69 34, -69 36, -71 36))"),
        ("geometry", "POINT (-70 35)"),
    ],
)
def test_malformed_metadata_aborts(source: Path, field: str, value: str) -> None:
    with pytest.raises(ValueError):
        ext._profile(_csv({**_SAMPLE, field: value}), _AREA)


def test_wrong_header_or_duplicate_sample(source: Path) -> None:
    for raw in (
        source.read_bytes().replace(b"loc_id", b"other_id"),
        _csv(_SAMPLE, _SAMPLE),
    ):
        with pytest.raises(ValueError):
            ext._profile(raw, _AREA)


def test_transitive_shared_keys_keep_distinct_namespaces() -> None:
    stats, components = ext._dependence(
        [("A", "a"), ("A", "b"), ("B", "b"), ("b", "C")]
    )
    assert components == [[1, 2, 3], [4]]
    assert stats["largest_component_rows"] == 3
    assert stats["mmsi_tokens"]["distinct"] == 3
    assert stats["unix_timestamps"]["repeated"] == 1


def test_replay_never_repairs_or_publishes_corrupt_metadata(source: Path) -> None:
    assert ext.main(["--import-csv", str(source)]) == 0
    assert ext.main([]) == 0
    (receipt,) = ext.OUTPUT.glob("runs/*/public_summary.json")
    assert ext.main(["--verify", str(receipt)]) == 0
    local = ext.OUTPUT / "ship_labels_metadata.csv"
    assert local.read_bytes() == source.read_bytes()
    source.write_bytes(source.read_bytes().replace(b"124", b"125"))
    assert ext.main(["--import-csv", str(source)]) == 1
    assert ext.main(["--verify", str(receipt)]) == 0
    receipt.with_name("private.json").write_bytes(b"{}")
    assert ext.main(["--verify", str(receipt)]) == 1
    assert ext.main([]) == 1
    assert receipt.with_name("private.json").read_bytes() == b"{}"
