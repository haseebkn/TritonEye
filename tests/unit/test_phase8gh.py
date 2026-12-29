"""Public protocol and private intake boundaries for the 8G-H coordinator."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any, Never

import pytest

from agents import (
    phase8gf,
    phase8gf_ais,
    phase8gg,
    phase8gh,
    phase8gh_flights,
    phase8gh_hulls,
    phase8gh_october,
    phase8gh_references,
)


def _forbidden(*args: Any, **kwargs: Any) -> Never:
    pytest.fail("Unexpected private or live source access")


def test_public_only(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(phase8gf, "_windows", _forbidden)
    monkeypatch.setattr(phase8gf_ais, "_targets", _forbidden)
    for module in (phase8gh_flights, phase8gh_hulls, phase8gh_october):
        monkeypatch.setattr(module, "screen", _forbidden)
    result = phase8gh.report()
    phase8gh.verify(result)
    assert "local" not in result
    p = result["public"]
    assert p["prior_sha256"] == phase8gg.RESULT
    assert p["reader_status_at_freeze"] == "pending"
    assert not any(
        p[k]
        for k in (
            "reinstated_passes",
            "new_reference_labels",
            "new_split_assignments",
            "independent_water_km2",
            "test_access",
            "detector_run",
            "regional_scoring",
        )
    )
    assert not p["reference_protocol"]["track_buffer_allowed"]
    p["new_split_assignments"] = 1
    with pytest.raises(ValueError, match="protocol"):
        phase8gh.verify(result)


def test_limits_and_redaction() -> None:
    raw = phase8gh.RECEIPT.read_bytes()
    for k in (
        "coordinates",
        "first_row_utc",
        "window_id",
        "mmsi",
        "imo",
        "reader_code",
        "token",
        "registration_number",
        "hull_id",
        "flight",
    ):
        assert f'"{k}":' not in raw.decode()
    r = json.loads(raw)
    phase8gh.verify(r)
    local = r["local"]
    assert local["scope"] == dict(
        reference_windows=12,
        motion_intervals=6,
        distinct_radio_identities=5,
        intervals_overlapping_existing_windows=0,
    )
    assert local["flights"]["flight_occurrence"] == "unknown"
    assert local["flights"]["visibility_masks_received"] == 0
    assert local["october"]["october_matching_brackets"] is None
    assert local["october"]["pending_october_brackets"] == 3
    itu = local["station_amendments"]
    assert itu["combined"]["matching_tokens"] == 45
    assert itu["combined"]["matching_motion_tokens"] == 2
    assert itu["verified_assignments"] == itu["independently_measured_lengths"] == 0
    itu["verified_assignments"] = 2
    with pytest.raises(ValueError, match="search results"):
        phase8gh.verify(r)


def test_changed_commitments(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    result = phase8gh.report()
    monkeypatch.setattr(phase8gh_references, "ROSTER", "a" * 64)
    with pytest.raises(ValueError, match="protocol"):
        phase8gh.verify(phase8gh.report())
    altered = tmp_path / "altered.json"
    altered.write_text(json.dumps(result))
    monkeypatch.setattr(phase8gh, "RECEIPT", altered)
    with pytest.raises(ValueError, match="frozen"):
        phase8gh.verify(result)


def test_roster_not_just_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from datetime import UTC, datetime, timedelta

    stamp = datetime(2026, 9, 1, tzinfo=UTC)
    rows = [
        dict(
            token="synthetic",
            start=stamp + timedelta(minutes=i),
            end=stamp + timedelta(minutes=i, seconds=20),
        )
        for i in range(6)
    ]
    monkeypatch.setattr(phase8gf_ais, "_targets", lambda: (set(), rows))
    with pytest.raises(ValueError, match="intervals"):
        phase8gh_references.cases()


@pytest.mark.parametrize(
    "flags",
    [
        ["--references", "private.json"],
        ["--sha256", "abcdef"],
        ["--uncertainty-us", "0"],
        ["--local", "--references", "private.json", "--sha256", "abcdef"],
        ["--verify", "--references", "private.json", "--sha256", "abcdef"],
    ],
)
def test_forbid_mixed_operations(
    flags: list[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(phase8gh, "references", _forbidden)
    monkeypatch.setattr(phase8gh, "report", _forbidden)
    monkeypatch.setattr(sys, "argv", ["phase8gh", *flags])
    with pytest.raises(SystemExit) as exc:
        phase8gh.main()
    assert exc.value.code == 2


def test_private_errors_hide_details(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    def fail(*args: Any) -> Never:
        raise ValueError("sensitive sample")

    monkeypatch.setattr(phase8gh, "references", fail)
    monkeypatch.setattr(
        sys, "argv", ["phase8gh", "--references", "secret.json", "--sha256", "digest"]
    )
    with pytest.raises(SystemExit):
        phase8gh.main()
    captured = capsys.readouterr()
    assert "Reference check failed" in captured.err
    assert not captured.out
    assert "sensitive sample" not in captured.err and "secret.json" not in captured.err
