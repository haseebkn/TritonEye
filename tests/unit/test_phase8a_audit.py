"""Regression tests for the Phase 8A pack leak audit (synthetic packs only)."""

import hashlib
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase8a_audit as audit

Row = dict[str, Any]

ENTRY = dict(
    acquisition_group="S1A_012930_014720",
    vessel_group="Neil Armstrong",
    voyage="AR7-02",
    candidate=dict(
        product_name="S1A_IW_GRDH_1SDH_20160906T093253_20160906T093318_012930_014720_ABCD",
        product_id="0f1e2d3c-0000-1111-2222-333344445555",
        midpoint_utc="2016-09-06T09:33:05Z",
    ),
    source=dict(doi="10.7284/602820", license="CC0"),
)


def _chunk(kind: bytes, data: bytes) -> bytes:
    return (
        struct.pack(">I", len(data))
        + kind
        + data
        + struct.pack(">I", zlib.crc32(kind + data))
    )


def _png(extra: bytes = b"", text: bytes | None = None) -> bytes:
    raw = b"".join(b"\x00" + bytes([i % 256] * 4) for i in range(4)) + extra
    body = _chunk(b"IHDR", struct.pack(">2I5B", 4, 4, 8, 0, 0, 0, 0))
    if text is not None:
        body += _chunk(b"tEXt", text)
    body += _chunk(b"IDAT", zlib.compress(raw)) + _chunk(b"IEND", b"")
    return b"\x89PNG\r\n\x1a\n" + body


def _build(
    pack: Path,
    review: str = "Inspect each anonymous image in isolation.\n",
    **kw: Any,
) -> Row:
    pack.mkdir()
    rng = np.random.default_rng(0)
    for i in (1, 2):
        np.save(pack / f"A{i:02d}.npy", rng.normal(-20, 3, (2, 512, 512)).astype("<f4"))
    (pack / "A01.png").write_bytes(kw.get("png1", _png()))
    (pack / "A02.png").write_bytes(kw.get("png2", _png(b"\x01")))
    (pack / "REVIEW.md").write_text(review, encoding="utf-8")
    names = ["A01.npy", "A01.png", "A02.npy", "A02.png", "REVIEW.md"]
    manifest = dict(
        bands=["HH", "HV"],
        ids=["A01", "A02"],
        nodata=-60,
        preview_range_db=[-32, 8],
        schema="blind_sar_pack.v1",
        sha256={n: hashlib.sha256((pack / n).read_bytes()).hexdigest() for n in names},
        shape_chw=[2, 512, 512],
        support_xyxy_half_open=[30, 30, 482, 482],
        units="sigma0_db",
    )
    manifest.update(kw.get("manifest", {}))
    (pack / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return manifest


@pytest.fixture
def terms() -> list[str]:
    return audit.forbidden_terms([ENTRY])


def _year_png() -> bytes:
    """A valid preview whose SHA-256 happens to contain a forbidden year."""
    for k in range(200_000):
        data = _png(k.to_bytes(4, "big"))
        digest = hashlib.sha256(data).hexdigest()
        if any(y in digest for y in audit.YEARS):
            return data
    raise AssertionError("no digest with a year found")


def test_forbidden_terms_cover_roster_metadata(terms: list[str]) -> None:
    for t in (
        "S1A_012930_014720",
        "S1A_012930",
        "012930",
        "Neil Armstrong",
        "AR7-02",
        "2016-09-06",
        "20160906",
        "10.7284/602820",
        "2016",
        "S1B",
    ):
        assert t in terms


def test_clean_pack_passes_even_when_a_verified_digest_contains_a_year(
    tmp_path: Path, terms: list[str]
) -> None:
    manifest = _build(tmp_path / "p", png1=_year_png())
    assert any(y in manifest["sha256"]["A01.png"] for y in audit.YEARS)
    findings, verified = audit.audit_pack(tmp_path / "p", terms)
    assert findings == [] and verified == 5


def test_leak_in_an_ordinary_manifest_field_is_detected(
    tmp_path: Path, terms: list[str]
) -> None:
    _build(tmp_path / "p", manifest=dict(units="sigma0_db 2016-09-06"))
    findings, verified = audit.audit_pack(tmp_path / "p", terms)
    assert verified == 5
    assert "metadata leak '2016-09-06'" in findings


def test_extra_manifest_field_is_flagged_and_searched(
    tmp_path: Path, terms: list[str]
) -> None:
    _build(tmp_path / "p", manifest=dict(voyage="ar7-02"))
    findings, _ = audit.audit_pack(tmp_path / "p", terms)
    assert any("unexpected manifest keys" in f for f in findings)
    assert "metadata leak 'AR7-02'" in findings


def test_hex_string_outside_the_sha256_map_is_not_exempt(
    tmp_path: Path, terms: list[str]
) -> None:
    disguised = ("0" * 30 + "2016" + "0" * 30)[:64]
    _build(tmp_path / "p", manifest=dict(schema=disguised))
    findings, _ = audit.audit_pack(tmp_path / "p", terms)
    assert "metadata leak '2016'" in findings


def test_mismatched_digest_is_not_exempt(tmp_path: Path, terms: list[str]) -> None:
    p = tmp_path / "p"
    manifest = _build(p)
    manifest["sha256"]["A02.png"] = ("ab" * 14 + "012930" + "cd" * 16)[:64]
    (p / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    findings, verified = audit.audit_pack(p, terms)
    assert verified == 4
    assert "sha256 entry A02.png does not verify" in findings
    assert "metadata leak '012930'" in findings


def test_digest_for_a_file_absent_from_the_pack_is_not_exempt(
    tmp_path: Path, terms: list[str]
) -> None:
    p = tmp_path / "p"
    manifest = _build(p)
    manifest["sha256"]["S1A_012930.npy"] = hashlib.sha256(b"x").hexdigest()
    (p / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    findings, _ = audit.audit_pack(p, terms)
    assert "manifest sha256 map does not list every pack file" in findings
    assert "metadata leak 'S1A_012930'" in findings


def test_review_text_and_file_names_are_searched(
    tmp_path: Path, terms: list[str]
) -> None:
    p = tmp_path / "p"
    _build(p, review="These passes came from the NEIL ARMSTRONG at lat 47.\n")
    (p / "S1B_notes.txt").write_text("", encoding="utf-8")
    findings, _ = audit.audit_pack(p, terms)
    assert "metadata leak 'Neil Armstrong'" in findings
    assert "metadata leak 'lat'" in findings
    assert "metadata leak 'S1B'" in findings
    assert "unexpected file S1B_notes.txt" in findings


def test_generic_words_match_whole_words_only(tmp_path: Path, terms: list[str]) -> None:
    _build(tmp_path / "p", review="Work in isolation; translate nothing.\n")
    findings, _ = audit.audit_pack(tmp_path / "p", terms)
    assert findings == []


def test_png_text_chunk_and_changed_npy_are_flagged(
    tmp_path: Path, terms: list[str]
) -> None:
    p = tmp_path / "p"
    _build(p, png2=_png(text=b"Comment\x00S1A_012930_014720"))
    np.save(p / "A01.npy", np.zeros((2, 512, 512)))  # float64: header changes
    findings, _ = audit.audit_pack(p, terms)
    assert any(f.startswith("A02.png: unexpected PNG chunks") for f in findings)
    assert "A01.npy: unexpected NPY header" in findings
    assert "sha256 entry A01.npy does not verify" in findings
