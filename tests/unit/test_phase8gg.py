"""Offline collection boundary, provenance and disclosure tests."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Never

import pytest

from agents import (
    phase8gf,
    phase8gg,
    phase8gg_flights,
    phase8gg_hulls,
    phase8gg_october,
    phase8gg_radar,
)


def _forbidden(*args: Any, **kwargs: Any) -> Never:
    pytest.fail("Unexpected local source access")


def test_public_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phase8gf, "_windows", _forbidden)
    for module in (phase8gg_flights, phase8gg_hulls, phase8gg_october, phase8gg_radar):
        monkeypatch.setattr(module, "screen", _forbidden)
    result = phase8gg.report()
    assert "local" not in result
    phase8gg.verify(result)
    public = result["public"]
    assert public["prior_sha256"] == phase8gf.RESULT
    assert public["reader_status_at_freeze"] == "pending"
    assert not any(
        public[k]
        for k in (
            "regional_scoring",
            "test_access",
            "detector_run",
            "new_split_assignments",
            "new_reference_labels",
            "independent_water_km2",
        )
    )
    public["new_reference_labels"] = 1
    with pytest.raises(ValueError, match="protocol"):
        phase8gg.verify(result)


def test_collection_boundaries() -> None:
    raw = phase8gg.RECEIPT.read_bytes()
    result = json.loads(raw)
    phase8gg.verify(result)
    for key in (
        "mmsi",
        "imo",
        "window_id",
        "reader_code",
        "coordinates",
        "first_row_utc",
        "hull_id",
        "object_id",
    ):
        assert f'"{key}":' not in raw.decode()
    local = result["local"]
    radar = local["radar"]
    assert radar["combined"]["products"] == 78
    assert radar["combined"]["windows_fully_enclosed"] == 2
    assert radar["combined"]["pairs_overlapping_in_time_and_area"] == 0
    assert radar["combined"]["closest_gap_s"] == 603.847668
    assert radar["verified_visibility_masks"] == radar["images_opened"] == 0
    assert local["flights"]["flight_occurrence"] == "unknown"
    assert local["flights"]["flight_logs_obtained"] == 0
    assert local["october"]["october_matching_brackets"] is None
    assert local["october"]["pending_october_brackets"] == 3
    lengths = local["historical_lengths"]
    assert lengths["matching_identities"] == 12
    assert lengths["identities_with_registry_length"] == 5
    assert lengths["matching_motion_identities"] == 0
    assert (
        lengths["verified_assignments"]
        == lengths["independently_measured_lengths"]
        == 0
    )
    local["october"]["october_matching_brackets"] = 0
    with pytest.raises(ValueError, match="search results"):
        phase8gg.verify(result)


def test_changed_source_and_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved = json.loads(phase8gg.RECEIPT.read_bytes())
    monkeypatch.setattr(phase8gg_radar, "SNAPSHOT", "a" * 64)
    with pytest.raises(ValueError, match="protocol"):
        phase8gg.verify(phase8gg.report())
    saved["local"]["radar"]["combined"]["distinct_time_intervals"] = 78
    altered = tmp_path / "altered.json"
    altered.write_text(json.dumps(saved))
    monkeypatch.setattr(phase8gg, "RECEIPT", altered)
    with pytest.raises(ValueError, match="frozen"):
        phase8gg.verify(saved)
