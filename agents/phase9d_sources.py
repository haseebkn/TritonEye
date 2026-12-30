"""Phase 9D public metadata, prior-use clearance, and deterministic 20-pass draw.

Never downloads or opens Sentinel-1 measurement tiles. Reads only Copernicus
OData catalogue pages, public S3 listings and XML annotations, NOAA daily AIS
index listings, and existing local prior-use records.
"""

from __future__ import annotations

import json
import os
import re
import shutil
from collections import Counter
from http.client import HTTPException
from pathlib import Path
from typing import Any
from urllib.parse import quote
from urllib.request import Request, urlopen

from pyproj import Transformer
from shapely.geometry import Polygon, box, shape
from shapely.ops import transform, unary_union

from agents import (
    navigation_intake as intake,
)
from agents import (
    phase8a_sources,
    phase8e_cohort,
    phase8f,
    phase8ga,
    phase8gc_archive,
    phase9b_acquire,
    phase9b_inventory,
)
from agents import phase8f_sources as src
from agents import phase8gb_screen as screen
from agents.acquisition import unique_acquisitions
from agents.artifacts import REPO_ROOT, digest
from agents.phase8e_screen import _orbit
from agents.phase8gd_exposure import UUID
from agents.public_cache import PublicCache, publish_once, read_metadata
from agents.public_navigation import AREA, _json

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase9d"
PROTOCOL = REPO_ROOT / "docs/PHASE9D.md"
PROTOCOL_SHA256_LF = "c8960c56ed7bc69db199185554238070def0b1d29408017ab345de75bcff145b"
BOX = (-73.0, 40.1, -68.0, 44.0)
BOX_POLY = box(*BOX)
TO_M = Transformer.from_crs(4326, 5070, always_xy=True).transform
GULF_LL = Polygon(
    [(-70.2, 42.2), (-70.2, 42.9), (-69.2, 43.5), (-68.0, 43.8), (-68.0, 42.2)]
)
SOUTH_LL = Polygon(
    [(-73.0, 40.1), (-72.6, 40.6), (-71.0, 41.1), (-68.0, 40.9), (-68.0, 40.1)]
)
GULF_M = transform(TO_M, GULF_LL)
SOUTH_M = transform(TO_M, SOUTH_LL)
OPEN_US_M = unary_union([GULF_M, SOUTH_M])
MIN_OPEN_KM2 = 1000.0
SEASON_QUOTAS: dict[str, int] = {"apr_sep": 16, "oct_mar": 4}
QUARTERS: tuple[tuple[str, str], ...] = (
    ("2025-01-01", "2025-04-01"),
    ("2025-04-01", "2025-07-01"),
    ("2025-07-01", "2025-10-01"),
    ("2025-10-01", "2026-01-01"),
    ("2026-01-01", "2026-04-01"),
    ("2026-04-01", "2026-07-01"),
    ("2026-07-01", "2026-10-01"),
)
NOAA_YEARS = (2025, 2026)
BANDS = ("HH", "HV")
_ARCHIVE_ALLOWED = re.compile(
    r"listing\.json|annotation/(?:iw-h[hv]|calibration/calibration-iw-h[hv])\.xml"
    r"|directory/iw-h[hv]/\d+-\d+\.bin"
)


def season_of(utc_date: str) -> str:
    month = int(utc_date[5:7])
    return "apr_sep" if 4 <= month <= 9 else "oct_mar"


def pass_token(season: str, orbit: str) -> str:
    return digest(["phase9d.v1", "pass", season, orbit])


def check_staging() -> None:
    """Confirm no Sentinel-1 measurement files or unexpected items exist in ROOT."""
    if not ROOT.exists():
        return
    if ROOT.resolve() != ROOT:
        raise ValueError("Indirect Phase 9D study path")
    allowed_top = {
        "catalogue",
        "archive",
        "noaa",
        "permits_2026.csv",
        "permits_receipt.json",
        "safe_checks.json",
        "roster.json",
    }
    for item in ROOT.iterdir():
        if item.resolve() != item or item.name not in allowed_top:
            raise ValueError(f"Unexpected file in Phase 9D metadata root: {item.name}")
    archive = ROOT / "archive"
    if archive.exists():
        for path in archive.rglob("*"):
            rel = path.relative_to(archive)
            if path.resolve() != path or (
                path.is_file()
                and (
                    len(rel.parts) < 3
                    or not _ARCHIVE_ALLOWED.fullmatch("/".join(rel.parts[2:]))
                )
            ):
                raise ValueError(
                    f"Unplanned file in Phase 9D archive: {rel.as_posix()}"
                )
    noaa_dir = ROOT / "noaa"
    if noaa_dir.exists():
        allowed_noaa = re.compile(
            r"index_202[56]\.html|extracts/202[56]-\d\d-\d\d\.csv"
            r"|receipts/202[56]-\d\d-\d\d\.json"
        )
        for path in noaa_dir.rglob("*"):
            rel = path.relative_to(noaa_dir)
            if path.resolve() != path or (
                path.is_file() and not allowed_noaa.fullmatch(rel.as_posix())
            ):
                raise ValueError(f"Unplanned file in Phase 9D noaa: {rel.as_posix()}")


def noaa_available_days(*, online: bool) -> tuple[set[str], dict[str, str]]:
    """Fetch or load cached NOAA daily AIS index listings for 2025 and 2026."""
    folder = ROOT / "noaa"
    days: set[str] = set()
    hashes: dict[str, str] = {}
    for year in NOAA_YEARS:
        path = folder / f"index_{year}.html"
        if not path.exists():
            if not online:
                raise ValueError(f"Missing cached NOAA index for {year}")
            url = f"https://noaaocm.blob.core.windows.net/ais/csv2/csv{year}/index.html"
            req = Request(url, headers={"User-Agent": "tritoneye-phase9d"})
            with urlopen(req, timeout=60) as resp:
                raw = resp.read()
            publish_once(path, raw)
        body = read_metadata(path, 8 * 1024**2)
        hashes[str(year)] = digest(body.decode("utf-8", "replace"))
        found = set(
            re.findall(
                rf"ais-({year}-\d\d-\d\d)\.csv\.zst", body.decode("utf-8", "replace")
            )
        )
        if not found:
            raise ValueError(f"Empty NOAA index for {year}")
        days.update(found)
    return days, hashes


def catalogue(*, online: bool) -> tuple[list[Row], Row]:
    """Query or replay online non-COG IW GRDH HH/HV slices over New England."""
    cache = PublicCache(ROOT / "catalogue", offline=not online)
    w, s, e, n = BOX
    ring = f"{w} {s},{e} {s},{e} {n},{w} {n},{w} {s}"
    raw_rows: list[Row] = []
    pages = 0
    for start, end in QUARTERS:
        skip = 0
        while True:
            query = (
                "Collection/Name eq 'SENTINEL-1' and contains(Name,'IW_GRDH_1SDH') "
                "and not contains(Name,'_COG') "
                f"and ContentDate/Start ge {start}T00:00:00.000Z "
                f"and ContentDate/Start lt {end}T00:00:00.000Z "
                f"and OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(({ring}))')"
            )
            url = (
                "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter="
                + quote(query, safe="'")
                + "&$select=Id,Name,Online,GeoFootprint,ContentDate"
                + f"&$orderby=ContentDate/Start&$top=1000&$skip={skip}&$count=true"
            )
            page = json.loads(cache.fetch(url))
            pages += 1
            batch = page["value"]
            raw_rows.extend(batch)
            skip += 1000
            if skip >= page["@odata.count"]:
                break
    unique = [
        r
        for r in unique_acquisitions(raw_rows)
        if r["Online"] and "_COG." not in r["Name"]
    ]
    unique.sort(key=lambda r: (r["ContentDate"]["Start"], r["Id"]))
    meta = dict(
        box=list(BOX),
        quarters=[list(q) for q in QUARTERS],
        pages=pages,
        page_sha256=[r["sha256"] for r in cache.receipts],
        raw_records=len(raw_rows),
        online_non_cog_slices=len(unique),
    )
    return unique, meta


def prior_use(
    aliases: dict[str, str],
) -> tuple[dict[str, set[str]], screen._Guards, list[list[float]], Row]:
    """Refresh prior-use clearance across Phases 1-9C, 7 roots, watch & supplement."""
    check_staging()
    region = shape(json.loads(AREA.read_bytes())["features"][0]["geometry"])
    guards, protection = screen._guards(region)

    by_source: dict[str, set[str]] = {
        "phase1_8g_guards": set(guards.orbits),
        "phase8f_examined": set(),
        "phase8gc_winter": set(),
        "phase9b_exposed": set(),
        "phase9c_exposed": set(),
        "watch_attempts": set(),
        "roots_and_supplement": set(),
    }

    _, examined = phase8f.frozen(src.ROOT)
    for row in examined:
        by_source["phase8f_examined"].add(_orbit(row["candidate"]["acquisition_group"]))

    winter = phase8gc_archive._selection()
    for row in winter:
        by_source["phase8gc_winter"].add(_orbit(row["group"]))

    p9b = phase9b_acquire.roster()
    for row in p9b["entries"]:
        by_source["phase9b_exposed"].add(row["orbit"])

    p9c_path = REPO_ROOT / "data/research/phase9c/roster.json"
    p9c = json.loads(read_metadata(p9c_path, 64 * 1024**2))
    for row in p9c["entries"]:
        by_source["phase9c_exposed"].add(row["orbit"])

    anchors: list[list[float]] = [list(p) for p in phase8e_cohort._prior(src.ROOT)]
    anchors.extend(list(r["centre_lon_lat"]) for r in p9b["entries"])
    anchors.extend(list(r["center_lon_lat"]) for r in winter)
    anchors.extend(list(pt) for pt in phase9b_inventory._development())
    for row in examined:
        t = row["forecast"]["timing"]
        anchors.append([t["lon"], t["lat"]])
    # Keep non-New-England Phase 9C GPS/near-prior anchors in prior_anchors too.
    for row in p9c["entries"]:
        if row["group"] != "ais":
            anchors.append([row["lon"], row["lat"]])

    supplement = phase9b_inventory._supplement()
    denied: set[str] = set()
    watch: dict[str, str] = {}
    watch_attempted = 0

    def visit(name: str, bucket: str) -> None:
        if len(name) >= 10 and "S1" in name.upper():
            for m in phase8a_sources._NAME.finditer(name.upper()):
                by_source[bucket].add(f"{m[1] or m[3]}_{m[2] or m[4]}")
        if len(name) >= 32:
            for m in UUID.finditer(name):
                key = m[0].replace("-", "").lower()
                if key in aliases:
                    by_source[bucket].add(aliases[key])

    def failed(err: OSError) -> None:
        if isinstance(err, PermissionError) and err.filename:
            denied.add(Path(err.filename).relative_to(REPO_ROOT).as_posix())
        else:
            raise err

    watch_dir = REPO_ROOT / "data/watch/records"
    roots = [
        *(REPO_ROOT / n for n in ("data", "scratch", "missions", "reports", "mlruns")),
        Path("D:/workspace"),
        phase8a_sources.ROOT.parent,
    ]
    for base in roots:
        if not base.is_dir() or base.resolve() != base:
            raise ValueError(f"Missing or redirected prior-use root: {base}")
        for folder, dirs, files in os.walk(base, onerror=failed):
            here = Path(folder)
            if here == ROOT.parent and ROOT.name in dirs:
                dirs.remove(ROOT.name)
            watch_folder = here.parent == watch_dir
            for name in dirs + files:
                if watch_folder and name.endswith(".json"):
                    path = here / name
                    record = phase8ga._read(path)
                    watch[path.relative_to(watch_dir).as_posix()] = digest(record)
                    if (
                        not record["attempts"]
                        and record["state"] in ("discovered", "eligible")
                        and all(
                            h["state"] in ("discovered", "eligible")
                            for h in record["history"]
                        )
                    ):
                        continue
                    watch_attempted += 1
                    visit(record["catalogue"]["Name"], "watch_attempts")
                visit(name, "roots_and_supplement")

    for entry in supplement["entries"]:
        visit(entry["path"], "roots_and_supplement")

    if not watch or sorted(denied) != supplement["roots"]:
        raise ValueError("Directory access gaps changed; reconcile inventory")

    inventory_audit = dict(
        directory_roots=len(roots),
        supplemented_directories=len(denied),
        supplemented_entries=len(supplement["entries"]),
        directory_inventory_sha256=phase9b_inventory.INVENTORY,
        watch_records=len(watch),
        watch_attempted_records=watch_attempted,
        watch_sha256=digest(watch),
        remaining_access_gaps=0,
        prior_protection=protection,
        prior_anchors_count=len(anchors),
        prior_anchors_sha256=digest(anchors),
    )
    return by_source, guards, anchors, inventory_audit


def _verify_orbit_safe(
    slices: list[Row], *, online: bool, cache_checks: dict[str, Row]
) -> tuple[bool, str, dict[str, Row]]:
    """Verify original SAFE listing & HH/HV annotation/calibration for every slice."""
    archives: dict[str, Row] = {}
    staged_folders: list[Path] = []
    for rec in slices:
        name = rec["Name"]
        if name in cache_checks and not cache_checks[name]["ok"]:
            return False, str(cache_checks[name]["reason"]), {}
        hit = src.candidate(rec)
        folder = src.folder(ROOT, hit)
        try:
            folder, info = src.annotations(ROOT, hit, offline=not online)
            for band in BANDS:
                intake._metadata(folder, hit, band)
        except (ValueError, src.RejectedError, HTTPException, OSError) as exc:
            reason = (
                "no_original_safe"
                if isinstance(exc, (ValueError, src.RejectedError))
                else "archive_transport"
            )
            if reason == "archive_transport":
                raise
            # Clean any partial staging for an ineligible orbit.
            for dirty in [*staged_folders, folder]:
                if dirty.exists() and online:
                    shutil.rmtree(dirty)
            if online:
                cache_checks[name] = dict(ok=False, reason=reason)
            return False, reason, {}
        staged_folders.append(folder)
        archives[rec["Id"]] = info
        if online:
            cache_checks[name] = dict(ok=True, reason="")
    return True, "", archives


def draw_passes(
    *, online: bool
) -> tuple[list[Row], list[str], screen._Guards, list[list[float]], Row]:
    """Clear eligible New England orbits and draw 20 stratified passes + reserve."""
    slices, cat_meta = catalogue(online=online)
    noaa_days, noaa_index_hashes = noaa_available_days(online=online)

    aliases: dict[str, str] = {}
    by_orbit: dict[str, list[Row]] = {}
    for rec in slices:
        orbit = _orbit(phase8ga._group(rec["Name"]))
        by_orbit.setdefault(orbit, []).append(rec)
        for alias in rec.get("catalogue_aliases", [rec]):
            aliases[alias["Id"].lower().replace("-", "")] = orbit

    blocked_by_source, guards, anchors, inv_audit = prior_use(aliases)
    all_blocked = set().union(*blocked_by_source.values())

    exclusions: Counter[str] = Counter()
    open_orbits: dict[str, Row] = {}
    for orbit, group in sorted(by_orbit.items()):
        trimmed = [
            transform(TO_M, shape(r["GeoFootprint"])).buffer(-20000) for r in group
        ]
        trimmed = [g for g in trimmed if not g.is_empty]
        if not trimmed:
            exclusions["below_1000_km2"] += 1
            continue
        union = unary_union(trimmed)
        open_km2 = union.intersection(OPEN_US_M).area / 1e6
        if open_km2 < MIN_OPEN_KM2:
            exclusions["below_1000_km2"] += 1
            continue
        gulf_km2 = union.intersection(GULF_M).area / 1e6
        south_km2 = union.intersection(SOUTH_M).area / 1e6
        dates = sorted({r["ContentDate"]["Start"][:10] for r in group})
        if len(dates) != 1:
            exclusions["utc_midnight_split"] += 1
            continue
        utc_date = dates[0]
        if utc_date not in noaa_days:
            exclusions["no_noaa_ais_day"] += 1
            continue
        if any(shape(r["GeoFootprint"]).intersects(guards.held) for r in group):
            exclusions["held_scene_overlap"] += 1
            continue
        if any(guards.scene(r) for r in group):
            exclusions["prior_scene_guard"] += 1
            continue
        if orbit in all_blocked:
            exclusions["prior_use_orbit"] += 1
            continue
        box_slices = [r for r in group if shape(r["GeoFootprint"]).intersects(BOX_POLY)]
        open_orbits[orbit] = dict(
            orbit=orbit,
            platform=orbit.split("_")[0],
            utc_date=utc_date,
            season=season_of(utc_date),
            token=pass_token(season_of(utc_date), orbit),
            open_km2=open_km2,
            gulf_km2=gulf_km2,
            south_km2=south_km2,
            slices=box_slices,
        )

    safe_path = ROOT / "safe_checks.json"
    safe_checks: dict[str, Row] = (
        json.loads(read_metadata(safe_path)) if safe_path.exists() else {}
    )
    if not online and not safe_path.exists():
        raise ValueError("Missing cached SAFE verification checks")

    selected: list[Row] = []
    reserve_orbits: list[str] = []
    reserve_by_season: Counter[str] = Counter()
    safe_exclusions: Counter[str] = Counter()

    for season, quota in SEASON_QUOTAS.items():
        pool = sorted(
            (v for v in open_orbits.values() if v["season"] == season),
            key=lambda r: r["token"],
        )
        picked = 0
        for item in pool:
            if picked < quota:
                ok, reason, archives = _verify_orbit_safe(
                    item["slices"], online=online, cache_checks=safe_checks
                )
                if not ok:
                    safe_exclusions[reason] += 1
                    continue
                selected.append(dict(item, archives=archives))
                picked += 1
            else:
                reserve_orbits.append(item["orbit"])
                reserve_by_season[season] += 1
        if picked != quota:
            raise ValueError(
                f"Insufficient SAFE-verified orbits for {season}: {picked} < {quota}"
            )

    if online:
        ROOT.mkdir(parents=True, exist_ok=True)
        safe_path.write_bytes(_json(safe_checks))

    prior_overlap_counts = {
        k: len({o for o in by_orbit if o in v}) for k, v in blocked_by_source.items()
    }
    audit = dict(
        catalogue=cat_meta,
        noaa_index_sha256=noaa_index_hashes,
        noaa_available_days=len(noaa_days),
        inventory=inv_audit,
        total_box_orbits=len(by_orbit),
        exclusions=dict(sorted(exclusions.items())),
        safe_exclusions=dict(sorted(safe_exclusions.items())),
        safe_checks_sha256=digest(safe_checks),
        prior_overlap_by_source=prior_overlap_counts,
        cleared_orbits=len(open_orbits),
        cleared_by_season=dict(
            sorted(Counter(v["season"] for v in open_orbits.values()).items())
        ),
        cleared_by_platform=dict(
            sorted(Counter(v["platform"] for v in open_orbits.values()).items())
        ),
        selected_orbits=len(selected),
        selected_distinct_days=len({r["utc_date"] for r in selected}),
        selected_by_season=dict(sorted(Counter(r["season"] for r in selected).items())),
        selected_by_platform=dict(
            sorted(Counter(r["platform"] for r in selected).items())
        ),
        unopened_reserve_orbits=len(reserve_orbits),
        unopened_reserve_by_season=dict(sorted(reserve_by_season.items())),
        unopened_reserve_sha256=digest(sorted(reserve_orbits)),
    )
    return selected, sorted(reserve_orbits), guards, anchors, audit
