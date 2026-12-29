"""Compare frozen observation periods and AIS coverage without linking by name."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from shapely.geometry import shape

from agents import hh_hv_offshore as historical
from agents import phase8ga, phase8gb, phase8gc, phase8gc_size
from agents.artifacts import digest
from agents.navigation_timing import _time

Row = dict[str, Any]


def _coincident(rows: list[Row], dates: set[str]) -> Row:
    """Inspect every overlapping historical day across all evaluation lines."""
    eligible = [w for w in rows if w["first_row_utc"][:10] in dates]
    days = {w["first_row_utc"][:10] for w in eligible}
    if (
        days != {"2025-01-06"}
        or len(eligible) != 2
        or len({r["group"] for r in eligible}) != 1
    ):
        raise ValueError("Reassess the coincident historical archive")
    day = next(iter(days))
    name = "ais-" + day
    pad = timedelta(seconds=historical._SECONDS)
    start = min(_time(w["first_row_utc"]) for w in eligible) - pad
    end = max(_time(w["last_row_utc"]) for w in eligible) + pad
    fixes, audit = historical._scan(
        historical.RAW / name / name, start, end, historical._DAYS[day]
    )
    results = []
    for window in eligible:
        point = shape(window["footprint"]).centroid
        results.append(
            historical._screen(
                _time(window["center_row_utc"]), (point.x, point.y), fixes
            )
        )
    return dict(
        **audit,
        windows=len(eligible),
        groups=1,
        padding_seconds=historical._SECONDS,
        search_margin_m=historical._MARGIN_M,
        assumed_max_speed_m_s=historical._SPEED_M_S,
        nearby_report_window_pairs=sum(r["nearby_reports"] for r in results),
        bracketing_track_window_pairs=sum(r["bracketing_tracks"] for r in results),
    )


def screen(rows: list[Row]) -> Row:
    daily = phase8gc_size.screen(phase8gc.ROOT)
    if digest(daily) != digest(phase8ga._read(phase8gc.RECEIPT)["local"]["size"]):
        raise ValueError("Changed historical lengths")
    recent = phase8ga._read(phase8gb.RECEIPT)["local"]["search"]["traffic"]["archive"]
    if any(
        w["first_row_utc"][:10] != w["last_row_utc"][:10]
        or w["last_row_utc"][:10] >= recent["first_day_utc"]
        for w in rows
    ):
        raise ValueError("Recheck recording dates and possible temporal overlap")
    return dict(
        historical_replay_sha256=digest(daily),
        distinct_recorded_identities_with_brackets=daily["identities"],
        recorded_brackets=daily["brackets"],
        older_matches=daily["tokens_with_historical_length"],
        overlap_with_recorded_ais_windows=0,
        historical_ais=_coincident(rows, set(daily["daily_sha256"])),
        verified_lengths_at_radar_line_time=0,
        reinstated_passes=0,
        size_threshold_m=None,
    )
