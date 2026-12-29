"""Public replay and a hash-bound, synthetic coordinator submission."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Never

import pytest
from shapely import STRtree

from agents import phase8gf as study
from agents import phase8gf_ais as ais
from agents import phase8gf_intake as intake
from agents import phase8gf_survey as survey

Row = dict[str, Any]


def forbidden(*args: Any, **kwargs: Any) -> Never:
    pytest.fail("Unexpected private access")


def test_public_verification(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(study, "_windows", forbidden)
    monkeypatch.setattr(ais, "screen", forbidden)
    result = study.report()
    study.verify(result)
    assert "local" not in result
    public = result["public"]
    assert public["reader_status_at_freeze"] == "pending"
    assert not any(
        public[k]
        for k in (
            "new_reference_labels",
            "new_split_assignments",
            "test_access",
            "independent_water_km2",
            "detector_run",
            "regional_scoring",
        )
    )
    saved = json.loads(study.RECEIPT.read_bytes())
    study.verify(saved)
    evidence = saved["local"]
    assert evidence["ais"]["total"]["rows"] == 69980522
    assert evidence["ais"]["comparisons"]["matching_identities"] == 5
    assert evidence["ais"]["nafo"]["matching_rows"] == 0
    assert evidence["nasa"]["combined"]["windows_with_overlapping_intervals"] == 0
    assert evidence["survey"]["candidate_water_km2"] == 0
    evidence["ais"]["verified_assignments"] = 1
    with pytest.raises(ValueError, match="Changed evidence"):
        study.verify(saved)


def test_modified_receipt(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    receipt = json.loads(study.RECEIPT.read_bytes())
    receipt["local"]["survey"]["usable_masks"] = 1
    path = tmp_path / "altered.json"
    path.write_text(json.dumps(receipt))
    monkeypatch.setattr(study, "RECEIPT", path)
    with pytest.raises(ValueError, match="frozen"):
        study.verify(study.report())


@pytest.fixture
def submission(tmp_path: Path) -> tuple[Row, Path]:
    sample = b"synthetic records"
    key = hashlib.sha256(sample).hexdigest()
    source = tmp_path / "files" / key
    source.parent.mkdir()
    source.write_bytes(sample)
    dates = dict(
        hull_id="mock",
        source_sha256=key,
        valid_from_utc="2026-02-01T00:00:00Z",
        valid_to_utc="2026-02-03T00:00:00Z",
    )
    return (
        dict(
            schema=intake.SCHEMA,
            surveys=[],
            sources={
                key: dict(
                    source="synthetic only",
                    licence="test",
                    lineage_verified=True,
                    research_use_verified=True,
                )
            },
            assignments=[dict(dates, mmsi="999999999")],
            lengths=[
                dict(
                    dates,
                    length=16,
                    unit="m",
                    definition="length_overall",
                    independently_measured=True,
                )
            ],
            observations=[
                dict(
                    mmsi="999999999",
                    cohort="labrador",
                    window="private",
                    row=3,
                    uncertainty_us=1000,
                    source_sha256=key,
                )
            ],
        ),
        source,
    )


def _load(doc: Row, source: Path) -> Row:
    path = source.parent.parent / "private.json"
    raw = json.dumps(doc).encode()
    path.write_bytes(raw)
    return intake.load(path, hashlib.sha256(raw).hexdigest())


def test_bundle_bound_to_sources(submission: tuple[Row, Path]) -> None:
    doc, source = submission
    assert _load(doc, source) == doc
    with pytest.raises(ValueError, match="digest"):
        intake.load(source.parent.parent / "private.json", "0" * 64)
    source.write_bytes(b"other data")
    with pytest.raises(ValueError, match="source bytes"):
        _load(doc, source)


def test_source_checks(submission: tuple[Row, Path]) -> None:
    doc, source = submission
    meta = doc["sources"][source.name]
    meta["licence"] = "unknown"
    with pytest.raises(ValueError, match="licence"):
        _load(doc, source)
    meta["licence"] = "test"
    doc["surveys"] = [
        dict(source_sha256=source.name, source="unrelated", licence="test")
    ]
    with pytest.raises(ValueError, match="documentation"):
        _load(doc, source)
    doc["surveys"] = []
    doc["observations"][0]["source_sha256"] = "a" * 64
    with pytest.raises(ValueError, match="commitment"):
        _load(doc, source)


def test_intake_derives_clock_and_only_reports_counts(
    submission: tuple[Row, Path], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(survey, "screen", lambda *a: dict(candidate_water_km2=0))
    doc = _load(*submission)
    row: Row = dict(
        id="private",
        cohort="labrador",
        product_first_row_utc="2026-02-02T23:59:59Z",
        line_interval_s="0.0015",
        evaluation_xywh=[500, 500, 512, 512],
    )
    result = intake.screen([row], STRtree([]), doc)
    assert result["candidate_length_observations"] == 1
    assert result["verified_lengths"] == result["labels_admitted"] == 0
    assert all(s not in json.dumps(result) for s in ("private", "999999999", "mock"))
    doc["observations"][0]["row"] = 511
    # The native clock has crossed midnight and the assignment has expired.
    assert intake.screen([row], STRtree([]), doc)["candidate_length_observations"] == 0
    doc["observations"][0]["row"] = 512
    with pytest.raises(ValueError, match="row"):
        intake.screen([row], STRtree([]), doc)
    doc["observations"][0]["row"] = 3
    doc["observations"] *= 2
    with pytest.raises(ValueError, match="repeated"):
        intake.screen([row], STRtree([]), doc)
