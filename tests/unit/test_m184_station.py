"""Station log adds context without changing the threshold or scoring a second ship."""

import json
from typing import Any

import pytest

from agents import m184_station as station
from agents.artifacts import REPO_ROOT, digest


def test_release_is_context_only() -> None:
    path = REPO_ROOT / "docs/evidence/m184_station_20261212.json"
    data = json.loads(path.read_bytes())
    assert data["location_run"] == station.LOCATION
    assert data["transcription_sha256"] == station.STATION
    assert (
        data["log_to_navigation_m"] == 6.6 and data["log_to_geolocated_peak_m"] == 46.6
    )
    assert data["additional_vessel_observations_counted"] == 0
    assert data["labels_admitted"] == 0
    assert data["independent_position_source_established"] is False


@pytest.mark.parametrize(
    "variant", ["ok", "no_match", "ambiguous", "other_time", "changed"]
)
def test_selection_does_not_depend_on_station_distance(
    variant: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    log = {
        "latitude_n": [52, "0.000"],
        "longitude_w": [50, "0.000"],
        "event": "test",
        "station": "test",
        "utc_minute": "2022-01-01T00:00Z",
    }
    timing = {
        "estimated_utc": (
            "2022-01-01T00:01:10Z"
            if variant == "other_time"
            else "2022-01-01T00:00:10Z"
        ),
        "lon": -50,
        "lat": 52,
    }
    xy = [[-50, 52.002], [-50, 52]]
    if variant == "ambiguous":
        xy[0] = [-50.0001, 52]
    if variant == "no_match":
        xy[1] = [-50, 52.003]
    archive: dict[str, Any] = {
        "protocol": {"timing": timing, "primary_radius_m": 100},
        "peaks": [
            {
                "component_pixels": i,
                "shoreline": {"keep": True},
                "triggered_polarizations": ["HH"],
            }
            for i in (1, 12)
        ],
        "locations": xy,
    }
    report = {
        "comparison": {
            "decision": "unique_peak_in_gate",
            "unique_peak_offset": {"uncorrected_m": 0},
        },
        "private_evidence_sha256": digest(archive),
    }
    monkeypatch.setattr(station, "STATION", digest(log))
    monkeypatch.setattr(station, "LOCATION", digest(report))
    if variant == "changed":
        log["event"] = "other"
    if variant != "ok":
        with pytest.raises(ValueError):
            station.context(log, report, archive)
        return
    result = station.context(log, report, archive)
    assert result["near_track_component_pixels"] == 12
    assert result["log_to_navigation_m"] == 0
    assert not result["additional_vessel_observations_counted"]
