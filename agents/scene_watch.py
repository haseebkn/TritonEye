#!/usr/bin/env python3
"""
Finds Sentinel-1 products eligible for an NL open-water AIS-subset experiment.
These metadata checks prioritize acquisitions; valid pixels and aligned AIS
are checked after processing. Eligibility does not establish a measurement,
vessel precision, overall recall or complete receiver coverage.

  1. VV/VH polarization (1SDV). The detector cannot use HH/HV, and over parts
     of this region HH/HV is all that is acquired -- see docs/DATA_SOURCES.md.
  2. Inside the study area.
  3. Locally recorded AIS in the acquisition window and footprint. The
     integrated live source cannot backfill gaps; other archives may exist.

CHEAP CHECKS FIRST. A source product is ~1.7 GB, so this orders the tests by
cost: catalogue metadata answers polarization and geometry for free, and the
local AIS archive answers coverage for free. Only a scene that passes all three
is worth downloading. Running the pipeline first and discovering afterwards that
no telemetry existed is how the earlier attempts were wasted.

Report archive overlap for both polarization pairs. Only the VV/VH detector
can be scheduled by agents.watch. Archive readability describes local files,
never receiver completeness or coverage at sea.

    python -m agents.scene_watch --days 12
    python -m agents.scene_watch --days 30 --json
"""

import argparse
import csv
import json
import os
import sys
from bisect import bisect_left, bisect_right
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache, partial
from operator import itemgetter
from typing import Any, Dict, List, Optional, Sequence, Tuple
from urllib.parse import urlparse

from agents.ais_validation import finite_number, parse_utc, valid_mmsi
from agents.artifacts import digest

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

CATALOGUE = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products"

# The detector is trained on VV/VH; HH/HV products carry a different scattering
# regime and are refused at ingest rather than relabelled.
REQUIRED_POLARIZATION = "1SDV"

# Matching window used throughout the pipeline for AIS/detection association.
AIS_WINDOW_MINUTES = 5


class SceneWatchUnavailable(RuntimeError):  # noqa: N818 - reads better
    """Raised when the catalogue cannot be queried."""


def _footprint_wkt(aoi_path: str) -> str:
    with open(aoi_path, "r", encoding="utf-8") as f:
        geom = json.load(f)["features"][0]["geometry"]
    ring = geom["coordinates"][0]
    return "POLYGON((" + ",".join(f"{x} {y}" for x, y in ring) + "))"


def search_acquisitions(
    aoi_path: str, days: int = 12, token: Optional[str] = None
) -> List[Dict[str, Any]]:
    """
    Returns recent IW GRDH products intersecting the AOI, newest first.

    Both polarizations are returned. HH/HV scenes are kept deliberately: the
    ratio of usable to unusable coverage is itself the finding recorded in
    docs/DATA_SOURCES.md, and hiding them here would make the constraint
    invisible at exactly the point someone is looking for a scene.
    """
    import requests

    from agents.acquisition import unique_acquisitions

    # Catalogue metadata is public. Authentication for a product download is
    # handled by ingest, after the independent data and detector checks.
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime(
        "%Y-%m-%dT%H:%M:%SZ"
    )
    area = _footprint_wkt(aoi_path)
    flt = (
        "Collection/Name eq 'SENTINEL-1' and contains(Name, 'IW_GRDH') "
        f"and OData.CSC.Intersects(area=geography'SRID=4326;{area}') "
        f"and ContentDate/Start ge {since}"
    )
    params: Dict[str, str] = {
        "$filter": flt,
        "$orderby": "ContentDate/Start desc",
        "$top": "200",
    }
    r = requests.get(
        CATALOGUE,
        params=params,
        headers=headers,
        timeout=90,
    )
    if r.status_code != 200:
        raise SceneWatchUnavailable(f"Catalogue query failed: HTTP {r.status_code}")

    # Each physical slice has its own footprint and identity. Preserve adjacent
    # slices/same-day passes, but do not count original/COG aliases twice.
    page = r.json()
    products = list(page.get("value", []))
    visited: set[str] = set()
    while page.get("@odata.nextLink"):
        next_link = page["@odata.nextLink"]
        parsed = urlparse(next_link)
        if (
            parsed.scheme != "https"
            or parsed.netloc != "catalogue.dataspace.copernicus.eu"
            or next_link in visited
            or len(visited) >= 100
        ):
            raise SceneWatchUnavailable("Invalid or cyclic catalogue pagination")
        visited.add(next_link)
        response = requests.get(next_link, headers=headers, timeout=90)
        if response.status_code != 200:
            raise SceneWatchUnavailable(
                f"Catalogue page failed: HTTP {response.status_code}"
            )
        page = response.json()
        products.extend(page.get("value", []))
    return unique_acquisitions(products)


@dataclass(frozen=True)
class AISWindow:
    """File access status is independent of actual AIS reception coverage."""

    rows: list[dict[str, str]]
    status: str

    def fingerprint(self) -> str:
        ordered = sorted(self.rows, key=lambda row: json.dumps(row, sort_keys=True))
        return digest(ordered)


@dataclass(frozen=True)
class _ArchiveDay:
    observations: list[tuple[datetime, dict[str, str]]]
    status: str


def _read_day(archive_dir: str, date: str) -> _ArchiveDay:
    """Discard a file's rows on read failure, retaining other readable files."""
    try:
        paths = sorted(
            os.path.join(archive_dir, name)
            for name in os.listdir(archive_dir)
            if name.startswith(f"ais_stream_{date}") and name.endswith(".csv")
        )
    except FileNotFoundError:
        return _ArchiveDay([], "missing")
    except OSError:
        return _ArchiveDay([], "unreadable")
    if not paths:
        return _ArchiveDay([], "missing")

    observations: list[tuple[datetime, dict[str, str]]] = []
    failed = 0
    for path in paths:
        batch: list[tuple[datetime, dict[str, str]]] = []
        try:
            with open(path, newline="", encoding="utf-8-sig") as stream:
                reader = csv.DictReader(stream, strict=True)
                required = {"timestamp", "mmsi", "lon", "lat"}
                if not required.issubset(reader.fieldnames or []):
                    raise csv.Error("Invalid AIS header")
                for row in reader:
                    t = parse_utc(row.get("timestamp", ""), allow_naive=True)
                    lon = finite_number(row.get("lon"))
                    lat = finite_number(row.get("lat"))
                    if (
                        t is None
                        or valid_mmsi(row.get("mmsi")) is None
                        or lon is None
                        or lat is None
                        or not -180 <= lon <= 180
                        or not -90 <= lat <= 90
                    ):
                        continue
                    values = {
                        key: value
                        for key, value in row.items()
                        if isinstance(key, str) and isinstance(value, str)
                    }
                    batch.append((t, values))
        except (OSError, UnicodeError, csv.Error):
            failed += 1
        else:
            observations.extend(batch)
    if failed == len(paths):
        return _ArchiveDay([], "unreadable")
    observations.sort(key=itemgetter(0))
    return _ArchiveDay(observations, "partial" if failed else "readable")


def _window(
    read_day: Callable[[str], _ArchiveDay],
    acquisition_iso: str | None,
    window_minutes: int,
) -> AISWindow:
    acq = parse_utc(acquisition_iso, allow_naive=True)
    if acq is None:
        return AISWindow([], "not_assessed")
    margin = timedelta(minutes=window_minutes)
    lo, hi = acq - margin, acq + margin
    rows: list[dict[str, str]] = []
    states: set[str] = set()
    day = lo.date()
    while day <= hi.date():
        block = read_day(day.isoformat())
        states.add(block.status)
        start = bisect_left(block.observations, lo, key=itemgetter(0))
        end = bisect_right(block.observations, hi, key=itemgetter(0))
        rows.extend(row for _, row in block.observations[start:end])
        day += timedelta(days=1)
    if states == {"readable"}:
        status = "readable" if rows else "empty"
    elif states.intersection({"readable", "partial"}):
        status = "partial"
    else:
        status = "unreadable" if "unreadable" in states else "missing"
    return AISWindow(rows, status)


def read_ais_window(
    archive_dir: str,
    acquisition_iso: str | None,
    window_minutes: int = AIS_WINDOW_MINUTES,
) -> AISWindow:
    """Fresh read for snapshotting. Do not reuse the discovery cache here."""
    return _window(partial(_read_day, archive_dir), acquisition_iso, window_minutes)


def ais_rows_near(
    archive_dir: str,
    acquisition_iso: str | None,
    window_minutes: int = AIS_WINDOW_MINUTES,
) -> List[Dict[str, str]]:
    """Valid rows only, preserving the list API used for version hashing."""
    return read_ais_window(archive_dir, acquisition_iso, window_minutes).rows


def ais_observations_near(
    archive_dir: str, acquisition_iso: str, window_minutes: int = AIS_WINDOW_MINUTES
) -> List[Tuple[float, float]]:
    return [
        (float(row["lon"]), float(row["lat"]))
        for row in ais_rows_near(archive_dir, acquisition_iso, window_minutes)
    ]


def within_footprint(
    positions: Sequence[Tuple[float, float]], footprint: Optional[Dict[str, Any]]
) -> List[Tuple[float, float]]:
    """
    Keeps only positions inside the product's imaged swath.

    `footprint` is the catalogue's GeoFootprint (GeoJSON). A missing or
    malformed footprint returns NOTHING rather than everything: claiming a
    scene is scorable when its swath is unknown is the failure this guards
    against, and it is far more expensive than missing an opportunity.
    """
    if not positions or not footprint:
        return []
    try:
        from shapely.geometry import Point, shape

        swath = shape(footprint)
    except Exception:
        return []
    if (
        swath.is_empty
        or not swath.is_valid
        or swath.geom_type not in ("Polygon", "MultiPolygon")
    ):
        return []
    return [p for p in positions if swath.covers(Point(p[0], p[1]))]


def aligned_positions(
    archive_dir: str, acquisition_iso: str
) -> List[Tuple[float, float]]:
    """(lon, lat) of vessels the evaluator itself would accept at acquisition time.

    Delegates to agents.association.aligned_ais so the watcher's notion of
    "usable AIS" cannot drift from the evaluator's again.
    """
    return _align_rows(ais_rows_near(archive_dir, acquisition_iso), acquisition_iso)


def _align_rows(
    rows: list[dict[str, str]], acquisition_iso: str
) -> list[tuple[float, float]]:
    import pandas as pd

    from agents.association import aligned_ais

    if not rows:
        return []
    aligned, _ = aligned_ais(pd.DataFrame(rows), acquisition_iso)
    return [
        (float(lon), float(lat)) for lon, lat in zip(aligned["lon"], aligned["lat"])
    ]


def water_eligible(
    positions: Sequence[Tuple[float, float]], cache_dir: str
) -> int | None:
    """
    Counts AIS positions the pipeline would treat as alert-eligible water.

    This watcher prioritizes open-water reference observations. The evaluator
    can also measure raw AIS-subset recall in coastal settings; this selection
    policy does not make harbour AIS intrinsically unsuitable for evaluation.

    Harbour water can be physically water and still fall in the 300 m coastal
    exclusion band. Municipal imagery controls confirm that the cached OSM
    polygon leaves St. John's basin and The Narrows open; the earlier diagnosis
    of an enclosed harbour was incorrect. Eligibility remains policy-dependent.

    None means the coastline could not be assessed. A count of zero means
    there were no qualifying positions.
    """
    if not positions:
        return 0
    try:
        from agents.landmask import LandMask
    except ImportError:
        return None

    lons = [p[0] for p in positions]
    lats = [p[1] for p in positions]
    pad = 0.25
    bounds = [min(lons) - pad, min(lats) - pad, max(lons) + pad, max(lats) + pad]
    try:
        mask = LandMask.for_footprint(bounds, source="osm", cache_dir=cache_dir)
        surfaces, _ = mask.classify(lons, lats)
    except Exception:
        return None
    return sum(1 for s in surfaces if s == "water")


def assess(
    products: Sequence[Dict[str, Any]], archive_dir: str, cache_dir: str
) -> List[Dict[str, Any]]:
    """
    Annotates each acquisition with why it is, or is not, scorable.

    Eligibility is a metadata precheck for an open-water experiment. Actual
    measurement additionally requires usable aligned AIS on valid SAR pixels.
    A precheck cannot certify that an evaluation will produce a measurement.

    The swath check is not optional. The recording envelope spans most of
    Atlantic Canada, so "AIS in the time window" almost always finds vessels
    somewhere. Without it this function reported 2026-09-22 and 2026-09-27 as
    scorable on the strength of 85 observations that were all OUTSIDE the
    footprint -- two downloads and two full pipeline runs that could only ever
    come back `scored: False`.
    """
    from shapely.geometry import Point

    from agents.acquisition import _complete_footprint, acquisition_start, product_id
    from agents.region import load_region

    out = []
    region = load_region()
    # Catalogue order is newest first. Three days suffice for all adjacent
    # slices and midnight boundaries. Each assessment starts with a fresh cache.
    read_day = lru_cache(maxsize=3)(partial(_read_day, archive_dir))
    for p in products:
        name = p["Name"]
        start = acquisition_start(p)
        usable_pol = f"_{REQUIRED_POLARIZATION}_" in name
        polarization = (
            "VV/VH" if usable_pol else "HH/HV" if "_1SDH_" in name else "unknown"
        )
        window = _window(read_day, start, AIS_WINDOW_MINUTES)
        # Use the same rows for both counts and alignment. Fresh reports
        # outside the swath do not establish reception in the study area.
        aligned = _align_rows(window.rows, start) if window.rows and start else []
        footprint = p.get("GeoFootprint")
        footprint_ok = _complete_footprint(footprint)
        on_swath = within_footprint(aligned, footprint) if footprint_ok else []
        positions = [pos for pos in on_swath if region.covers(Point(*pos))]
        in_water = water_eligible(positions, cache_dir) if positions else None
        shoreline = "not_assessed"
        if positions:
            shoreline = "assessed" if in_water is not None else "unavailable"

        if start is None:
            status = "not_assessed"
            detail = "missing or invalid acquisition time; acquisition time unavailable"
        elif window.status in {"missing", "unreadable", "partial"}:
            status = "archive_" + window.status
            detail = f"AIS archive {window.status} for the acquisition window"
        elif not window.rows:
            status = "no_reports"
            detail = "no recorded AIS in the +/-5 min window"
        elif not footprint_ok:
            status = "unknown_footprint"
            detail = "missing or invalid satellite footprint; imaged swath is unknown"
        elif not aligned:
            status = "unalignable"
            detail = (
                f"{len(window.rows)} AIS observations in the window, but none the "
                "evaluator can time-align (needs bracketing reports, or <=120 s "
                "with valid kinematics, or <=60 s)"
            )
        elif not positions:
            status = "outside_swath_or_region"
            detail = (
                f"{len(aligned)} time-aligned AIS vessels, but none "
                "inside the imaged swath and NL study area"
            )
        elif in_water is None:
            status = "shoreline_unavailable"
            detail = "shoreline eligibility is unavailable"
        elif not in_water:
            status = "no_open_water"
            detail = f"{len(positions)} AIS observations, none in alert-eligible water"
        else:
            status = "open_water_overlap"
            detail = f"{in_water} of {len(positions)} AIS obs in open water"

        try:
            selected_id = product_id(p.get("Id", ""))
        except ValueError:
            selected_id = None
        eligible = bool(selected_id and usable_pol and status == "open_water_overlap")
        if selected_id is None:
            reason = "missing or invalid satellite product ID"
        elif not usable_pol:
            reason = f"{polarization} - detector requires VV/VH. {detail}"
        else:
            reason = f"SCORABLE - {detail}" if eligible else detail
        readable = window.status not in {"missing", "unreadable"}
        out.append(
            {
                "product_id": selected_id,
                "acquired": start,
                "name": name,
                "polarization": polarization,
                "detector_supported": usable_pol,
                "ais_archive_status": window.status,
                "ais_window_sha256": window.fingerprint(),
                "ais_observations": len(window.rows) if readable else None,
                "ais_in_swath": (
                    len(positions) if readable and start and footprint_ok else None
                ),
                "ais_in_water": in_water,
                "shoreline_status": shoreline,
                "collection_status": status,
                "eligible": eligible,
                "scorable": eligible,
                "reason": reason,
            }
        )
    return out


def summarize(rows: Sequence[Dict[str, Any]]) -> Dict[str, int]:
    return {
        "total": len(rows),
        "vv_vh": sum(1 for r in rows if r["polarization"] == "VV/VH"),
        "hh_hv": sum(1 for r in rows if r["polarization"] == "HH/HV"),
        "scorable": sum(1 for r in rows if r["scorable"]),
    }


def main() -> None:
    base = os.path.abspath(os.path.join(os.path.dirname(__file__), ".."))
    ap = argparse.ArgumentParser(description="Find scorable Sentinel-1 acquisitions")
    ap.add_argument("--days", type=int, default=12, help="Look-back window.")
    ap.add_argument(
        "--aoi",
        default="eastern_newfoundland",
        help="AOI under configs/aois/ to search. Coastal AOIs carry most of "
        "this region's VV/VH coverage.",
    )
    ap.add_argument(
        "--archive-dir", default=os.path.join(base, "data", "raw", "ais_stream")
    )
    ap.add_argument("--json", action="store_true", help="Emit JSON for automation.")
    args = ap.parse_args()

    aoi = args.aoi if args.aoi.endswith(".geojson") else args.aoi + ".geojson"
    aoi_path = os.path.join(base, "configs", "aois", aoi)
    if not os.path.exists(aoi_path):
        print(f"AOI not found: {aoi_path}", file=sys.stderr)
        sys.exit(2)

    try:
        rows = assess(
            search_acquisitions(aoi_path, days=args.days),
            args.archive_dir,
            os.path.join(base, "data", "reference"),
        )
    except SceneWatchUnavailable as e:
        print(f"Cannot query the catalogue: {e}", file=sys.stderr)
        sys.exit(1)

    counts = summarize(rows)
    if args.json:
        print(json.dumps({"summary": counts, "acquisitions": rows}, indent=2))
    else:
        print(f"  {args.aoi}, last {args.days} days")
        print(
            f"    {counts['total']} acquisitions  "
            f"VV/VH {counts['vv_vh']}  HH/HV {counts['hh_hv']}  "
            f"SCORABLE {counts['scorable']}"
        )
        print()
        for r in rows:
            flag = "  >>" if r["scorable"] else "    "
            print(f"{flag} {r['acquired']}  {r['polarization']}  {r['reason']}")
        if counts["scorable"]:
            print("\n  Score one with:")
            for r in rows:
                if r["scorable"]:
                    print(
                        f"    python -m agents.pipeline --product-id {r['product_id']} "
                        f"--aoi {args.aoi}"
                    )
                    break
        else:
            print(
                "\n  No eligible VV/VH scene. Check archive and shoreline status. "
                "Historical observations require a separate source."
            )

    # Exit 0 when something is scorable, 3 when not, so a scheduled job can
    # branch on it without parsing text.
    sys.exit(0 if counts["scorable"] else 3)


if __name__ == "__main__":
    main()
