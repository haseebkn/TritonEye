"""Offline timing and Phase 3 evidence checks. No private data required."""

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_refinement as nav
from agents import navigation_timing as clock
from agents.ais_validation import utc_string
from agents.artifacts import digest

BASE = datetime(2023, 1, 1, tzinfo=UTC)


def _sample() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    start = utc_string(BASE)
    stop = utc_string(BASE + timedelta(seconds=3))
    header = {
        "absoluteOrbitNumber": "12345",
        "missionId": "S1A",
        "missionDataTakeId": "15",
        "mode": "IW",
        "productType": "GRD",
        "startTime": start,
        "stopTime": stop,
    }
    doc = {
        "headers": [{**header, "polarisation": p} for p in ("VV", "VH")],
        "timing": {
            "productFirstLineUtcTime": start,
            "productLastLineUtcTime": stop,
            "azimuthTimeInterval": "0.01",
            "numberOfLines": "301",
            "numberOfSamples": "301",
        },
        "points": [
            [100 * y, 100 * x, 47 + y, -55 + x, utc_string(BASE + timedelta(seconds=y))]
            for y in range(4)
            for x in range(4)
        ],
    }
    scene = {
        "product_name": (
            "S1A_IW_GRDH_1SDV_20230101T000000_20230101T000003_012345_00000F_EEEE.SAFE"
        ),
        "product_id": "sample",
        "polarization": "VV/VH",
        "start_utc": start,
        "end_utc": stop,
        "midpoint_utc": utc_string(BASE + timedelta(seconds=1.5)),
    }
    row = {
        "product_id": "sample",
        "status": "direct_navigation",
        "fixes": [
            {
                "time": utc_string(BASE + timedelta(seconds=i)),
                "flag": "1",
                "lat": 48.75,
                "lon": -53.75,
            }
            for i in range(4)
        ],
    }
    return doc, scene, row


def test_nominal_line_and_moving_position(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc, scene, row = _sample()
    grid = tmp_path / "grid.json"
    grid.write_text(json.dumps(doc))
    monkeypatch.setattr(clock, "EXTRACT", digest(doc))
    result = clock.estimate(grid, scene, row)
    assert result["line"] == pytest.approx(175)
    assert result["pixel"] == pytest.approx(125)
    assert result["offset_from_midpoint_s"] == 0.25
    assert result["difference_from_line_clock_ms"] == 0
    row["fixes"][2]["lat"] += 0.00008
    assert clock.estimate(grid, scene, row)["movement_from_midpoint_m"] > 1
    row["fixes"][2]["flag"] = "INTERP"
    with pytest.raises(ValueError, match="direct"):
        clock.estimate(grid, scene, row)
    row["status"] = "gap"
    assert clock.estimate(grid, scene, row)["status"] == "insufficient_navigation"
    grid.write_text("{}")
    with pytest.raises(ValueError, match="extract"):
        clock.estimate(grid, scene, row)


@pytest.mark.parametrize(
    "field",
    [
        "polarisation",
        "absoluteOrbitNumber",
        "stopTime",
        "missionDataTakeId",
        "mode",
        "productType",
        "missionId",
    ],
)
def test_both_annotation_headers_are_required(field: str) -> None:
    doc, scene, _ = _sample()
    doc["headers"][1][field] = "7"
    with pytest.raises(ValueError):
        clock._validate(scene, doc)


def test_reject_clock_disagreement_and_points_outside_grid() -> None:
    doc, scene, _ = _sample()
    doc["points"][4][-1] = utc_string(BASE)
    with pytest.raises(ValueError, match="clock"):
        clock._validate(scene, doc)
    doc, scene, _ = _sample()
    doc["timing"]["numberOfLines"] = "305"
    with pytest.raises(ValueError, match="timing"):
        clock._validate(scene, doc)
    with pytest.raises(ValueError, match="inside"):
        clock._inverse([(0.0, 0.0), (1.0, 0.0), (0.0, 1.0), (1.0, 1.0)], (1.1, 0.1))
    with pytest.raises(ValueError, match="Degenerate"):
        clock._inverse([(0.0, 0.0)] * 4, (0.5, 0.5))


def test_clock_at_the_observed_return() -> None:
    doc, _, _ = _sample()
    timing = {"estimated_utc": utc_string(BASE + timedelta(seconds=1.25))}
    result = clock.return_clock(doc, timing, 125, 120)
    assert result["grid_minus_navigation_ms"] == -50
    assert result["grid_minus_line_ms"] == 0
    assert result["nominal_line_utc"] == result["grid_utc"]
    with pytest.raises(ValueError, match="outside"):
        clock.return_clock(doc, timing, 301, 120)
    doc["points"][5][-1] = utc_string(BASE)
    with pytest.raises(ValueError, match="line-clock"):
        clock.return_clock(doc, timing, 125, 120)


def test_result_suppresses_local_fields_and_missing_data() -> None:
    result = nav._summarize(
        [
            {
                "status": "gap",
                "sample_count": 2,
                "flag_counts": {"GAP": 2},
                "product_id": "private",
                "lon": -52.5,
                "midpoint_utc": "private",
            }
        ]
    )
    assert result["outcomes"] == {"gap": 1}
    assert result["median_midpoint_shift_m"] is None
    assert result["flags"]["GAP"] == 2
    assert "private" not in json.dumps(result) and "lon" not in result


def test_bound_inputs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(nav, "ROOT", tmp_path)
    area = tmp_path / "a.json"
    area.write_text('{"features":[{"geometry":{}}]}')
    monkeypatch.setattr(nav, "AREA", area)
    receipt = tmp_path / "s.json"
    monkeypatch.setattr(nav, "PHASE2", receipt)
    private: dict[str, Any] = {"voyages": {k: {"candidates": []} for k in nav.ARCHIVES}}
    public = {"area_sha256": digest({}), "private_evidence_sha256": digest(private)}
    receipt.write_text(json.dumps(public))
    with pytest.raises(ValueError, match="release"):
        nav._inputs()
    monkeypatch.setattr(nav, "PHASE2_RUN", digest(public))
    folder = tmp_path / "runs" / digest(public)
    folder.mkdir(parents=True)
    (folder / "private.json").write_text(json.dumps(private))
    (folder / "public_summary.json").write_text(json.dumps(public))
    assert len(nav._inputs()[1]) == 3
    (folder / "private.json").write_text("{}")
    with pytest.raises(ValueError, match="inputs"):
        nav._inputs()


def test_replay_refuses_corrupt_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def sample(*, download: bool) -> tuple[dict[str, Any], dict[str, Any]]:
        assert not download
        return {"status": "navigation_only", "totals": {}}, {"local": 1}

    monkeypatch.setattr(nav, "OUTPUT", tmp_path)
    monkeypatch.setattr(nav, "assess", sample)
    assert nav.main([]) == 0
    (summary,) = tmp_path.glob("*/public_summary.json")
    assert nav.main(["--verify", str(summary)]) == 0
    summary.with_name("private.json").write_text("{}")
    assert nav.main(["--verify", str(summary)]) == 1
    assert nav.main([]) == 1
    with pytest.raises(SystemExit):
        nav.main(["--download", "--verify", str(summary)])
