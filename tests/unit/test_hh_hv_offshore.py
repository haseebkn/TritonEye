"""Synthetic regression and aggregate checks. No private source files required."""

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from agents import hh_hv_offshore as audit
from agents.artifacts import REPO_ROOT, digest

T = datetime(2025, 1, 1, 9, 57, tzinfo=UTC)
P = (-53.0, 48.0)
XML = b"""<product><imageAnnotation><imageInformation>
<productFirstLineUtcTime>2025-01-01T09:57:00</productFirstLineUtcTime>
<productLastLineUtcTime>2025-01-01T09:57:00.150000</productLastLineUtcTime>
<numberOfLines>101</numberOfLines>
<azimuthTimeInterval>0.0015</azimuthTimeInterval>
</imageInformation></imageAnnotation></product>"""


def fix(offset: int, x: float = -53.0, token: int = 123456789) -> audit.Fix:
    return audit.Fix(token, T + timedelta(seconds=offset), x, P[1])


def test_exact_peak_time() -> None:
    assert audit._clock(XML, 0) == T
    assert audit._clock(XML, 77) == T + timedelta(microseconds=115500)
    assert audit._clock(XML, 100) == T + timedelta(milliseconds=150)
    with pytest.raises(ValueError):
        audit._clock(XML, 101)
    with pytest.raises(ValueError):
        audit._clock(XML.replace(b".150000", b".152000"), 77)


@pytest.mark.parametrize(
    ("obs", "status"),
    [
        ([], "no_local_observation"),
        ([fix(-301), fix(301)], "no_local_observation"),
        ([fix(-1, -40), fix(1, -40)], "no_local_observation"),
        ([fix(-1), fix(0)], "no_bracket"),
        ([fix(-1), fix(1, token=111111111)], "no_bracket"),
        ([fix(-1), fix(1, -52.99)], "no_bracket"),
        ([fix(-1), fix(0, -52.99), fix(1)], "no_bracket"),
        ([fix(-1), fix(1), fix(1, -40)], "no_bracket"),
        ([fix(300), fix(-300)], "needs_review"),
        ([fix(-1), fix(-1), fix(1)], "needs_review"),
        (
            [fix(-1), fix(1), fix(-1, token=222222222), fix(1, token=222222222)],
            "ambiguous",
        ),
    ],
)
def test_only_bracketed_tracks_can_reach_review(
    obs: list[audit.Fix], status: str
) -> None:
    assert audit._screen(T, P, obs)["status"] == status


def test_scan_hash_time_and_position_guards(tmp_path: Path) -> None:
    raw = (
        audit._HEADER
        + b"\n"
        + (
            b"123456789,2025-01-01 09:57:00,-54,48,1\n"
            b"123456789,2025-01-01 09:57:05,-53,48,1\n"
            b"123456789,2025-01-01 09:57:06,-53,nan,1\n"
            b"000000000,2025-01-01 09:57:06,-53,48,1\n"
            b"123456789,2025-01-01 09:57:16,-55,48,1\n"
        )
    )
    path = tmp_path / "ais"
    path.write_bytes(raw)
    start = T + timedelta(microseconds=1)
    end = T + timedelta(seconds=15)
    pin = (len(raw), hashlib.sha256(raw).hexdigest())
    observations, meta = audit._scan(path, start, end, pin)
    assert observations == [fix(5)]
    assert meta["time_window_rows"] == 3
    assert meta["file_rows"] == 5
    assert meta["invalid_time_window_fixes"] == 2
    with pytest.raises(ValueError):
        audit._scan(path, start, start + timedelta(days=1), pin)
    with pytest.raises(ValueError):
        audit._scan(path, start, end, (pin[0], "0" * 64))
    path.write_bytes(raw.replace(b"latitude", b"latitudo"))
    with pytest.raises(ValueError, match="columns"):
        audit._scan(path, start, end, pin)


def test_coverage_failure_is_not_a_negative() -> None:
    evidence = REPO_ROOT / "docs/evidence"
    report = json.loads((evidence / "hh_hv_offshore_20261212.json").read_bytes())
    development = json.loads(
        (evidence / "hh_hv_development_20261212.json").read_bytes()
    )
    assert report["development_run"] == digest(development)
    assert (
        sum(report["candidate_outcomes"].values())
        == report["offshore_candidates"]
        == development["by_regime"]["offshore"]["candidate_count"]
    )
    assert set(report["candidate_outcomes"]) == {
        "no_local_observation",
        "no_time_source",
    }
    assert report["daily_ais"]["regional_fixes"] == 0
    assert report["coincident_daily_ais_files"] == 2
    assert report["daily_ais"]["file_rows"] == 13790395
    assert report["verified_vessels"] == report["verified_negatives"] == 0
    assert report["precision"] is report["recall"] is None
    assert not report["promotion_eligible"]
    assert report["labels_admitted"] == 0
    assert "coordinates" not in json.dumps(report)
