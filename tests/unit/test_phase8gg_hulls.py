"""Private identities and inferred dimensions cannot enter the aggregate."""

import hashlib
import io
import json
from datetime import date
from pathlib import Path

import pytest

from agents import phase8gg_hulls as hulls

HEADER = "mmsi,year,length_m_inferred,length_m_gfw,length_m_registry,registries_listed"


def compare(raw: str) -> dict[str, int]:
    return hulls._compare(
        io.StringIO(HEADER + "\n" + raw), HEADER.split(","), {"id1", "id2"}, {"id2"}
    )


def test_match_is_exact_and_only_registry_column_counts() -> None:
    result = compare(
        "id1,2012,20,90,80,A\nid1,2013,21,90,81,B\nid2,2024,1,1,,C\nid22,2024,1,1,88,D\n"
    )
    assert result["matching_rows"] == 3
    assert result["matching_identities"] == 2
    assert result["identities_with_registry_length"] == 1
    assert result["multiple_registry_lengths"] == 1
    assert result["matching_motion_identities"] == 1
    assert result["motion_identities_with_registry_length"] == 0
    assert "id1" not in str(result) and "id2" not in str(result)


@pytest.mark.parametrize("invalid", ["-1", "0", "NaN", "inf", ""])
def test_unknown_length(invalid: str) -> None:
    assert (
        compare(f"id2,2012,90,90,{invalid},A\n")["identities_with_registry_length"] == 0
    )


@pytest.mark.parametrize(
    "bad", ["", "id1,2024", "id1,2026,1,1,1,A", "id2,unknown,1,1,1,A"]
)
def test_invalid_coverage(bad: str) -> None:
    with pytest.raises(ValueError):
        compare(bad)


def test_checksum_before_parsing(tmp_path: Path) -> None:
    (tmp_path / "14982712.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Changed registry archive"):
        hulls.screen(tmp_path)


def test_missing_registry_or_conflicting_columns() -> None:
    result = compare('id2,2024,1,1,70,[]\nid1,2024,55,55,40,"A,B"\n')
    assert result["identities_with_registry_length"] == 2
    assert result["identities_with_named_registry_and_length"] == 1
    assert result["motion_identities_with_registry_length"] == 1
    with pytest.raises(ValueError, match="Changed registry schema"):
        hulls._compare(
            io.StringIO(HEADER + "\n"), HEADER.split(",")[::-1], set(), set()
        )


def test_replay_keeps_confirmations_zero_and_rejects_corruption(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = (HEADER + "\nid2,2024,20,20,20,A\n").encode()
    record = {
        "metadata": {"doi": hulls.DOI, "license": {"id": hulls.LICENCE}},
        "files": [
            {
                "key": hulls.NAME,
                "size": len(body),
                "checksum": "md5:"
                + hashlib.md5(body, usedforsecurity=False).hexdigest(),
            }
        ],
    }
    schema = [{"name": k} for k in HEADER.split(",")]
    files = {
        hulls.NAME: body,
        "14982712.json": json.dumps(record).encode(),
        "schema.json": json.dumps(schema).encode(),
    }
    for key, raw in files.items():
        (tmp_path / key).write_bytes(raw)
        monkeypatch.setitem(hulls.FILES, key, hashlib.sha256(raw).hexdigest())
    lead = {"token": "id2", "start": date(2026, 10, 1)}
    monkeypatch.setattr(hulls, "_targets", lambda: ({"id2"}, [lead]))
    report = hulls.screen(tmp_path)
    assert report["motion_identities_with_registry_length"] == 1
    assert report["verified_assignments"] == 0
    assert report["independently_measured_lengths"] == report["labels_admitted"] == 0
    assert "id2" not in json.dumps(report)
    lead["start"] = date(2024, 10, 1)
    with pytest.raises(ValueError, match="historical overlap"):
        hulls.screen(tmp_path)
    (tmp_path / hulls.NAME).write_bytes(body.replace(b"20,", b"12,"))
    with pytest.raises(ValueError, match="Changed registry archive"):
        hulls.screen(tmp_path)
