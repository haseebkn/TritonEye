"""Synthetic tests for the regional bracket screen. No live archive access."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase8gb_ais as ais

MID = datetime(2026, 9, 1, 12, tzinfo=UTC)
REGION = box(-54, 47, -52, 49)
HEADER = "mmsi,lat,lon,timestamp,speed_knots,course_deg,message_type\n"


def _fix(
    offset: int,
    lon: float = -53.0,
    identity: int = 123456789,
    speed: float = 2.0,
) -> str:
    when = (MID + timedelta(seconds=offset)).isoformat()
    return f"{identity},48,{lon},{when},{speed},90,StandardClassBPositionReport\n"


def _slice(number: int = 1) -> dict[str, Any]:
    return {
        "Id": f"synthetic-slice-{number}",
        "Name": (
            "S1A_IW_GRDH_1SDH_20260901T115950_20260901T120010_"
            f"00000{number}_ABCDEF_0000.SAFE"
        ),
        "ContentDate": {
            "Start": (MID - timedelta(seconds=10)).isoformat(),
            "End": (MID + timedelta(seconds=10)).isoformat(),
        },
        "GeoFootprint": mapping(box(-53.001, 47.99, -52.98, 48.01)),
    }


@pytest.fixture
def daily(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    monkeypatch.setattr(ais, "ARCHIVE", tmp_path)
    return tmp_path / "ais_stream_2026-09-01.csv"


def test_motion_before_clipping_and_slow_competitors(daily: Path) -> None:
    daily.write_text(
        HEADER
        + _fix(-120, -53.002)
        + _fix(120, -52.998)
        + _fix(-10, -52.999, 234567890, 0)
        + _fix(10, -52.999, 234567890, 0)
        + _fix(-2, -52.981, 345678901, 102.3)
        + _fix(2, -52.981, 345678901, 102.3),
        encoding="utf-8",
    )
    summary, private = ais.screen([_slice(), _slice(2)], REGION)
    assert summary["bracketed_supports"] == 6
    assert summary["identities_in_multiple_groups"] == 3
    assert summary["supports_with_competitor_1km"] == 4
    assert summary["both_endpoints_at_least_1kn"] == 2
    assert summary["displacement_at_least_1kn"] == 2
    assert summary["spanning_whole_slice"] == 4
    assert summary["class_b_on_either_endpoint"] == 6
    assert summary["small_vessel_confirmations"] == 0
    assert summary["archive"]["reports_with_positive_length"] == 0
    assert private[0]["lon"] == pytest.approx(-53)
    assert private[0]["moving"] and private[0]["spans"]
    assert private[0]["competitors"] == 1
    text = json.dumps(summary)
    for token in ("123456789", "synthetic-slice", "S1A_", "mmsi", "-53.0"):
        assert token not in text


@pytest.mark.parametrize(
    "rows",
    [
        _fix(-1) + _fix(-2),
        _fix(0) + _fix(0),
        _fix(-120) + _fix(121),
        _fix(-201) + _fix(1),
        _fix(-1, -53.01) + _fix(1, -52.99),
        _fix(-10) + _fix(-10, -53.00001) + _fix(10),
        _fix(-10, -53.003) + _fix(10, -53.003),
    ],
)
def test_reject_nonqualifying_brackets(daily: Path, rows: str) -> None:
    daily.write_text(HEADER + rows, encoding="utf-8")
    summary, private = ais.screen([_slice()], REGION)
    assert summary["bracketed_supports"] == 0
    assert not private


def test_changed_inputs_and_duplicate_slice(daily: Path) -> None:
    daily.write_text(HEADER + _fix(-120) + _fix(120), encoding="utf-8")
    report, _ = ais.screen([_slice()], REGION)
    daily.write_text(HEADER + _fix(-121) + _fix(119), encoding="utf-8")
    changed, _ = ais.screen([_slice()], REGION)
    assert (
        report["archive"]["daily_csv_sha256"] != changed["archive"]["daily_csv_sha256"]
    )
    with pytest.raises(ValueError, match="repeated"):
        ais.screen([_slice(), _slice()], REGION)
    daily.write_text(HEADER + _fix(0).strip(), encoding="utf-8")
    with pytest.raises(ValueError, match="Incomplete"):
        ais.screen([_slice()], REGION)
