"""Screen only the seconds bracketing the Phase 2 catalogue candidates."""

from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile

from agents.ais_validation import parse_utc, utc_string
from agents.track_geometry import covers
from agents.track_geometry import distance_m as distance_m
from agents.voyage_overlap import MAX_SPEED_M_S

_SECOND = timedelta(seconds=1)
_HEADER = b"Date/Time (UTC)\tLatitude\tLongitude\tFlag for data source\n"
_FLAGS = ("1", "2", "3", "INTERP", "GAP")
# First UTC timestamp and counts in flag order from the three navigation
# processing reports. Hence the final second is first + sum(counts) - 1.
PROFILES = {
    "MSM123": ("2023-11-24T13:55:48", (2828274, 55, 1506, 31, 15905)),
    "M212": ("2025-07-30T08:00:02", (2928830, 6087, 78, 2601, 0)),
    "M213": ("2025-09-06T13:26:41", (2673775, 20, 5701, 446, 3057)),
}
_Row = dict[str, Any]


def bracket(candidate: _Row) -> list[datetime]:
    """Include both whole-second fixes on either side of fractional endpoints."""
    start = parse_utc(candidate["start_utc"])
    end = parse_utc(candidate["end_utc"])
    mid = parse_utc(candidate["midpoint_utc"])
    if (
        not start
        or not end
        or not start < end <= start + timedelta(minutes=2)
        or mid != start + (end - start) / 2
    ):
        raise ValueError("Invalid slice times")
    first = start.replace(microsecond=0)
    last = end.replace(microsecond=0) + _SECOND * bool(end.microsecond)
    return [first + _SECOND * n for n in range((last - first).seconds + 1)]


def read_seconds(
    path: Path, voyage: str, windows: list[list[datetime]]
) -> dict[datetime, _Row]:
    """Stream the pinned single-member ZIP, checking cadence and flag totals.

    Never extract a member to disk. Only the times requested by the screen
    and their navigation fields survive in memory.
    """
    start, expected = PROFILES[voyage]
    requested = {stamp for window in windows for stamp in window}
    if not requested:
        raise ValueError("No navigation windows requested")
    counts: Counter[str] = Counter()
    first = datetime.fromisoformat(start)
    last = first - _SECOND
    wanted = {t.astimezone(UTC).replace(tzinfo=None) for t in requested}
    result: dict[datetime, _Row] = {}
    with ZipFile(path) as archive:
        members = archive.infolist()
        if (
            len(members) != 1
            or members[0].filename != f"{voyage}_mastertrack.txt"
            or members[0].compress_type != ZIP_STORED
            or not 0 < members[0].file_size <= 140_000_000
        ):
            raise ValueError("Unexpected master track archive layout")
        with archive.open(members[0]) as stream:
            if stream.readline(128) != _HEADER:
                raise ValueError("Unexpected master track header")
            for row in stream:
                fields = row.rstrip(b"\r\n").split(b"\t")
                if len(fields) != 4 or len(fields[0]) != 19:
                    raise ValueError("Malformed navigation row")
                timestamp, lat, lon, flag = fields
                t = datetime.fromisoformat(timestamp.decode("ascii"))
                if t != last + _SECOND:
                    raise ValueError("Missing or repeated navigation second")
                last = t
                source = flag.decode("ascii")
                if source not in _FLAGS or (source == "GAP" and (lat or lon)):
                    raise ValueError("Invalid navigation quality flag")
                counts[source] += 1
                if t in wanted:
                    fix: _Row = {"flag": source}
                    if source != "GAP":
                        x, y = float(lon), float(lat)
                        if not (-180 <= x <= 180 and -90 <= y <= 90):
                            raise ValueError("Invalid navigation coordinate")
                        fix.update(lon=x, lat=y)
                    result[t.replace(tzinfo=UTC)] = fix
    if tuple(counts[key] for key in _FLAGS) != expected:
        raise ValueError("Navigation quality counts differ from processing report")
    if result.keys() != requested:
        raise ValueError("Navigation coverage incomplete for requested windows")
    return result


def position(fixes: dict[datetime, _Row], instant: datetime) -> tuple[float, float]:
    """Interpolate only within one second bounded by direct sensor readings."""
    if instant.utcoffset() is None:
        raise ValueError("UTC-aware instant required")
    t = instant.astimezone(UTC)
    before = t.replace(microsecond=0)
    after = before + _SECOND if t.microsecond else before
    a, b = fixes.get(before), fixes.get(after)
    if not a or not b or a["flag"] not in _FLAGS[:3] or b["flag"] not in _FLAGS[:3]:
        raise ValueError("No direct one-second bracket")
    fraction = t.microsecond / 1e6
    return (
        float(a["lon"] + fraction * (b["lon"] - a["lon"])),
        float(a["lat"] + fraction * (b["lat"] - a["lat"])),
    )


def refine(candidate: _Row, fixes: dict[datetime, _Row], region: _Row) -> _Row:
    """Assess the full interval. The midpoint is still a catalogue estimate."""
    times = bracket(candidate)
    samples = [fixes[t] for t in times]
    flags = Counter(f["flag"] for f in samples)
    result: _Row = {
        "product_id": candidate["product_id"],
        "polarization": candidate["polarization"],
        "flag_counts": dict(flags),
        "sample_count": len(times),
        "start_utc": candidate["start_utc"],
        "end_utc": candidate["end_utc"],
        "midpoint_utc": candidate["midpoint_utc"],
    }
    if flags["GAP"] or flags["INTERP"]:
        return {
            **result,
            "status": "gap" if flags["GAP"] else "publisher_interpolation",
        }
    xy = [position(fixes, t) for t in times]
    if any(distance_m(*a, *b) > MAX_SPEED_M_S for a, b in pairwise(xy)):
        return {**result, "status": "speed"}
    footprint = candidate["catalogue_record"]["GeoFootprint"]
    if any(not covers(region, *p) or not covers(footprint, *p) for p in xy):
        return {**result, "status": "outside"}
    coarse = candidate["lon"], candidate["lat"]
    if any(distance_m(*coarse, *p) > candidate["movement_buffer_m"] for p in xy):
        return {**result, "status": "outside_motion_allowance"}
    start, mid, end = (
        parse_utc(candidate[k]) for k in ("start_utc", "midpoint_utc", "end_utc")
    )
    if not start or not mid or not end:
        raise ValueError("Missing acquisition interval")
    point = position(fixes, mid)
    result.update(
        status="direct_navigation",
        lon=point[0],
        lat=point[1],
        midpoint_shift_m=distance_m(*coarse, *point),
        displacement_m=distance_m(*position(fixes, start), *position(fixes, end)),
        fixes=[{"time": utc_string(t), **fixes[t]} for t in times],
    )
    return result
