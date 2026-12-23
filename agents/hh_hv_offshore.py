"""Check external observation support for every sealed HH/HV offshore peak.

Coverage only. The two historic AIS files have NOAA-compatible headers and
local hashes, not publisher attestations. No row here becomes a vessel label.
"""

import argparse
import hashlib
import json
import sys
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from functools import lru_cache
from itertools import pairwise
from pathlib import Path
from typing import Any

from agents.ais_validation import utc_string, valid_mmsi
from agents.artifacts import REPO_ROOT, digest
from agents.expansion_tracks import TRACKS, ensure_track
from agents.hh_hv_development import OUTPUT as DEVELOPMENT
from agents.hh_hv_development import _bound, _release
from agents.hh_hv_shoreline import locate
from agents.mastertrack import PROFILES
from agents.mastertrack_source import ARCHIVES, ensure_archive
from agents.navigation_amundsen import DAYS
from agents.navigation_amundsen import OUTPUT as AMUNDSEN
from agents.navigation_timing import _time
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT, _json
from agents.track_geometry import covers, distance_m

Row = dict[str, Any]
OUTPUT = ROOT / "hh_offshore"
RUN = "0147f1f621d9c87e7e5beec196353cf58f0bf6963edd976730aef69e91456de4"
AMUNDSEN_RUN = "1204ae25a89d48a699f56ee6203cab54e9deecc539f09f04accfd0a910b81d65"
REGION = "9b7824ea2b84bf5e5182cc93cb47da82ca475fb27448e01813a318c2b54f7178"
RAW = REPO_ROOT / "data/raw"
# Frozen snapshot of coincident files. SHA-256 over the uncompressed CSVs.
_DAYS = {
    "2025-01-01": (
        750244099,
        "1bf26826751fe3e148df55c74566eafc6dd1b20a47b7810995909de88702a268",
    ),
    "2025-01-06": (
        659420043,
        "2ede8e007abfb8d90793932241fed4d482c729b63a8aaed1645130dd2a8be7f6",
    ),
}
_HEADER = (
    b"mmsi,base_date_time,longitude,latitude,sog,cog,heading,vessel_name,imo,"
    b"call_sign,vessel_type,status,length,width,draft,cargo,transceiver"
)
# Generous retrieval envelope. Never interpret a point inside as an association.
_SECONDS = 300
_SPEED_M_S = 30
_MARGIN_M = 6000


@dataclass(frozen=True)
class Fix:
    token: int
    time: datetime
    lon: float
    lat: float


def _evidence(name: str, path: Path, key: str) -> Row:
    public = REPO_ROOT / f"docs/evidence/{name}_20261212.json"
    summary = json.loads(read_metadata(public))
    local = json.loads(read_metadata(path / key / "private.json", 128 * 1024**2))
    if digest(summary) != key or digest(local) != summary["private_evidence_sha256"]:
        raise ValueError("Unverified study input")
    return dict(local)


def _track_periods() -> dict[str, tuple[datetime, datetime]]:
    """Verify the archives before using the audited cadence and flag totals."""
    result = {}
    for name in ARCHIVES:
        ensure_archive(name, ROOT / "high_rate")
        stamp, counts = PROFILES[name]
        start = _time(stamp)
        result[name] = start, start + timedelta(seconds=sum(counts) - 1)
    for name, track in TRACKS.items():
        ensure_track(name)
        start = _time(track.first_utc)
        result[name] = start, start + timedelta(seconds=sum(track.counts) - 1)
    am = _evidence("navigation_amundsen", AMUNDSEN / "runs", AMUNDSEN_RUN)
    for day in DAYS:
        raw = read_metadata(AMUNDSEN / (day + ".csv"))
        if hashlib.sha256(raw).hexdigest() != am["queries"][day]["csv_sha256"]:
            raise ValueError("Changed Amundsen observation interval")
        rows = raw.decode("utf-8-sig").splitlines()[2:]
        result["amundsen_" + day] = (
            _time(rows[0].split(",")[0]),
            _time(rows[-1].split(",")[0]),
        )
    return result


@lru_cache(maxsize=1)
def _timing(xml: bytes) -> tuple[datetime, float, int]:
    if b"<!DOCTYPE" in xml or b"\0" in xml:
        raise ValueError("Unexpected annotation format")
    doc = ET.fromstring(xml).find("imageAnnotation/imageInformation")
    if doc is None:
        raise ValueError("Missing radar clock")
    start = _time(doc.findtext("productFirstLineUtcTime", ""))
    end = _time(doc.findtext("productLastLineUtcTime", ""))
    dt = float(doc.findtext("azimuthTimeInterval", ""))
    height = int(doc.findtext("numberOfLines", ""))
    if (
        not 0.001 < dt < 0.002
        or height < 2
        or abs((end - start).total_seconds() - dt * (height - 1)) > 2e-6
    ):
        raise ValueError("Inconsistent radar clock")
    return start, dt, height


def _clock(xml: bytes, line: int) -> datetime:
    start, dt, height = _timing(xml)
    if type(line) is not int or not 0 <= line < height:
        raise ValueError("Line outside native radar grid")
    return start + timedelta(seconds=dt * line)


def _scan(
    path: Path, start: datetime, end: datetime, expected: tuple[int, str]
) -> tuple[list[Fix], Row]:
    """Stream one pinned day, retaining only time-local position fields."""
    if (
        start.tzinfo != UTC
        or end.tzinfo != UTC
        or start.date() != end.date()
        or not start <= end <= start + timedelta(minutes=15)
        or path.resolve() != path.absolute()
        or path.stat().st_size != expected[0]
    ):
        raise ValueError("Invalid daily archive or time interval")
    # Fields 1-4 in these releases are unquoted. Never parse or retain names.
    lower, upper = (d.strftime("%Y-%m-%d %H:%M:%S").encode() for d in (start, end))
    day = lower[:10]
    checks = hashlib.sha256()
    fixes = []
    n = skipped = 0
    with path.open("rb") as stream:
        header = stream.readline(1024)
        checks.update(header)
        if header.rstrip(b"\r\n") != _HEADER:
            raise ValueError("Unexpected daily AIS columns")
        for n, row in enumerate(stream, 1):
            checks.update(row)
            fields = row.split(b",", 4)
            if len(fields) != 5 or len(fields[1]) != 19 or fields[1][:10] != day:
                raise ValueError("Unexpected daily AIS timestamp or delimiter")
            if not lower <= fields[1] <= upper:
                continue
            t = _time(fields[1].decode("ascii"))
            if not start <= t <= end:
                continue
            token = valid_mmsi(fields[0].decode("ascii"))
            try:
                x, y = float(fields[2]), float(fields[3])
            except ValueError:
                skipped += 1
                continue
            if token is None or not (-180 < x < 180 and -90 < y < 90):
                skipped += 1
                continue
            fixes.append(Fix(token, t, x, y))
    if not n or checks.hexdigest() != expected[1]:
        raise ValueError("Unexpected daily AIS contents")
    return fixes, {
        "sha256": expected[1],
        "file_rows": n,
        "time_window_rows": len(fixes) + skipped,
        "invalid_time_window_fixes": skipped,
    }


def _screen(time: datetime, point: tuple[float, float], fixes: list[Fix]) -> Row:
    """Retain broad motion-compatible leads, requiring two distinct epochs.

    For each token use the nearest bracketing times. Conflicting messages at
    the same epoch, extrapolation and implausible speeds cannot form a pair.
    """
    nearby = set()
    count = 0
    for fix in fixes:
        # A degree of latitude spans over 110 km. The largest search
        # envelope is 15 km, so only a broad latitude slab needs a geodesic.
        if abs(fix.lat - point[1]) > 0.2:
            continue
        delta = abs((fix.time - time).total_seconds())
        if delta > _SECONDS:
            continue
        if distance_m(*point, fix.lon, fix.lat) <= _MARGIN_M + _SPEED_M_S * delta:
            nearby.add(fix.token)
            count += 1
    # Check *all* time-local reports from each selected transmitter, so the
    # distance filter cannot hide a contradictory position at the same epoch.
    tracks: dict[int, dict[datetime, set[tuple[float, float]]]] = defaultdict(
        lambda: defaultdict(set)
    )
    for fix in fixes:
        if fix.token in nearby and abs((fix.time - time).total_seconds()) <= _SECONDS:
            tracks[fix.token][fix.time].add((fix.lon, fix.lat))
    brackets = 0
    for trajectory in tracks.values():
        before = max((t for t in trajectory if t < time), default=None)
        after = min((t for t in trajectory if t > time), default=None)
        if before is None or after is None:
            continue
        if any(len(v) != 1 for t, v in trajectory.items() if before <= t <= after):
            continue
        samples = [
            (t, next(iter(trajectory[t])))
            for t in sorted(trajectory)
            if before <= t <= after
        ]
        if all(
            distance_m(*a, *b) <= _SPEED_M_S * (tb - ta).total_seconds()
            for (ta, a), (tb, b) in pairwise(samples)
        ) and all(
            distance_m(*point, *p)
            <= _MARGIN_M + _SPEED_M_S * abs((t - time).total_seconds())
            for t, p in samples
        ):
            brackets += 1
    return {
        "nearby_reports": count,
        "nearby_tracks": len(tracks),
        "bracketing_tracks": brackets,
        "status": (
            "ambiguous"
            if brackets > 1
            else (
                "needs_review"
                if brackets
                else "no_bracket" if count else "no_local_observation"
            )
        ),
    }


def _window(
    window: Row, area: Row, region: Row, periods: dict[str, tuple[datetime, datetime]]
) -> Row:
    x0, y0, w, h = window["window"]
    if area["window"] != window["window"] or area["split"] not in (
        "train",
        "validation",
    ):
        raise ValueError("Unapproved offshore crop")
    xml = _bound(area["native_bands"][0]["annotation"])[1]
    # line time and grid agree across bands in the pinned development replay.
    start = _clock(xml, y0) - timedelta(seconds=_SECONDS)
    end = _clock(xml, y0 + h - 1) + timedelta(seconds=_SECONDS)
    if start.date() != end.date():
        raise ValueError("Additional date required")
    if any(a <= end and b >= start for a, b in periods.values()):
        raise ValueError("Coincident navigation requires direct fix retrieval")
    day = start.date().isoformat()
    if (RAW / "ais_stream" / f"ais_stream_{day}.csv").exists():
        raise ValueError("Coincident receiver file requires separate provenance review")
    csv = RAW / f"ais-{day}" / f"ais-{day}"
    archive = None
    fixes: list[Fix] = []
    if day in _DAYS:
        fixes, archive = _scan(csv, start, end, _DAYS[day])
        archive["regional_fixes"] = sum(
            covers(region, p.lon, p.lat)
            for p in fixes
            if -62 <= p.lon <= -45 and 45 <= p.lat <= 62
        )
    elif csv.exists():
        raise ValueError("New unverified daily AIS archive")
    peaks = []
    for candidate in window["candidates"]:
        x, y = candidate["peak_pixel_xy"]
        if not (0 <= x < w and 0 <= y < h):
            raise ValueError("Out-of-window peak")
        t = _clock(xml, y0 + y)
        point = locate(xml, y0 + y, x0 + x)
        if not covers(region, *point):
            raise ValueError("Peak outside regional boundary")
        result = _screen(t, point, fixes)
        if archive is None:
            result["status"] = "no_time_source"
        peaks.append(
            {
                "component": candidate["component"],
                "utc": utc_string(t),
                "coordinates": list(point),
                **result,
            }
        )
    return {
        "id": window["id"],
        "start": utc_string(start),
        "end": utc_string(end),
        "split": area["split"],
        "ais": archive,
        "peaks": peaks,
    }


def assess() -> tuple[Row, Row]:
    inputs = _evidence("hh_hv_development", DEVELOPMENT, RUN)
    release, _, _ = _release()
    region = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    if digest(region) != REGION:
        raise ValueError("Unexpected study area")
    areas = {w["id"]: w for w in release["areas"]}
    periods = _track_periods()
    rows = [
        _window(w, areas[w["id"]], region, periods)
        for w in inputs["windows"]
        if w["regime"] == "offshore"
    ]
    days = [r["ais"] for r in rows if r["ais"] is not None]
    peaks = [p for r in rows for p in r["peaks"]]
    if len(rows) != 8 or len(peaks) != 134 or len(days) != len(_DAYS):
        raise ValueError("Incomplete study")
    private = {
        "windows": rows,
        "track_periods": {
            k: [utc_string(a), utc_string(b)] for k, (a, b) in periods.items()
        },
        "archive_sha256": {k: v.sha256 for k, v in {**ARCHIVES, **TRACKS}.items()},
    }
    status = Counter(p["status"] for p in peaks)
    return {
        "schema": "tritoneye.hh_hv_offshore.v1",
        "status": "coverage_audit_only",
        "private_evidence_sha256": digest(private),
        "development_run": RUN,
        "amundsen_run": AMUNDSEN_RUN,
        "region_sha256": REGION,
        "policy": {
            "half_window_s": _SECONDS,
            "motion_speed_m_s": _SPEED_M_S,
            "radar_margin_m": _MARGIN_M,
        },
        "offshore_windows": len(rows),
        "offshore_candidates": len(peaks),
        "candidate_outcomes": dict(status),
        "mastertracks_checked": len(ARCHIVES) + len(TRACKS),
        "amundsen_intervals_checked": len(DAYS),
        "coincident_navigation_intervals": 0,
        "coincident_daily_ais_files": len(days),
        "coincident_receiver_days": 0,
        "daily_ais": {
            k: sum(d[k] for d in days)
            for k in (
                "file_rows",
                "time_window_rows",
                "invalid_time_window_fixes",
                "regional_fixes",
            )
        },
        "daily_ais_publisher_verified": False,
        "with_motion_compatible_brackets": sum(
            p["bracketing_tracks"] > 0 for p in peaks
        ),
        "verified_vessels": 0,
        "verified_negatives": 0,
        "labels_admitted": 0,
        "precision": None,
        "recall": None,
        "promotion_eligible": False,
        "operational_alerts": 0,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", type=Path, help="Compare a saved evaluation with a fresh replay"
    )
    args = parser.parse_args(argv)
    try:
        public, private = assess()
        key = digest(public)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Unexpected coverage results")
        for name, value in (("private", private), ("public_summary", public)):
            path = OUTPUT / key / (name + ".json")
            if args.verify:
                if read_metadata(path) != _json(value):
                    raise ValueError("Saved evidence differs")
            else:
                publish_once(path, _json(value))
        print(json.dumps({"run": key, "verified": bool(args.verify), **public}))
        return 0
    except (KeyError, ValueError, TypeError, OSError, IndexError, ET.ParseError) as exc:
        print(f"Offshore coverage audit incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
