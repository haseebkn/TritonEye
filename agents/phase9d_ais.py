"""NOAA AccessAIS staging, GARFO permit corroboration, and track filtering."""

from __future__ import annotations

import base64
import csv
import hashlib
import io
import json
import math
import re
import time
from collections import Counter, defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

from shapely.geometry import Point, shape

from agents import phase8f_shore
from agents import phase8f_sources as src
from agents import phase8gb_screen as screen
from agents import phase8gf_ais as noaa
from agents import phase9d_sources as sources
from agents.ais_validation import valid_mmsi
from agents.artifacts import digest, sha256_file
from agents.navigation_timing import _time
from agents.phase9c_ais import GEOD
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json
from agents.track_geometry import boundary_distance_m, distance_m

Row = dict[str, Any]
PERMITS_URL = "https://apps-garfo.fisheries.noaa.gov/permits/data/permits_2026.csv"
EXTRACT_BOX = (-73.5, 39.6, -67.5, 44.5)
PER_PASS_CAP = 30
STUDY_CAP = 600
SPACING_M = 8000.0
COMPETITOR_RADIUS_M = 1000.0
COMPETITOR_WINDOW_S = 180.0
EXTRACT_PAD_S = 300
SIZE_BINS = ("5to14", "15to24", "25to49", "50plus")


def normalize_name(name: str) -> str:
    cleaned = re.sub(r"^\s*(F/?V|M/?V|S/?V)\s+", "", name.upper())
    return re.sub(r"[^A-Z0-9]", "", cleaned)


def size_bin(length_m: float) -> str | None:
    if not 5.0 <= length_m <= 400.0:
        return None
    if length_m < 15.0:
        return "5to14"
    if length_m < 25.0:
        return "15to24"
    if length_m < 50.0:
        return "25to49"
    return "50plus"


def load_permits(*, online: bool) -> tuple[dict[str, list[float]], Row]:
    """Snapshot NOAA GARFO permit records once locally (kept private/git-ignored)."""
    csv_path = sources.ROOT / "permits_2026.csv"
    receipt_path = sources.ROOT / "permits_receipt.json"
    if not csv_path.exists() or not receipt_path.exists():
        if not online:
            raise ValueError("Missing cached GARFO permits snapshot")
        sources.ROOT.mkdir(parents=True, exist_ok=True)
        req = Request(PERMITS_URL, headers={"User-Agent": "tritoneye-phase9d"})
        with urlopen(req, timeout=120) as resp:
            raw = resp.read()
        if not csv_path.exists():
            publish_once(csv_path, raw)
        receipt = dict(
            url=PERMITS_URL,
            bytes=len(raw),
            sha256=hashlib.sha256(raw).hexdigest(),
        )
        if not receipt_path.exists():
            publish_once(receipt_path, _json(receipt))

    receipt = json.loads(read_metadata(receipt_path))
    if sha256_file(csv_path) != receipt["sha256"]:
        raise ValueError("GARFO permits CSV checksum mismatch")

    fleet: dict[str, list[float]] = defaultdict(list)
    seen: set[tuple[str, str]] = set()
    sizes: Counter[str] = Counter()
    with csv_path.open(encoding="latin1", newline="") as stream:
        for row in csv.DictReader(stream):
            hull = (row.get("HULL ID") or "").strip()
            vname = (row.get("VESSEL NAME") or "").strip()
            raw_len = (row.get("LENGTH") or "").strip()
            key = (hull, vname)
            if (
                not vname
                or key in seen
                or not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", raw_len)
            ):
                continue
            seen.add(key)
            metres = float(raw_len) * 0.3048
            if metres <= 0:
                continue
            fleet[normalize_name(vname)].append(metres)
            sizes[
                (
                    "under_15m"
                    if metres < 15
                    else ("15_to_25m" if metres < 25 else "25m_and_over")
                )
            ] += 1

    unique_names = sum(len(v) == 1 for v in fleet.values())
    meta = dict(
        url=receipt["url"],
        bytes=receipt["bytes"],
        sha256=receipt["sha256"],
        distinct_hulls_with_length=sum(sizes.values()),
        unique_normalized_names=unique_names,
        by_length_band=dict(sorted(sizes.items())),
    )
    return dict(fleet), meta


def is_permit_corroborated(
    vessel_name: str, ais_length_m: float, fleet: dict[str, list[float]]
) -> bool:
    matches = fleet.get(normalize_name(vessel_name))
    if not matches or len(matches) != 1:
        return False
    permit_m = matches[0]
    return abs(ais_length_m - permit_m) <= max(2.0, 0.10 * permit_m)


def _download_and_extract_day(
    day: str, slices: list[Row], *, online: bool
) -> tuple[Path | None, Row]:
    """Stream-download one NOAA .csv.zst, verify MD5/size, extract local box/time rows,
    and remove the temporary archive so disk footprint stays bounded.
    """
    extract_dir = sources.ROOT / "noaa/extracts"
    receipt_dir = sources.ROOT / "noaa/receipts"
    extract_path = extract_dir / f"{day}.csv"
    receipt_path = receipt_dir / f"{day}.json"

    if receipt_path.exists():
        receipt: Row = json.loads(read_metadata(receipt_path))
        if receipt.get("failure"):
            return None, receipt
        if not extract_path.exists():
            raise ValueError(f"Missing cached AIS extract for {day}")
        if sha256_file(extract_path) != receipt["extract_sha256"]:
            raise ValueError(f"AIS extract checksum mismatch for {day}")
        return extract_path, receipt

    if not online:
        raise ValueError(f"Missing cached NOAA AIS receipt for {day}")

    extract_dir.mkdir(parents=True, exist_ok=True)
    receipt_dir.mkdir(parents=True, exist_ok=True)
    year = day[:4]
    url = f"https://noaaocm.blob.core.windows.net/ais/csv2/csv{year}/ais-{day}.csv.zst"
    tmp_path = receipt_dir / f"ais-{day}.csv.zst.partial"
    if tmp_path.exists():
        tmp_path.unlink()

    windows: list[tuple[bytes, bytes]] = []
    for rec in slices:
        mid = _time(src.candidate(rec)["midpoint_utc"])
        lo = (mid - timedelta(seconds=EXTRACT_PAD_S)).strftime("%Y-%m-%d %H:%M:%S")
        hi = (mid + timedelta(seconds=EXTRACT_PAD_S)).strftime("%Y-%m-%d %H:%M:%S")
        windows.append((lo.encode("ascii"), hi.encode("ascii")))
    min_t = min(w[0] for w in windows)
    max_t = max(w[1] for w in windows)
    w_lon, s_lat, e_lon, n_lat = EXTRACT_BOX

    try:
        req = Request(url, headers={"User-Agent": "tritoneye-phase9d"})
        md5 = hashlib.md5(usedforsecurity=False)
        sha = hashlib.sha256()
        total_bytes = 0
        expected_len: str | None = None
        expected_md5: str | None = None
        etag = ""
        for attempt in range(3):
            md5 = hashlib.md5(usedforsecurity=False)
            sha = hashlib.sha256()
            total_bytes = 0
            try:
                with urlopen(req, timeout=300) as resp:
                    expected_len = resp.headers.get("Content-Length")
                    expected_md5 = resp.headers.get("Content-MD5")
                    etag = (resp.headers.get("ETag") or "").strip('"')
                    with tmp_path.open("wb") as out:
                        while chunk := resp.read(1 << 20):
                            out.write(chunk)
                            md5.update(chunk)
                            sha.update(chunk)
                            total_bytes += len(chunk)
                break
            except (URLError, OSError):
                if attempt == 2:
                    raise
                time.sleep(2 * (attempt + 1))
        if expected_len is not None and total_bytes != int(expected_len):
            raise ValueError("NOAA download byte-count mismatch")
        actual_md5 = base64.b64encode(md5.digest()).decode("ascii")
        if expected_md5 and actual_md5 != expected_md5:
            raise ValueError("NOAA download Content-MD5 mismatch")

        codec = noaa._zstd()
        total_rows = 0
        kept_rows = 0
        ext_sha = hashlib.sha256()
        tmp_csv = extract_dir / f"{day}.csv.partial"
        if tmp_csv.exists():
            tmp_csv.unlink()
        with (
            io.BufferedReader(codec.open(tmp_path, "rb"), buffer_size=1 << 20) as src_f,
            tmp_csv.open("wb") as dst_f,
        ):
            header = src_f.readline()
            if not header:
                raise ValueError("Empty NOAA CSV")
            cols = [
                c.strip().lower() for c in header.decode("latin1").strip().split(",")
            ]
            required_cols = {
                "mmsi",
                "base_date_time",
                "longitude",
                "latitude",
                "sog",
                "cog",
                "vessel_name",
                "length",
                "transceiver",
            }
            if not required_cols <= set(cols):
                raise ValueError(f"Unexpected NOAA columns: {cols}")
            dst_f.write(header)
            ext_sha.update(header)
            lon_idx = cols.index("longitude")
            lat_idx = cols.index("latitude")
            time_idx = cols.index("base_date_time")
            fast_layout = time_idx == 1 and lon_idx == 2 and lat_idx == 3

            while batch := src_f.readlines(4 << 20):
                total_rows += len(batch)
                for line in batch:
                    if fast_layout:
                        stamp = line[10:29]
                        if not min_t <= stamp <= max_t:
                            continue
                        if not any(lo <= stamp <= hi for lo, hi in windows):
                            continue
                        parts = line.split(b",", 4)
                        try:
                            lon = float(parts[2])
                            lat = float(parts[3])
                        except (IndexError, ValueError):
                            continue
                    else:
                        fields = next(csv.reader([line.decode("latin1")]))
                        stamp = fields[time_idx][:19].encode("ascii")
                        if not any(lo <= stamp <= hi for lo, hi in windows):
                            continue
                        try:
                            lon = float(fields[lon_idx])
                            lat = float(fields[lat_idx])
                        except ValueError:
                            continue
                    if w_lon <= lon <= e_lon and s_lat <= lat <= n_lat:
                        dst_f.write(line)
                        ext_sha.update(line)
                        kept_rows += 1
        tmp_csv.replace(extract_path)
        receipt = dict(
            day=day,
            url=url,
            etag=etag,
            daily_bytes=total_bytes,
            daily_md5=actual_md5,
            daily_sha256=sha.hexdigest(),
            total_rows=total_rows,
            extract_rows=kept_rows,
            extract_bytes=extract_path.stat().st_size,
            extract_sha256=ext_sha.hexdigest(),
            failure=None,
        )
        publish_once(receipt_path, _json(receipt))
        return extract_path, receipt
    except (HTTPError, URLError, OSError, ValueError) as exc:
        receipt = dict(
            day=day,
            url=url,
            failure=type(exc).__name__,
            detail=str(exc)[:160],
        )
        publish_once(receipt_path, _json(receipt))
        return None, receipt
    finally:
        if tmp_path.exists():
            tmp_path.unlink()


def stage_ais(
    selected_passes: list[Row], *, online: bool
) -> tuple[dict[str, Path], Row]:
    """Download/verify daily NOAA AIS extracts for all selected pass dates."""
    by_day: dict[str, list[Row]] = defaultdict(list)
    for item in selected_passes:
        by_day[item["utc_date"]].extend(item["slices"])

    extracts: dict[str, Path] = {}
    receipts: dict[str, Row] = {}
    failures: dict[str, str] = {}
    for idx, day in enumerate(sorted(by_day), 1):
        path, rec = _download_and_extract_day(day, by_day[day], online=online)
        receipts[day] = rec
        if path is None:
            failures[day] = str(rec.get("failure", "unknown"))
        else:
            extracts[day] = path
        if online:
            print(
                f"NOAA AIS day {idx}/{len(by_day)}: "
                f"rows={rec.get('total_rows', 0)} extract={rec.get('extract_rows', 0)} "
                f"failure={rec.get('failure')}",
                flush=True,
            )

    summary = dict(
        selected_days=len(by_day),
        acquired_days=len(extracts),
        failed_days=len(failures),
        failure_reasons=dict(sorted(Counter(failures.values()).items())),
        daily_compressed_bytes=sum(
            int(r.get("daily_bytes", 0))
            for r in receipts.values()
            if not r.get("failure")
        ),
        total_rows_scanned=sum(
            int(r.get("total_rows", 0))
            for r in receipts.values()
            if not r.get("failure")
        ),
        extract_rows_total=sum(
            int(r.get("extract_rows", 0))
            for r in receipts.values()
            if not r.get("failure")
        ),
        extract_bytes_total=sum(
            int(r.get("extract_bytes", 0))
            for r in receipts.values()
            if not r.get("failure")
        ),
        receipts_sha256=digest(receipts),
        extracts_sha256=digest(
            {d: receipts[d]["extract_sha256"] for d in sorted(extracts)}
        ),
    )
    return extracts, summary


def estimate_track(track: list[Row], hit: Row) -> tuple[Row | None, str]:
    """Apply Phase 9D track-quality gates (matching Phase 9C) with explicit reason."""
    mid = _time(hit["midpoint_utc"])
    start, end = (_time(hit[k]) for k in ("start_utc", "end_utc"))
    window_rows = [
        r for r in track if abs((r["t"] - mid).total_seconds()) <= EXTRACT_PAD_S
    ]
    left = [r for r in window_rows if r["t"] <= start]
    right = [r for r in window_rows if r["t"] >= end]
    if not left or not right:
        return None, "no_bracket"
    a, b = left[-1], right[0]
    dt = (b["t"] - a["t"]).total_seconds()
    if not 0 < dt <= 120:
        return None, "bracket_gap"
    if len({r["t"] for r in window_rows}) != len(window_rows):
        return None, "duplicate_timestamp"
    for key in ("vessel_name", "length", "transceiver"):
        if not a[key] or len({r[key] for r in window_rows}) != 1:
            return None, f"inconsistent_{key}"
    try:
        length = float(a["length"])
    except ValueError:
        return None, "invalid_length"
    sbin = size_bin(length)
    if sbin is None:
        return None, "length_out_of_range"
    if a["transceiver"] not in ("A", "B"):
        return None, "invalid_transceiver"
    az, _, metres = GEOD.inv(*a["xy"], *b["xy"])
    speed = metres / dt
    if not 1.0 <= speed <= 12.0:
        return None, "speed_out_of_range"
    errors: list[float] = []
    for r in window_rows:
        if not a["t"] <= r["t"] <= b["t"]:
            continue
        if not r["cog"] or not r["sog"]:
            return None, "missing_kinematics"
        try:
            cog, knots = float(r["cog"]), float(r["sog"])
        except ValueError:
            return None, "invalid_kinematics"
        if not 0.0 <= cog < 360.0 or not 0.0 <= knots < 60.0:
            return None, "kinematics_out_of_range"
        vel = knots * 1852.0 / 3600.0
        errors.append(
            math.hypot(
                speed - vel * math.cos(math.radians(cog - az)),
                vel * math.sin(math.radians(cog - az)),
            )
        )
        pos = GEOD.fwd(
            a["xy"][0], a["xy"][1], az, (r["t"] - a["t"]).total_seconds() * speed
        )
        if distance_m(*pos[:2], *r["xy"]) > 25.0:
            return None, "geodesic_deviation"
    if max(errors) > 0.5:
        return None, "velocity_error"
    lon, lat, _ = GEOD.fwd(
        a["xy"][0], a["xy"][1], az, (mid - a["t"]).total_seconds() * speed
    )
    w, s, e, n = sources.BOX
    if not (w < lon < e and s < lat < n):
        return None, "outside_box"
    foot = hit["catalogue_record"]["GeoFootprint"]
    if not shape(foot).contains(Point(lon, lat)):
        return None, "outside_footprint"
    if boundary_distance_m(foot, lon, lat) <= 20000.0:
        return None, "slice_edge"
    return (
        dict(
            lon=lon,
            lat=lat,
            speed=speed,
            heading=az,
            origin=a["xy"],
            t0=a["base_date_time"],
            duration_s=dt,
            velocity_error=max(errors),
            reported_length_m=length,
            size_bin=sbin,
            transceiver=a["transceiver"],
            vessel_name=a["vessel_name"],
        ),
        "",
    )


def subregion_of(lon: float, lat: float) -> str:
    pt = Point(lon, lat)
    if sources.GULF_LL.contains(pt):
        return "gulf_of_maine"
    if sources.SOUTH_LL.contains(pt):
        return "south_of_new_england"
    return "other_in_box"


def screen_candidates(
    selected_passes: list[Row],
    extracts: dict[str, Path],
    fleet: dict[str, list[float]],
    guards: screen._Guards,
    anchors: list[list[float]],
) -> tuple[list[Row], Row]:
    """Screen all AIS tracks across the 20 passes (before greedy cap & native check)."""
    stats: Counter[str] = Counter()
    rejects: Counter[str] = Counter()
    pre_shore: list[Row] = []

    for item in selected_passes:
        day = item["utc_date"]
        path = extracts.get(day)
        if path is None:
            continue
        tracks: dict[str, list[Row]] = defaultdict(list)
        with path.open(encoding="latin1", newline="") as stream:
            for row in csv.DictReader(stream, strict=True):
                norm_row = {k.strip().lower(): v for k, v in row.items()}
                stamp = _time(norm_row["base_date_time"])
                tracks[norm_row["mmsi"]].append(
                    dict(
                        norm_row,
                        t=stamp,
                        xy=[float(norm_row["longitude"]), float(norm_row["latitude"])],
                    )
                )
        for tr in tracks.values():
            tr.sort(key=lambda r: r["t"])

        for rec in item["slices"]:
            hit = src.candidate(rec)
            mid = _time(hit["midpoint_utc"])
            nearby = [
                (m, r["xy"])
                for m, tr in tracks.items()
                for r in tr
                if abs((r["t"] - mid).total_seconds()) <= COMPETITOR_WINDOW_S
            ]
            for mmsi, tr in tracks.items():
                if not valid_mmsi(mmsi):
                    rejects["invalid_mmsi"] += 1
                    continue
                match, reason = estimate_track(tr, hit)
                if match is None:
                    rejects[reason] += 1
                    continue
                stats["stable"] += 1
                if any(
                    other != mmsi
                    and distance_m(p[0], p[1], match["lon"], match["lat"])
                    <= COMPETITOR_RADIUS_M
                    for other, p in nearby
                ):
                    rejects["competitor"] += 1
                    continue
                centre = screen._point(match["lon"], match["lat"])
                if (
                    screen._distance(guards.areas, centre) <= 40000.0
                    or screen._distance(guards.anchors, centre) <= 50000.0
                    or any(
                        distance_m(match["lon"], match["lat"], p[0], p[1]) <= 50000.0
                        for p in anchors
                    )
                ):
                    rejects["protected_or_prior_anchor"] += 1
                    continue
                corroborated = is_permit_corroborated(
                    match["vessel_name"], match["reported_length_m"], fleet
                )
                ship_hash = digest(mmsi)
                token = digest(["phase9d.v1", "target", hit["product_id"], ship_hash])
                # Drop raw vessel_name immediately after corroboration check.
                clean = {k: v for k, v in match.items() if k != "vessel_name"}
                pre_shore.append(
                    dict(
                        clean,
                        token=token,
                        ship=ship_hash,
                        orbit=item["orbit"],
                        platform=item["platform"],
                        season=item["season"],
                        subregion=subregion_of(match["lon"], match["lat"]),
                        permit_corroborated=corroborated,
                        candidate=hit,
                        archive=item["archives"][rec["Id"]],
                    )
                )

    qualified: list[Row] = []
    if pre_shore:
        points = [(r["lon"], r["lat"]) for r in pre_shore]
        for row, (on_land, shore_m) in zip(
            pre_shore, phase8f_shore.clearance(points, cap=1200), strict=True
        ):
            if on_land or shore_m < 1000.0:
                rejects["shore"] += 1
            else:
                qualified.append(dict(row, shore_m=int(shore_m)))

    qualified.sort(key=lambda r: r["token"])
    audit = dict(
        stable_tracks=stats["stable"],
        pre_shore_isolated=len(pre_shore),
        qualified_pre_cap=len(qualified),
        qualified_by_size_bin=dict(
            sorted(Counter(r["size_bin"] for r in qualified).items())
        ),
        rejections=dict(sorted(rejects.items())),
        qualified_sha256=digest(qualified),
    )
    return qualified, audit


def greedy_select(
    candidates: list[Row],
    *,
    validator: Any = None,
) -> tuple[list[Row], dict[str, int]]:
    """Deterministic greedy selection in canonical token order.

    Enforces: 1 window per distinct transmitter across all 20 passes, >8 km
    within-pass spacing, per-pass cap (30), study cap (600), and optional
    native forecast/storage validation before accepting a target.
    """
    ordered = sorted(candidates, key=lambda r: r["token"])
    accepted: list[Row] = []
    seen_ships: set[str] = set()
    by_orbit: dict[str, list[Row]] = defaultdict(list)
    dropped: Counter[str] = Counter()

    for row in ordered:
        if len(accepted) >= STUDY_CAP:
            dropped["study_cap"] += 1
            continue
        if row["ship"] in seen_ships:
            dropped["same_transmitter"] += 1
            continue
        orbit_rows = by_orbit[row["orbit"]]
        if len(orbit_rows) >= PER_PASS_CAP:
            dropped["pass_cap"] += 1
            continue
        if any(
            distance_m(row["lon"], row["lat"], prev["lon"], prev["lat"]) <= SPACING_M
            for prev in orbit_rows
        ):
            dropped["spacing"] += 1
            continue
        if validator is not None:
            validated, reason = validator(row)
            if validated is None:
                dropped[reason or "native_ineligible"] += 1
                continue
            row = validated
        accepted.append(row)
        seen_ships.add(row["ship"])
        orbit_rows.append(row)

    return accepted, dict(sorted(dropped.items()))
