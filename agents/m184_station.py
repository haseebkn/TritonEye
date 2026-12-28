"""Compare a published station log to the already-closed M184 location check."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agents.artifacts import REPO_ROOT, digest
from agents.m184_validation import OUTPUT
from agents.navigation_timing import _time
from agents.public_cache import read_metadata
from agents.public_navigation import _json
from agents.track_geometry import distance_m

LOCATION = "56c50d255b85bae82cf0ce61e1935e01d609653c3a1b404bc66347c5b3f0ffac"
STATION = "beb79eb3813cd8332c2ae07dde521cd7ad0e3edbed9975b29078e6281c549e11"
URL = (
    "https://www.ldf.uni-hamburg.de/meteor/wochenberichte/"
    "wochenberichte-meteor/m181-m190/scr-m184.pdf#page=6"
)
Row = dict[str, Any]


def context(station: Row, report: Row, archive: Row) -> Row:
    if (
        digest(station) != STATION
        or digest(report) != LOCATION
        or digest(archive) != report["private_evidence_sha256"]
    ):
        raise ValueError("Unexpected log, location report or underlying detections")
    protocol = archive["protocol"]
    timing = protocol["timing"]
    minute = _time(timing["estimated_utc"]).strftime("%Y-%m-%dT%H:%MZ")
    if minute != station["utc_minute"]:
        raise ValueError("Outside recorded station minute")
    lat, minutes = station["latitude_n"]
    lon, west = station["longitude_w"]
    place = (-(lon + float(west) / 60), lat + float(minutes) / 60)
    ref = timing["lon"], timing["lat"]
    # Select using the original track only, never the station coordinates.
    # The unique open-water peak is also the closest on the ground in this case.
    points = [
        (distance_m(*ref, *xy), xy, p)
        for p, xy in zip(archive["peaks"], archive["locations"], strict=True)
        if p["shoreline"]["keep"]
    ]
    (match,) = [p for p in points if p[0] <= protocol["primary_radius_m"]]
    d, point, peak = match
    if (
        report["comparison"]["decision"] != "unique_peak_in_gate"
        or abs(report["comparison"]["unique_peak_offset"]["uncorrected_m"] - d) > 1
    ):
        raise ValueError("No corresponding unique near-track candidate")
    return {
        "schema": "tritoneye.m184_station.v1",
        "status": "retrospective_station_context_only",
        "location_run": LOCATION,
        "report_url": URL,
        "station": station["station"],
        "event": station["event"],
        "transcription_sha256": STATION,
        "same_utc_minute": True,
        "distance_model": "great_circle_mean_radius",
        "log_to_navigation_m": round(distance_m(*place, *ref), 1),
        "log_to_geolocated_peak_m": round(distance_m(*place, *point), 1),
        "navigation_to_geolocated_peak_m": round(d, 1),
        "near_track_component_pixels": peak["component_pixels"],
        "trigger_at_peak": peak["triggered_polarizations"],
        "remaining_single_pixel_peaks": sum(
            p["component_pixels"] == 1 and p != peak for _, _, p in points
        ),
        "independent_position_source_established": False,
        "additional_vessel_observations_counted": 0,
        "labels_admitted": 0,
        "operational_alerts": 0,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    try:
        evidence = REPO_ROOT / "docs/evidence/m184_validation_20261212.json"
        result = context(
            json.loads(read_metadata(OUTPUT / "station.json")),
            json.loads(read_metadata(evidence)),
            json.loads(read_metadata(OUTPUT / LOCATION / "private.json")),
        )
        if args.verify and read_metadata(args.verify) != _json(result):
            raise ValueError("Station context differs")
        print(_json(result).decode(), end="")
        return 0
    except (TypeError, ValueError, KeyError, OSError, IndexError) as exc:
        print(f"Station check incomplete ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
