"""NOAA daily AIS diagnostic. Keep all identity and position data offline."""

from __future__ import annotations

import base64
import csv
import hashlib
import importlib
import io
import json
import re
import zlib
from collections import defaultdict
from datetime import timedelta
from pathlib import Path
from typing import Any, BinaryIO

from shapely.geometry import shape

from agents import hh_hv_offshore as historic
from agents import phase8gb, phase8gb_screen, phase8gc_size
from agents.ais_validation import finite_number, valid_mmsi
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_timing import _time
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gf/noaa"
BASE = "https://noaaocm.blob.core.windows.net/ais/csv2/csv2026/"
REGISTER = "0e439e2633ad330a942a1c6c83592bac00d1240942f0334cdfc2c89833fa34ac"
DIAGNOSTIC = "1d17c8d2d277dfdd7c37aa270f202ad306d38ef67388d3e93bd5e6fa97814f59"
COMPRESSED = "8125f569c652fbd66ae266864686fe5951394e5a66821cdbfd0bde126ae075cd"
INDEX = "97127d72fd5935feadc5d8fe099d883211b2b465eec3ae9b11765d90467f9ad1"
PLAN = "9a14b0653ac04e9bcfb43e1615a7f2b5a7dc83a1741b08a2dfed363f5b873983"
DAYS = tuple(
    "2026-" + s
    for s in ("02-05", "02-06", "02-07", "02-22", "07-01", "07-08", "09-18", "09-22")
)


def _zstd() -> Any:
    # Python 3.14 ships the codec. Earlier versions may use backports.zstd.
    try:
        return importlib.import_module("compression.zstd")
    except ModuleNotFoundError:
        return importlib.import_module("backports.zstd")


def _targets() -> tuple[set[str], list[Row]]:
    contacts = phase8gc_size._supports()
    _, products, _ = phase8gb_screen._catalogue(phase8gb.ROOT)
    dates = {r["Id"]: r["ContentDate"] for r in products}
    leads = []
    for c in contacts:
        if c["moving"] and c["spans"] and c["displacement_moving"]:
            period = dates[c["id"]]
            leads.append(
                dict(
                    token=c["mmsi"],
                    start=_time(period["Start"]),
                    end=_time(period["End"]),
                )
            )
    wanted = {r["mmsi"] for r in contacts}
    if len(wanted) != 55 or len(contacts) != 85 or len(leads) != 6:
        raise ValueError("Changed traffic screen")
    return wanted, leads


def _scan(
    stream: BinaryIO, day: str, wanted: set[str], windows: list[Row]
) -> tuple[Row, list[Row]]:
    """Parse only selected attributes and retained fixes. Never log a source line."""
    if stream.readline(1024).rstrip(b"\r\n") != historic._HEADER:
        raise ValueError("Changed NOAA header")
    target = {m.encode("ascii") for m in wanted}
    day_bytes = day.encode()
    hits = []
    nearby = []
    pad = timedelta(seconds=historic._SECONDS)
    if windows:
        begin = min(_time(r["first_row_utc"]) for r in windows) - pad
        finish = max(_time(r["last_row_utc"]) for r in windows) + pad
        low, high = (t.strftime("%Y-%m-%d %H:%M:%S").encode() for t in (begin, finish))
    else:
        low, high = b"x", b""
    count = 0
    while batch := stream.readlines(4 * 1024**2):
        count += len(batch)
        for line in batch:
            if (
                line[9:10] != b","
                or line[10:20] != day_bytes
                or line[29:30] != b","
                or not line[:9].isdigit()
            ):
                raise ValueError("Unexpected NOAA identity or day format")
            hit = line[:9] in target
            if not hit and not low <= line[10:29] <= high:
                continue
            stamp = _time(line[10:29].decode("ascii"))
            if hit:
                fields = next(csv.reader([line.decode("latin1")], strict=True))
                if len(fields) != 17:
                    raise ValueError("Changed NOAA field count")
                imo = fields[8].strip().upper().removeprefix("IMO").strip()
                hits.append(
                    dict(
                        token=fields[0],
                        stamp=stamp,
                        imo=imo if re.fullmatch("[1-9][0-9]{6}", imo) else None,
                        length=finite_number(fields[12]),
                    )
                )
            if windows and begin <= stamp <= finish:
                parts = line.split(b",", 4)
                token = valid_mmsi(parts[0].decode("ascii"))
                x, y = float(parts[2]), float(parts[3])
                if token is None or not (-180 < x < 180 and -90 < y < 90):
                    raise ValueError("Invalid time-local fix")
                nearby.append(historic.Fix(token, stamp, x, y))
    if not count:
        raise ValueError("Empty daily file")
    screens = []
    for w in windows:
        pt = shape(w["footprint"]).centroid
        screens.append(
            historic._screen(_time(w["center_row_utc"]), (pt.x, pt.y), nearby)
        )
    return (
        dict(
            rows=count,
            windows=len(windows),
            time_local_fixes=len(nearby),
            nearby_pairs=sum(s["nearby_reports"] for s in screens),
            bracketing_pairs=sum(s["bracketing_tracks"] for s in screens),
        ),
        hits,
    )


def _notified(raw: bytes, hits: list[Row]) -> Row:
    """The NAFO vessel table is a current snapshot with no assignment dates."""
    table = json.loads(zlib.decompress(base64.b64decode(raw, validate=True), -15))
    columns = "cp|fs|radio|name|imo|ExtReference|stockAuths|lengthInM|motorMaxKw"
    if table["metaData"] != columns:
        raise ValueError("Different NAFO table layout")
    records = [s.split("~") for s in table["data"].split("|")]
    known = {h["imo"] for h in hits if h["imo"]}
    matches = sized = tokens = 0
    for r in records:
        if len(r) != 10 or r[-1] or (r[4] and not re.fullmatch("[0-9]{7}", r[4])):
            raise ValueError("Invalid NAFO vessel row")
        tokens += int(bool(r[4]))
        if r[4] in known:
            matches += 1
            sized += int((finite_number(r[7]) or 0) > 0)
    return dict(
        rows=len(records),
        rows_with_imo=tokens,
        matching_rows=matches,
        matching_rows_with_length=sized,
        dated_mmsi_assignments=0,
    )


def _matches(hits: list[Row], leads: list[Row]) -> Row:
    lengths: dict[str, set[float]] = defaultdict(set)
    imos: dict[str, set[str]] = defaultdict(set)
    for h in hits:
        if h["length"] is not None and h["length"] > 0:
            lengths[h["token"]].add(h["length"])
        if h["imo"]:
            imos[h["token"]].add(h["imo"])
    same = near = 0
    for lead in leads:
        subset = [
            r
            for r in hits
            if r["token"] == lead["token"] and r["stamp"].date() == lead["start"].date()
        ]
        same += int(bool(subset))
        pad = timedelta(seconds=historic._SECONDS)
        near += int(
            any(lead["start"] - pad <= r["stamp"] <= lead["end"] + pad for r in subset)
        )
    return dict(
        matching_rows=len(hits),
        matching_identities=len({h["token"] for h in hits}),
        motion_identities_matching_any_day=len(
            {h["token"] for h in hits} & {r["token"] for r in leads}
        ),
        identities_with_length=len(lengths),
        identities_with_imo_format=len(imos),
        identities_with_both_on_one_row=len(
            {h["token"] for h in hits if h["imo"] and (h["length"] or 0) > 0}
        ),
        conflicting_lengths=sum(len(v) > 1 for v in lengths.values()),
        multiple_imo_tokens=sum(len(v) > 1 for v in imos.values()),
        motion_brackets_matched_same_day=same,
        motion_brackets_matched_within_padding=near,
    )


def _inventory(root: Path) -> tuple[dict[str, Any], set[str]]:
    raw = read_metadata(root / "objects.json")
    index = read_metadata(root / "index.html")
    if (
        root.resolve() != root
        or hashlib.sha256(raw).hexdigest() != PLAN
        or hashlib.sha256(index).hexdigest() != INDEX
    ):
        raise ValueError("Changed file commitments")
    files: Row = json.loads(raw)
    available = set(re.findall(r'href="ais-(2026-\d\d-\d\d).csv.zst"', index.decode()))
    if sorted(files) != list(DAYS) or not set(files) <= available:
        raise ValueError("Changed daily selection")
    return files, available


def _verify(path: Path, meta: Row) -> str:
    if path.resolve() != path or path.stat().st_size != meta["size"]:
        raise ValueError("Missing or indirect NOAA file")
    check = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    with path.open("rb") as stream:
        while data := stream.read(1 << 20):
            sha.update(data)
            check.update(data)
    if base64.b64encode(check.digest()).decode() != meta["md5"]:
        raise ValueError("NOAA source checksum mismatch")
    return sha.hexdigest()


def screen(rows: list[Row], root: Path = ROOT, *, rebuild: bool = True) -> Row:
    files, available = _inventory(root)
    wanted, leads = _targets()
    days = {
        r["first_row_utc"][:10] for r in rows if r["first_row_utc"].startswith("2026-")
    }
    lead_dates = [c["start"].date().isoformat() for c in leads]
    if days | (set(lead_dates) & available) != set(DAYS):
        raise ValueError("Reassess the selected days")
    register = read_metadata(root.parent / "notified.txt")
    if hashlib.sha256(register).hexdigest() != REGISTER:
        raise ValueError("Changed NAFO snapshot")
    hashes = {day: _verify(root / (day + ".zst"), files[day]) for day in DAYS}
    # The inventory commits to filenames. The report keys entries by UTC date.
    if digest({day + ".zst": sha for day, sha in hashes.items()}) != COMPRESSED:
        raise ValueError("Changed NOAA archive")
    if not rebuild:
        cached: Row = json.loads(read_metadata(root / "diagnostic.json"))
        if cached["compressed_sha256"] != hashes or digest(cached) != DIAGNOSTIC:
            raise ValueError("Changed AIS diagnostic")
        return cached
    hits = []
    stats = {}
    codec = _zstd()
    for day in DAYS:
        windows = [r for r in rows if r["first_row_utc"][:10] == day]
        path = root / (day + ".zst")
        with io.BufferedReader(codec.open(path, "rb"), buffer_size=1048576) as stream:
            stats[day], match = _scan(stream, day, wanted, windows)
        hits.extend(match)
    aggregates = {k: sum(r[k] for r in stats.values()) for k in stats[DAYS[0]]}
    return dict(
        archive_days=len(available),
        available_through=max(available),
        files=len(files),
        compressed_bytes=sum(r["size"] for r in files.values()),
        compressed_sha256=hashes,
        file_counts_sha256=digest(stats),
        radar_window_totals={
            month: {
                k: sum(r[k] for d, r in stats.items() if d.startswith(month))
                for k in aggregates
                if k != "rows"
            }
            for month in ("2026-02", "2026-07")
        },
        total=aggregates,
        identities_checked=len(wanted),
        motion_brackets=len(leads),
        motion_brackets_on_available_days=sum(d in available for d in lead_dates),
        comparisons=_matches(hits, leads),
        nafo=_notified(register, hits),
        verified_assignments=0,
        independently_measured_lengths=0,
        labels_admitted=0,
    )
