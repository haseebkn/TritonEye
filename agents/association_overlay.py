"""Decide whether an association record describes these exact detections.

Target IDs restart at TRITON-000 in every mission, so an equal ID alone proves
nothing. A record that fails any check is refused as a whole: assignment is
one-to-one across all targets, so its remaining rows cannot be trusted either.
For the same reason a record that names a ship must have considered every target.
Messages are fixed text. They never repeat an identity from a refused record.
See association_recheck for the AIS observations behind a record.
"""

import math
from typing import Any

from shapely.geometry import mapping

from agents.ais_validation import parse_utc
from agents.artifacts import digest, sha256_file
from agents.coastal_policy import annotations, eligible
from agents.region import load_region

# Correlation copies coordinates. It never moves them. Rounding by an older GDAL
# writer changed archived coordinates by at most 2.1e-14 degrees, about three
# floating-point steps. This relative limit allows only such rounding, which is
# a few nanometres on the ground. It is not a matching distance.
ROUNDING = 1e-15
IDENTITY = (
    "mission_id",
    "sar_product_id",
    "sar_product",
    "acquisition_group",
    "acquisition_time",
)
# Written by correlation. Nothing else in a record may reach a report.
ASSOCIATION_FIELDS = (
    "correlation_status",
    "correlation_reason",
    "association_mmsi",
    "association_distance_m",
    "association_uncertainty_m",
    "association_method",
    "candidate_mmsis",
    "edge_competitor_count",
)
# The one ship chosen among a target's candidates. It depends on every rival.
SELECTION_FIELDS = (
    "association_mmsi",
    "association_distance_m",
    "association_uncertainty_m",
    "association_method",
)
MEASUREMENTS = (
    "association_distance_m",
    "association_uncertainty_m",
    "edge_competitor_count",
)
# Correlation writes these. It must repeat every other property unchanged.
CORRELATION_FIELDS = {
    *ASSOCIATION_FIELDS,
    *IDENTITY,
    "ais_coverage",
    "ais_coverage_completeness",
    "association_eligible",
    "coastal_review_required",
    "operational_alert",
    "review_required",
    "surface",  # Compared separately, because an absent surface means unknown.
}
REVIEWED = {"uncorrelated_candidate", "ambiguous_association"}
ASSESSED = REVIEWED | {"ais_associated"}
# Exclusions for reasons other than the coastal policy.
UNSUPPORTED = {
    "excluded_invalid_geometry",
    "excluded_outside_region",
    "excluded_invalid_sar",
}


class OverlayRefusedError(ValueError):
    """The association record and the detections are not provably the same set."""


def _number(value: Any) -> bool:
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def _same(left: Any, right: Any) -> bool:
    if _number(left) and _number(right):
        # NaN and infinity never compare as close to a finite coordinate.
        return (
            math.isfinite(left)
            and math.isfinite(right)
            and math.isclose(left, right, rel_tol=ROUNDING)
        )
    if isinstance(left, (list, tuple)) and isinstance(right, (list, tuple)):
        return len(left) == len(right) and all(map(_same, left, right))
    if isinstance(left, dict) and isinstance(right, dict):
        return left.keys() == right.keys() and all(
            _same(left[k], right[k]) for k in left
        )
    # Python treats 1 and True as equal, but a number does not state a flag.
    return type(left) is type(right) and bool(left == right)


def _measured(value: Any) -> bool:
    """Whether a measurement is absent or finite. Older writers stored text."""
    try:
        return value is None or (
            not isinstance(value, bool) and 0 <= float(value) < math.inf
        )
    except (OverflowError, TypeError, ValueError):
        return False


def _identity(*records: Any) -> dict[str, Any]:
    """Reconcile every recorded identity. Absent values are not evidence."""
    found: dict[str, Any] = {}
    for record in records:
        if not isinstance(record, dict):
            continue
        for key in IDENTITY:
            value = record.get(key)
            if value is None or value == "":
                continue
            if key == "acquisition_time" and parse_utc(value) is None:
                raise OverlayRefusedError(
                    "Unusable acquisition time in recorded evidence"
                )
            known = found.setdefault(key, value)
            if known != value and (
                key != "acquisition_time" or parse_utc(known) != parse_utc(value)
            ):
                raise OverlayRefusedError(
                    "Records do not belong to the same mission or acquisition"
                )
    return found


def acquisition_time(*records: Any) -> str:
    """Return the one time these records state, or nothing."""
    return str(_identity(*records).get("acquisition_time") or "")


def region_digest(payload: dict[str, Any]) -> str:
    """Identify the study area, which limits the targets and ships considered."""
    area = load_region((payload.get("spatial_bounds") or {}).get("analysis_region"))
    return digest(mapping(area.normalize()))


def provenance(payload: dict[str, Any], detections: dict[str, Any]) -> dict[str, Any]:
    """Bind a new association record to everything that decided it but the pixels."""
    source = {
        **_identity(payload, payload.get("processing"), detections),
        "detections_digest": digest(detections),
        "region_digest": region_digest(payload),
    }
    try:
        source["ais_sha256"] = sha256_file(payload.get("ais_telemetry") or "")
    except OSError:
        pass  # Correlation reads no positions either, so it assesses nothing.
    return source


def _targets(collection: Any, label: str) -> dict[str, dict[str, Any]]:
    features = collection.get("features") if isinstance(collection, dict) else None
    if not isinstance(features, list):
        raise OverlayRefusedError(f"{label} contain no feature list")
    result: dict[str, dict[str, Any]] = {}
    for feature in features:
        props = feature.get("properties") if isinstance(feature, dict) else None
        if not isinstance(props, dict):
            raise OverlayRefusedError(f"{label} contain a malformed feature")
        name = props.get("target_id")
        if not isinstance(name, str) or not name.strip():
            raise OverlayRefusedError(f"{label} contain a missing or invalid target ID")
        if name in result:
            raise OverlayRefusedError(f"{label} contain a duplicate target ID")
        result[name] = feature
    return result


def _same_target(detection: dict[str, Any], record: dict[str, Any]) -> bool:
    shape, copied = detection.get("geometry"), record.get("geometry")
    if not (isinstance(shape, dict) and isinstance(copied, dict)):
        return False
    left, right = detection["properties"], record["properties"]
    copied_fields = (left.keys() | right.keys()) - CORRELATION_FIELDS
    return (
        bool(shape.get("type") and shape.get("coordinates"))
        and shape["type"] == copied.get("type")
        and _same(shape["coordinates"], copied.get("coordinates"))
        and (left.get("surface") or "unknown") == (right.get("surface") or "unknown")
        and all(_same(left.get(k), right.get(k)) for k in copied_fields)
    )


def policy_consistent(properties: dict[str, Any]) -> bool:
    """Check recorded coastal flags against the measurements behind them."""
    if not isinstance(properties.get("in_study_area"), (bool, type(None))):
        return False
    if "coastal_buffer_m" not in properties:
        # Older detections recorded no measurements. Open water still excludes
        # a target that any of its own flags places near shore or a platform.
        return properties.get("surface") != "water" or (
            properties.get("alert_eligible", True) is True
            and properties.get("coastal_zone", False) is False
            and properties.get("infrastructure_proximity", False) is False
        )
    distance, buffer = (
        properties.get("distance_to_shore_m"),
        properties["coastal_buffer_m"],
    )
    if not _number(buffer) or not (distance is None or _number(distance)):
        return False  # Python would accept True as a distance of one metre.
    try:
        expected = annotations(
            properties.get("physical_surface", "unknown"),
            (
                math.inf
                if properties.get("shore_distance_unbounded") is True
                else distance
            ),
            buffer,
            properties.get("infrastructure_proximity") is True,
        )
    except (TypeError, ValueError):
        return False
    return all(
        type(properties[key]) is type(value) and properties[key] == value
        for key, value in expected.items()
        if key in properties and not _number(value)
    )


def recorded_state(properties: dict[str, Any] | None) -> str:
    """Return a target's association state. Anything but text states nothing."""
    state = (properties or {}).get("correlation_status")
    return state if isinstance(state, str) else ""


def coastal_review(properties: dict[str, Any], state: str) -> bool:
    """Whether the coastal policy excluded a target near the shore.

    Correlation flags these for research, also those near infrastructure.
    """
    return (
        state.startswith("excluded_")
        and state not in UNSUPPORTED
        and (
            properties.get("surface") == "coastal"
            or (
                properties.get("physical_surface") == "water"
                and properties.get("coastal_zone") is True
            )
        )
    )


def _same_policy(detection: dict[str, Any], record: dict[str, Any]) -> bool:
    """Check that a record's state and flags follow from its detection."""
    left, right = detection["properties"], record["properties"]
    state, surface = recorded_state(right), str(left.get("surface") or "unknown")
    if not state:
        return True
    excluded = state.startswith("excluded_")
    by_policy = excluded and state not in UNSUPPORTED
    if by_policy:
        name = {
            "land": "land",
            "coastal": "coastal",
            "infrastructure": "infrastructure",
            "infrastructure_proximity": "infrastructure",
        }.get(surface, "unknown_surface")
        if eligible(left) or state != f"excluded_{name}":
            return False
    elif not excluded and not eligible(left):
        return False
    expected = {
        "association_eligible": not excluded,
        "review_required": state in REVIEWED,
        "coastal_review_required": coastal_review(left, state),
        "operational_alert": False,
    }
    # An older writer stored booleans as text. An absent flag claims nothing.
    return all(
        right.get(key) is None or right[key] is value or right[key] == str(value)
        for key, value in expected.items()
    )


def associations(
    payload: dict[str, Any], detections: dict[str, Any], overlay: Any
) -> dict[str, dict[str, Any]]:
    """Return association fields by target ID, or refuse the complete record.

    Older records have no provenance members, so for them the unique IDs, exact
    markers, native points and mask values are the whole proof. A candidate-only
    file holds review states and may omit targets, which stay unassessable. It
    cannot show that a ship was compared with every rival, so it never supplies
    the selected ship.
    """
    known = _targets(detections, "Detections")
    rows = _targets(overlay, "Association records")
    _identity(
        payload,
        payload.get("processing"),
        detections,
        *(f["properties"] for f in known.values()),
        overlay,
        *(f["properties"] for f in rows.values()),
    )
    recorded = overlay.get("detections_digest")
    if recorded is not None:
        try:
            current = digest(detections)
        except ValueError:
            current = None
        if recorded != current:
            raise OverlayRefusedError(
                "Association records describe another detection file"
            )
    coverage = (payload.get("spatial_bounds") or {}).get("ais_coverage")
    result = {}
    for name, row in rows.items():
        props = row["properties"]
        if name not in known or not _same_target(known[name], row):
            raise OverlayRefusedError(
                "Association records contradict detection locations or surfaces"
            )
        if not _same_policy(known[name], row):
            raise OverlayRefusedError(
                "Association records contradict the coastal eligibility of a target"
            )
        if coverage is not None and props.get("ais_coverage", coverage) != coverage:
            raise OverlayRefusedError("Association records used other AIS coverage")
        if not all(_measured(props.get(key)) for key in MEASUREMENTS):
            raise OverlayRefusedError("Association records hold unusable measurements")
        result[name] = {k: props[k] for k in ASSOCIATION_FIELDS if k in props}
    try:
        digest(result)
    except ValueError:  # Strict JSON, such as the private page, has no NaN.
        raise OverlayRefusedError(
            "Association records hold unusable measurements"
        ) from None
    if not all(policy_consistent(f["properties"]) for f in known.values()):
        raise OverlayRefusedError("Detections contradict their own coastal flags")
    states = {name: recorded_state(result.get(name)) for name in known}
    if not covers_every_target(states):
        if "ais_associated" in states.values():
            raise OverlayRefusedError(
                "Association records do not assess every detection"
            )
        for fields in result.values():
            for key in SELECTION_FIELDS:
                fields.pop(key, None)
    ships = [
        fields["association_mmsi"]
        for name, fields in result.items()
        if states[name] in ASSESSED and fields.get("association_mmsi") is not None
    ]
    if len(ships) != len(set(map(str, ships))):
        raise OverlayRefusedError("Association records give one ship to two targets")
    return result


def covers_every_target(states: dict[str, str]) -> bool:
    """Whether each detection was either assessed or excluded with a reason."""
    return all(s in ASSESSED or s.startswith("excluded_") for s in states.values())
