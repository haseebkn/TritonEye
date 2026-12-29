"""Offline coordinator checks for flight legs and the six non-window intervals.

Only a separately checked, hash-bound 8G-F bundle may reach this screen.
Track positions and range limits are never turned into observed area.
"""

from __future__ import annotations

import math
from datetime import datetime, timedelta
from typing import Any

from shapely import STRtree, get_coordinates

from agents import phase8gb
from agents import phase8gf_ais as ais
from agents import phase8gf_identity as identity
from agents import phase8gf_intake as intake
from agents import phase8gf_survey as survey
from agents.ais_validation import utc_string
from agents.artifacts import digest

Row = dict[str, Any]
ROSTER = "396622ef2baa9c85ab85f49e11003da15ab03b878043e843c7a1e0453c859715"
LEG_FIELDS = (
    "flight",
    "revision",
    "corrections_verified",
    "start_utc",
    "end_utc",
    "from_lon_lat",
    "to_lon_lat",
    "visual_nm",
    "radar_nm",
    "conditions",
)


def public() -> Row:
    return dict(
        reference_schema=intake.SCHEMA,
        bracket_roster_sha256=ROSTER,
        leg_fields=list(LEG_FIELDS),
        mask_fields=["mask_source_sha256", "method", "side", "documented_mask"],
        history_interval="full closed acquisition interval plus clock uncertainty",
        history_end_exclusive=True,
        mask_check="WGS84 straight leg, side and range at all mask vertices",
        track_buffer_allowed=False,
        automatic_credits=False,
    )


def cases() -> list[Row]:
    """Reconstruct the private roster from the earlier, checked traffic records."""
    _, leads = ais._targets()
    keys = sorted(
        (r["token"], utc_string(r["start"]), utc_string(r["end"])) for r in leads
    )
    if len(set(keys)) != 6 or digest(keys) != ROSTER:
        raise ValueError("Changed motion intervals")
    return leads


def scope(windows: list[Row], leads: list[Row]) -> Row:
    """These acquisitions have no row anchors in the existing 8G-F intake."""
    spans = [
        (identity._instant(r["first_row_utc"]), identity._instant(r["last_row_utc"]))
        for r in windows
    ]
    overlap = sum(
        any(c["start"] <= b and c["end"] >= a for a, b in spans) for c in leads
    )
    if overlap or any(c["start"] >= c["end"] for c in leads):
        raise ValueError("Reassess the motion intervals and radar windows")
    return dict(
        reference_windows=len(windows),
        motion_intervals=len(leads),
        distinct_radio_identities=len({r["token"] for r in leads}),
        intervals_overlapping_existing_windows=overlap,
    )


def histories(doc: Row, leads: list[Row], uncertainty_us: int | None) -> Row:
    """Check full acquisition spans without inventing a radar row or a target."""
    if uncertainty_us is None:
        if doc["assignments"] or doc["lengths"]:
            raise ValueError("Supply the combined time uncertainty in microseconds")
        uncertainty_us = 0
    if type(uncertainty_us) is not int or uncertainty_us < 0:
        raise ValueError("Invalid time uncertainty")
    candidates = 0
    for lead in leads:
        span = lead["end"] - lead["start"]
        if span <= timedelta(0):
            raise ValueError("Inverted acquisition")
        # Round the half-width upwards so odd-microsecond intervals never shrink.
        half = (span // timedelta(microseconds=1) + 1) // 2
        outcome = identity.screen(
            mmsi=lead["token"],
            line_time=lead["start"] + timedelta(microseconds=half),
            uncertainty=timedelta(microseconds=half + uncertainty_us),
            assignments=doc["assignments"],
            lengths=doc["lengths"],
            sources=doc["sources"],
        )
        candidates += int(outcome["status"] == "candidate_for_human_review")
    return dict(
        intervals=len(leads),
        candidate_intervals=candidates,
        withheld_intervals=len(leads) - candidates,
        verified_lengths=0,
        reinstated_passes=0,
    )


def _pair(value: Any, *, limits: bool) -> None:
    if not isinstance(value, list) or len(value) != 2:
        raise ValueError("Expected a two-element pair")
    for item, bound in zip(value, (180, 90), strict=True):
        if item is None and limits:
            continue
        if type(item) not in (int, float) or not math.isfinite(item):
            raise ValueError("Invalid position or search limit")
        if (limits and item < 0) or (not limits and abs(item) > bound):
            raise ValueError("Position or search limit out of range")


def _track(leg: Row) -> tuple[datetime, datetime]:
    if (
        not isinstance(leg, dict)
        or set(leg) != set(LEG_FIELDS)
        or any(not identity._text(leg[k]) for k in ("flight", "revision", "conditions"))
        or leg["corrections_verified"] is not True
    ):
        raise ValueError("Missing corrected flight metadata")
    for k in ("from_lon_lat", "to_lon_lat"):
        _pair(leg[k], limits=False)
    for k in ("visual_nm", "radar_nm"):
        _pair(leg[k], limits=True)
    a, b = identity._instant(leg["start_utc"]), identity._instant(leg["end_utc"])
    if a >= b:
        raise ValueError("Invalid flight interval")
    return a, b


def _continuity(tracks: dict[str, dict[datetime, Row]]) -> int:
    """Allow breaks but never interpolate them or combine contradictory revisions."""
    gaps = 0
    for flight in tracks.values():
        ordered = [flight[t] for t in sorted(flight)]
        for previous, current in zip(ordered, ordered[1:]):
            stop = identity._instant(previous["end_utc"])
            start = identity._instant(current["start_utc"])
            if (
                previous["revision"] != current["revision"]
                or stop > start
                or (stop == start and previous["to_lon_lat"] != current["from_lon_lat"])
            ):
                raise ValueError("Inconsistent corrected flight legs")
            gaps += int(stop < start)
    return gaps


def _check_extent(leg: Row, visible: Row, side: str, limit_nm: float) -> None:
    """Reject contradictory masks, never derive a footprint from a flight line.

    Resolve each vertex in a local azimuthal equidistant frame at the
    leg start. Along-track is positive forward, cross-track to the right.
    """
    x, y = leg["from_lon_lat"]
    end_x, end_y = leg["to_lon_lat"]
    heading, _, length = phase8gb.GEOD.inv(x, y, end_x, end_y)
    if not math.isfinite(length) or length <= 0:
        raise ValueError("No flight direction for a sided observation")
    sign = 1 if side == "right" else -1
    for lon, lat in get_coordinates(survey._polygon(visible)):
        bearing, _, distance = phase8gb.GEOD.inv(x, y, lon, lat)
        angle = math.radians(bearing - heading)
        along = distance * math.cos(angle)
        across = sign * distance * math.sin(angle)
        # One micrometre of tolerance for projection roundoff at boundaries.
        if not (
            -1e-6 <= along <= length + 1e-6
            and -1e-6 <= across <= limit_nm * 1852 + 1e-6
        ):
            raise ValueError("Visibility mask contradicts the leg, side or range")


def flights(doc: Row, windows: list[Row], land: STRtree) -> Row:
    """Only supplied visibility polygons can be forwarded to the fixed area test."""
    tracks: dict[str, dict[datetime, Row]] = {}
    masks = []
    for row in doc["surveys"]:
        leg = row.get("flight_leg", {})
        first, last = _track(leg)
        group = tracks.setdefault(leg["flight"], {})
        if group.setdefault(first, leg) != leg:
            raise ValueError("Conflicting records for the same flight leg")
        if "visible" not in row:
            continue
        if row.get("documented_mask") is not True:
            raise ValueError("Track buffers are not evidence of visibility")
        key = row.get("mask_source_sha256")
        if not identity._trusted({"source_sha256": key}, doc["sources"]):
            raise ValueError("Missing independent mask documentation")
        method, side = row.get("method"), row.get("side")
        if method not in ("visual", "radar") or side not in ("left", "right"):
            raise ValueError("Missing observation method or side")
        limit = leg[method + "_nm"][int(side == "right")]
        if not limit:
            raise ValueError("No positive observation limit for this side")
        _check_extent(leg, row["visible"], side, limit)
        start, end = identity._instant(row.get("start_utc")), identity._instant(
            row.get("end_utc")
        )
        if not first <= start < end <= last:
            raise ValueError("Mask outside the corrected leg")
        lineage = row.get("lineage")
        if not isinstance(lineage, list) or not lineage:
            raise ValueError("Missing independent source lineage")
        masks.append(dict(row, lineage=[*lineage, doc["sources"][key]["source"]]))
    return dict(
        flights=len(tracks),
        distinct_legs=sum(map(len, tracks.values())),
        unbridged_gaps=_continuity(tracks),
        submitted_rows=len(doc["surveys"]),
        coverage=survey.screen(windows, masks, land),
    )


def screen(
    doc: Row,
    windows: list[Row],
    land: STRtree,
    leads: list[Row],
    uncertainty_us: int | None,
) -> Row:
    if doc["observations"]:
        raise ValueError("Use Phase 8G-F for observations tied to image rows")
    return dict(
        scope=scope(windows, leads),
        flight_evidence=flights(doc, windows, land),
        hull_evidence=histories(doc, leads, uncertainty_us),
        labels_admitted=0,
        new_split_assignments=0,
        regional_scoring=False,
    )
