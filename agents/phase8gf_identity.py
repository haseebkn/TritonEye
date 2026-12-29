"""Screen a private, dated hull history against one radar observation.

The caller must supply complete competing histories and a separately checked
source register keyed by the exact reviewed file digests. This pure screen
cannot authenticate a source, establish track association or admit a label.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime, timedelta
from fractions import Fraction
from typing import Any

from agents.ais_validation import finite_number

Row = dict[str, Any]
_METRES = {
    "m": Fraction(1),
    "cm": Fraction(1, 100),
    "mm": Fraction(1, 1000),
    "ft": Fraction(3048, 10000),
}
_STAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(?:\.\d{1,6})?(?:Z|\+00:00)")


def public() -> Row:
    return dict(
        schema="tritoneye.phase8gf.identity.v1",
        observation_interval="closed_line_time_plus_or_minus_uncertainty",
        evidence_interval="inclusive_start_exclusive_end_utc",
        complete_assignment_and_length_intervals_required=True,
        verified_source_lineage_and_research_rights_required=True,
        independently_measured_length_required=True,
        length_definition="length_overall",
        units_to_metres={unit: str(scale) for unit, scale in _METRES.items()},
        overlapping_conflicts="withhold",
        maximum_status="candidate_for_human_review",
        labels_admitted=0,
        reinstated_passes=0,
        split_assignments=0,
    )


def _text(value: Any) -> bool:
    return (
        isinstance(value, str)
        and value.strip() == value
        and value.casefold() not in {"", "unknown", "unverified", "n/a", "tbd"}
    )


def _trusted(row: Row, sources: dict[str, Row]) -> bool:
    key = row.get("source_sha256")
    if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{64}", key):
        return False
    item = sources.get(key)
    return (
        isinstance(item, dict)
        and _text(item.get("source"))
        and _text(item.get("licence"))
        and item.get("lineage_verified") is True
        and item.get("research_use_verified") is True
    )


def _instant(stamp: Any) -> datetime:
    if not isinstance(stamp, str) or not _STAMP.fullmatch(stamp):
        raise ValueError("Missing or imprecise UTC timestamp")
    return datetime.fromisoformat(stamp)


def _active(
    rows: list[Row],
    field: str,
    key: str,
    first: datetime,
    last: datetime,
    sources: dict[str, Row],
) -> list[Row]:
    """Preserve all overlaps, requiring at least one full-span record."""
    active = []
    covered = False
    for row in rows:
        if not isinstance(row, dict) or not _text(row.get(field)):
            raise ValueError("Invalid reference key")
        if field == "mmsi" and not re.fullmatch("[1-9][0-9]{8}", row[field]):
            raise ValueError("Invalid assignment identity")
        if row[field] != key:
            continue
        start = _instant(row.get("valid_from_utc"))
        end = _instant(row.get("valid_to_utc"))
        if start >= end:
            raise ValueError("Invalid effective interval")
        if end <= first or start > last:
            continue
        if not _trusted(row, sources):
            raise ValueError("Unverified source")
        covered |= start <= first and last < end
        active.append(row)
    return active if covered else []


def _length(row: Row) -> Fraction:
    value = row.get("length")
    unit = row.get("unit")
    if (
        not isinstance(value, (int, float))
        or finite_number(value) is None
        or value <= 0
        or not isinstance(unit, str)
        or unit not in _METRES
        or row.get("definition") != "length_overall"
        or row.get("independently_measured") is not True
    ):
        raise ValueError("Unverified length or definition")
    # Compare the decimal quantities exactly, including mixed-unit records.
    return Fraction(str(value)) * _METRES[unit]


def screen(
    *,
    mmsi: str,
    line_time: datetime,
    uncertainty: timedelta,
    assignments: list[Row],
    lengths: list[Row],
    sources: dict[str, Row],
) -> Row:
    """Private result. Pass an explicit uncertainty, including zero if justified."""
    if (
        not isinstance(mmsi, str)
        or not re.fullmatch("[1-9][0-9]{8}", mmsi)
        or not isinstance(line_time, datetime)
        or line_time.utcoffset() is None
        or not isinstance(uncertainty, timedelta)
        or uncertainty < timedelta(0)
    ):
        raise ValueError("Invalid identity, line time or uncertainty")
    nominal = line_time.astimezone(UTC)
    first, last = nominal - uncertainty, nominal + uncertainty
    if not assignments or not lengths or not sources:
        return dict(
            status="withheld", reason="Missing reference evidence", length_m=None
        )
    try:
        links = _active(assignments, "mmsi", mmsi, first, last, sources)
        if not links or not all(_text(row.get("hull_id")) for row in links):
            raise ValueError("Missing hull assignment")
        hull = links[0]["hull_id"]
        if any(row["hull_id"] != hull for row in links):
            raise ValueError("Conflicting hull assignments")
        sizes = _active(lengths, "hull_id", hull, first, last, sources)
        if not sizes:
            raise ValueError("Missing measurement interval")
        values = {_length(row) for row in sizes}
        if len(values) != 1:
            raise ValueError("Conflicting lengths")
        metres = float(values.pop())
        if not metres:
            raise ValueError("Unrepresentable length")
    except ValueError as exc:
        return dict(status="withheld", reason=str(exc), length_m=None)
    return dict(status="candidate_for_human_review", length_m=metres)
