"""Confirm that the current AIS observations still produce an association record.

New records name their AIS file and study area. Archived records do not, so their
associations are recomputed. That needs no radar pixels: a record lists the ships
that lay on valid pixels and counts the nearby ones that did not. Together they
must account for every ship that the current file places near a target. As in
correlation, a ship outside the current study area cannot be a candidate.
"""

import hashlib
import io
from pathlib import Path
from typing import Any

import pandas as pd
from shapely.errors import ShapelyError
from shapely.geometry import shape

from agents.association import GEOD, aligned_ais, one_to_one_matches
from agents.association_overlay import (
    ASSESSED,
    OverlayRefusedError,
    acquisition_time,
    covers_every_target,
    recorded_state,
    region_digest,
)
from agents.correlation.correlation_agent import CORRELATION_RADIUS_M
from agents.region import load_region
from agents.sar_support import detection_point

CONFIRMED = "confirmed"
NOT_CONFIRMED = "not confirmed"
NOT_SUPPLIED = "not supplied"
NOT_ASSESSED = "no target was assessed"
# Geodesic distances repeat to some nanometres. AIS states positions in steps of
# about 0.2 metres. A micrometre separates rounding from any real difference.
DISTANCE_M = 1e-6
POSITION_STATES = {"excluded_outside_region", "excluded_invalid_geometry"}


def _observations(path: Any) -> tuple[str | None, pd.DataFrame]:
    """Read the file as correlation does, with the digest of the same bytes."""
    try:
        data = Path(path).read_bytes()
        return hashlib.sha256(data).hexdigest(), pd.read_csv(
            io.BytesIO(data), dtype={"mmsi": str}
        )
    except (OSError, TypeError, ValueError):  # Includes empty and malformed CSV.
        return None, pd.DataFrame()


def _position_state(feature: dict[str, Any], area: Any) -> str:
    """Repeat the two exclusions that depend only on a target's position."""
    try:
        point = detection_point(shape(feature["geometry"]), feature["properties"])
    except (AttributeError, KeyError, TypeError, ValueError, ShapelyError):
        return "excluded_invalid_geometry"
    if not area.covers(point) or feature["properties"].get("in_study_area") is False:
        return "excluded_outside_region"
    return ""


def _reproduced(
    targets: dict[str, dict[str, Any]],
    records: dict[str, dict[str, Any]],
    observations: pd.DataFrame,
    time: str,
    area: Any,
    bound: bool,
    complete: bool,
) -> bool:
    """Repeat the matching for every assessed target and compare the outcome."""
    positions, _ = aligned_ais(observations, time)
    within = [bool(area.covers(position)) for position in positions.geometry]
    if not any(within):
        return False  # Correlation assesses nothing without a usable position.
    ships = [str(value) for value in positions.mmsi]
    lon, lat = list(positions.geometry.x), list(positions.geometry.y)
    gates = [CORRELATION_RADIUS_M + float(u) for u in positions.uncertainty_m]
    points = [
        detection_point(shape(f["geometry"]), f["properties"]) for f in targets.values()
    ]
    nearby: list[tuple[set[str], set[str]]] = []
    for point, record in zip(points, records.values(), strict=True):
        listed = [str(value) for value in record["candidate_mmsis"]]
        _, _, metres = GEOD.inv(
            [point.x] * len(ships), [point.y] * len(ships), lon, lat
        )
        near = [i for i, d in enumerate(metres) if d <= gates[i]]
        inside = {ships[i] for i in near if within[i]}
        unlisted = len(inside) - len(listed)
        count = record.get("edge_competitor_count")
        if (
            len(set(listed)) != len(listed)
            # An unlisted ship inside the area must have lacked radar pixels. An
            # older boundary may have excluded it if the record names no area.
            or (unlisted and (count is None or not bound))
            or (count is not None and float(count) != len(near) - len(listed))
            or bool(listed)
            == (record["correlation_status"] == "uncorrelated_candidate")
        ):
            return False
        nearby.append((inside, set(listed)))
    supported = {ship for _, listed in nearby for ship in listed}
    # Listed ships must be nearby, for each target. A ship has radar pixels for
    # every target or for none, so one target cannot omit another target's ship.
    if any(inside & supported != listed for inside, listed in nearby):
        return False
    if not complete:
        return True  # The caller already withheld the selected ships.
    used = [i for i, ship in enumerate(ships) if ship in supported]
    selected, _, ambiguous = one_to_one_matches(
        points, [positions.geometry.iloc[i] for i in used], [gates[i] for i in used]
    )
    for number, record in enumerate(records.values()):
        ship = record.get("association_mmsi")
        contested = record["correlation_status"] == "ambiguous_association"
        if contested != (number in ambiguous) or (ship is None) == (number in selected):
            return False
        if number not in selected:
            continue
        column, distance = selected[number]
        position = positions.iloc[used[column]]
        if (
            str(ship) != str(position.mmsi)
            or not abs(float(record["association_distance_m"]) - distance) <= DISTANCE_M
            or float(record["association_uncertainty_m"]) != position.uncertainty_m
            or record["association_method"] != position.alignment_method
        ):
            return False
    return True


def confirm(
    payload: dict[str, Any],
    detections: dict[str, Any],
    overlay: dict[str, Any],
    accepted: dict[str, dict[str, Any]],
    ais_data: list[dict[str, Any]] | None = None,
) -> str:
    """Refuse accepted association fields that the current AIS data contradict.

    ``ais_data`` holds observations that a caller supplies directly. They are
    checked as well as the file that the mission names, never in place of it.
    """
    path = payload.get("ais_telemetry")
    current, observations = _observations(path) if path else (None, None)
    dataset = (payload.get("run_provenance") or {}).get("dataset") or {}
    for source in (overlay, dataset, payload.get("replay_verified_inputs") or {}):
        if source.get("ais_sha256") not in (None, current):
            raise OverlayRefusedError(
                "Association records were made from other AIS data"
            )
    region = overlay.get("region_digest")
    if region not in (None, region_digest(payload)):
        raise OverlayRefusedError("Association records used another study area")
    known = {f["properties"]["target_id"]: f for f in detections["features"]}
    states = {name: recorded_state(accepted.get(name)) for name in known}
    targets = {n: f for n, f in known.items() if states[n] in ASSESSED}
    records = {name: accepted[name] for name in targets}
    area = load_region((payload.get("spatial_bounds") or {}).get("analysis_region"))
    for name, feature in known.items():
        # An exclusion for missing radar pixels cannot be repeated here.
        claimed = states[name] if states[name] in POSITION_STATES else ""
        if states[name] and claimed != _position_state(feature, area):
            raise OverlayRefusedError(
                "Association records exclude the wrong targets by position"
            )
    sources = [observations] if observations is not None else []
    if ais_data is not None:
        sources.append(pd.DataFrame(ais_data))
    if not targets or not sources:
        return NOT_SUPPLIED if targets else NOT_ASSESSED
    time = acquisition_time(payload, detections, overlay)
    complete = covers_every_target(states)
    try:
        reproduced = all(
            _reproduced(targets, records, source, time, area, bool(region), complete)
            for source in sources
        )
    except (KeyError, TypeError, ValueError, ShapelyError):
        reproduced = False  # Malformed association fields prove nothing.
    if not reproduced:
        raise OverlayRefusedError("Current AIS data do not reproduce the associations")
    return CONFIRMED
