"""Phase 8A metadata only. Legacy data are read in place. New inputs live on G:."""

import csv
import json
import math
import os
import re
from collections import Counter
from datetime import UTC, datetime, timedelta
from itertools import pairwise
from pathlib import Path
from zipfile import ZipFile

from agents import expansion_tracks, mastertrack
from agents import navigation_exposure as exposure
from agents import phase76_collect as previous
from agents import public_navigation as nav
from agents.ais_validation import parse_utc, utc_string
from agents.artifacts import sha256_file
from agents.public_cache import PublicCache, publish_once, read_metadata

hh = previous.hh
p = previous.p
ROOT = Path("G:/My Drive/TritonEye Dataset/phase8a")
SECOND = timedelta(seconds=1)


def wait_for_drive(limit_s=900):
    """Drive for desktop can drop the G: mount briefly. Wait, never fall back."""
    import time

    deadline = time.monotonic() + limit_s
    while not ROOT.is_dir():
        if time.monotonic() > deadline:
            raise RuntimeError("Google Drive mount unavailable. No local fallback.")
        time.sleep(15)


def resilient(fn, attempts=6):
    """Rerun a write-once, resumable stage after a transient mount loss."""
    for i in range(attempts):
        try:
            return fn()
        except (OSError, ValueError) as exc:
            if ROOT.is_dir() and not isinstance(exc, FileNotFoundError):
                raise
            if i == attempts - 1:
                raise
            print(f"Drive interruption ({exc}); waiting to resume", flush=True)
            wait_for_drive()


def storage():
    if os.name != "nt" or not ROOT.is_absolute() or ROOT.drive.upper() != "G:":
        raise RuntimeError("Phase 8A requires the G: Google Drive mount")
    ROOT.stat()
    if not ROOT.is_dir() or ROOT.resolve() != ROOT or ROOT.is_junction():
        raise RuntimeError("Expected the direct Google Drive dataset directory")
    for child in ("sources", "catalogue", "archive", "validation"):
        path = ROOT / child
        if path.resolve() != path or path.is_symlink() or path.is_junction():
            raise ValueError("Unexpected redirected dataset path")
    return ROOT


def save(path, obj):
    if path.resolve() != path.absolute():
        raise ValueError("Unsafe destination")
    publish_once(path, nav._json(obj))


_NAME = re.compile(
    r"(S1[ABCD])_(?:IW|EW|S[1-6])_[A-Z0-9]{4}_[0-9A-Z]{4}_\d{8}T\d{6}_\d{8}T\d{6}_(\d{6})_"
    r"|(S1[ABCD])_(\d{6})_[0-9A-F]{6}"
)
LOCAL_ROOTS = (Path("D:/TritonEye/data"), Path("D:/workspace"))


def local_exposures(roots=LOCAL_ROOTS):
    """Passes whose imagery or annotation is present anywhere on D:.

    Read-only. Any product with an annotation or measurement directory counts
    as exposed, including test caches, so the screen errs towards exclusion.
    """
    found = set()
    for base in roots:
        if not base.is_dir():
            continue
        for dirpath, dirnames, _ in os.walk(base):
            if "annotation" in dirnames or "measurement" in dirnames:
                for m in _NAME.finditer(dirpath.replace("\\", "/")):
                    mission = m[1] or m[3]
                    orbit_no = m[2] or m[4]
                    found.add(f"{mission}_{orbit_no}_LOCAL0")
    return found


def prior():
    inventory = hh.archive._source("hh_inventory", "hh_inventory", hh.archive.HH)
    windows = p.collect.plan()["windows"]
    known = {r["acquisition_group"] for r in windows}
    known.update((*previous.GROUPS, previous.track.GROUP))
    known.update(
        g["acquisition_group"] for g in inventory["groups"] if g["voyage"] == "M184"
    )
    known.update(local_exposures())
    points = [hh._xy(*r["center_lon_lat"]) for r in windows]
    points.extend(hh._xy(*xy) for xy in hh.vv._SITES.values())
    points.extend(
        previous.center(g)
        for g in inventory["groups"]
        if g["acquisition_group"] in known
    )
    for site in hh._SOURCES:
        choice = (
            hh.repeats._selection(site)
            if site in hh.repeats.SITES
            else hh.fresh._selection(site)
        )
        points.append(previous.center(choice))
    return inventory["groups"], known, points


def orbit(group):
    return group.rsplit("_", 1)[0]


def screen(groups, known, points):
    outcomes = []
    used = {orbit(g) for g in known}
    holds = {g["acquisition_group"] for g in groups if g.get("hold_reasons")}
    for g in groups:
        k = g["acquisition_group"]
        distance = min(math.dist(previous.center(g), pt) for pt in points)
        if orbit(k) in used:
            reason = "prior_pass"
        elif k in holds:
            reason = "existing_hold"
        elif distance <= 20000 + hh._GUARD_M + 3600:
            reason = "prior_clearance"
        else:
            reason = "lead"
        outcomes.append(
            dict(
                group=k,
                vessel=g["vessel_group"],
                voyage=g["voyage"],
                distance_floor_m=math.floor(distance),
                status=reason,
            )
        )
    return outcomes


def summary(rows):
    leads = [r for r in rows if r["status"] == "lead"]
    return dict(
        groups=len(rows),
        status=Counter(r["status"] for r in rows),
        potential_passes=len({orbit(r["group"]) for r in leads}),
        potential_vessels=len({r["vessel"] for r in leads}),
        potential_voyages=len({(r["vessel"], r["voyage"]) for r in leads}),
        acquisition_approved=False,
    )


def interval(hit):
    span = mastertrack.bracket(hit)
    return [span[0] + i * SECOND for i in range(-10, len(span) + 10)]


def candidate(hit, vessel, voyage, source, fixes):
    record = hit["catalogue_record"]
    geom = record["GeoFootprint"]
    if geom["type"] == "MultiPolygon" and len(geom["coordinates"]) == 1:
        polygon = dict(type="Polygon", coordinates=geom["coordinates"][0])
        hit = dict(hit, catalogue_record=dict(record, GeoFootprint=polygon))
    if not record.get("Online") or "_COG." in hit["product_name"]:
        raise ValueError("Original online product required")
    times = interval(hit)
    if any(t not in fixes or fixes[t]["flag"] != "1" for t in times):
        raise ValueError("Incomplete primary fixes")
    rows = [dict(time=utc_string(t), **fixes[t]) for t in times]
    if any(
        mastertrack.distance_m(a["lon"], a["lat"], b["lon"], b["lat"]) > 15
        for a, b in pairwise(rows)
    ):
        raise ValueError("Discontinuous track")
    lon, lat = mastertrack.position(fixes, parse_utc(hit["midpoint_utc"]))
    if (
        mastertrack.distance_m(lon, lat, hit["lon"], hit["lat"])
        > hit["movement_buffer_m"]
    ):
        raise ValueError("Refined position outside navigation allowance")
    check = exposure.check_exposure(hit, polarization="HH/HV")
    if check["proposed_roi_conflict"] or check["full_scene_intersects_held_out_scene"]:
        raise ValueError("Protected or exposed region")
    _, ids = exposure._identity(hit, "HH/HV")
    return dict(
        vessel_group=vessel,
        voyage=voyage,
        source=source,
        acquisition_group=hit["acquisition_group"],
        candidate=hit,
        fixes=rows,
        refined=dict(lon=lon, lat=lat, midpoint_utc=hit["midpoint_utc"]),
        ids=sorted(ids),
        bands=["HH", "HV"],
        radius_m=max(6000, check["proposed_roi_radius_m"]),
        prefix=hh.archive._prefix(hit["product_name"], "DH"),
    )


def csv_fixes(path, wanted=None):
    # First pass retains only minute samples for catalogue searches. Never
    # interpolate primary one-second fixes from the coarse search track.
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        if reader.fieldnames != ["utc", "lon", "lat", "flag"]:
            raise ValueError("Expected utc,lon,lat,flag")
        last = None
        for row in reader:
            t = parse_utc(row["utc"])
            if (
                not t
                or t.microsecond
                or not row["utc"].endswith("Z")
                or (last and t <= last)
            ):
                raise ValueError("Invalid or unordered UTC")
            last = t
            if row["flag"] != "1" or (
                t.second != 0 if wanted is None else t not in wanted
            ):
                continue
            lon, lat = float(row["lon"]), float(row["lat"])
            if not (-180 <= lon <= 180 and -90 <= lat <= 90):
                raise ValueError("Invalid position")
            yield t.astimezone(UTC), dict(lon=lon, lat=lat, flag="1")


def pinned(voyage, hit):
    times = interval(hit)
    if voyage in mastertrack.PROFILES:
        release = previous.track.mastertrack_source
        path = release.ensure_archive(voyage, hh.ROOT / "high_rate", offline=True)
        return release.ARCHIVES[voyage], mastertrack.read_seconds(path, voyage, [times])
    path = expansion_tracks.ensure_track(voyage)
    wanted = {t.strftime("%Y-%m-%dT%H:%M:%S").encode() for t in times}
    values = {}
    with ZipFile(path) as z, z.open(expansion_tracks._member(z, voyage)) as f:
        if f.readline().rstrip() != expansion_tracks._HEADER:
            raise ValueError("Bad primary navigation header")
        for line in f:
            if line[:19] in wanted:
                stamp, lat, lon, flag = line.rstrip().split(b"\t")
                t = datetime.fromisoformat(stamp.decode()).replace(tzinfo=UTC)
                if t in values or flag != b"1":
                    raise ValueError("Non-primary or repeated fix")
                values[t] = dict(lon=float(lon), lat=float(lat), flag="1")
    return expansion_tracks.TRACKS[voyage], values


def track_hits(cache, area, samples):
    """HH/HV interior catalogue slices for a minute-sampled search track."""
    days, _ = nav._coverage(samples, area)
    products = []
    while days:
        end = days[0] + timedelta(days=28)
        chunk = [d for d in days if d < end]
        days = [d for d in days if d >= end]
        items, _ = nav._catalogue(nav.voyage_url(chunk, area), cache, None)
        products.extend(items)
    native = nav.unique_acquisitions(products, footprint_validator=nav._footprint)
    index = {nav.product_id(item["Id"]): item for item in native}
    _, hits = nav.screen(samples, native, area)
    hits = [
        h
        for h in hits
        if h["polarization"] == "HH/HV" and h["classification"] == "interior"
    ]
    for h in hits:
        h["catalogue_record"] = index[h["product_id"].lower()]
    return hits


def discover(root=None, offline=True, years=(), r2r=True, pangaea=True):
    groups, known, points = prior()
    screened = screen(groups, known, points)
    rejected = [r for r in screened if r["status"] != "lead"]
    pool = []
    for g, r in zip(groups, screened, strict=True):
        if r["status"] != "lead":
            continue
        voyage = g["voyage"]
        hit = g["candidate"]
        try:
            src, fixes = pinned(voyage, hit)
            pool.append(
                candidate(
                    hit,
                    g["vessel_group"],
                    voyage,
                    dict(doi=src.doi, sha256=src.sha256),
                    fixes,
                )
            )
        except ValueError as exc:
            rejected.append(dict(r, status=str(exc)))
    if root is None:
        return pool, rejected, points
    source_dir = root / "sources"
    cache = PublicCache(root / "catalogue", offline=offline)
    area = json.loads(read_metadata(nav.AREA))["features"][0]["geometry"]
    if years:
        from agents.phase8a_amundsen import search

        for year in sorted(set(years)):
            for h, vessel, voyage, source, fixes in search(
                root, cache, area, offline, year
            ):
                try:
                    pool.append(candidate(h, vessel, voyage, source, fixes))
                except ValueError as exc:
                    rejected.append(
                        dict(
                            group=h["acquisition_group"],
                            vessel=vessel,
                            voyage=voyage,
                            status=str(exc),
                        )
                    )
    adapters = []
    if r2r:
        from agents import phase8a_r2r

        adapters.append(phase8a_r2r.search)
    if pangaea:
        from agents import phase8a_pangaea

        adapters.append(phase8a_pangaea.search)
    for adapter in adapters:
        for h, vessel, voyage, source, fixes in adapter(
            root, offline, lambda samples: track_hits(cache, area, samples), interval
        ):
            try:
                pool.append(candidate(h, vessel, voyage, source, fixes))
            except ValueError as exc:
                rejected.append(
                    dict(
                        group=h["acquisition_group"],
                        vessel=vessel,
                        voyage=voyage,
                        status=str(exc),
                    )
                )
    for meta in sorted(source_dir.glob("*.json")):
        source = json.loads(read_metadata(meta))
        path = meta.with_suffix(".csv")
        if (
            path.resolve() != path
            or sha256_file(path) != source["sha256"]
            or not source["url"].startswith("https://")
        ):
            raise ValueError("Track provenance mismatch")
        vessel, voyage = (source[k].strip() for k in ("vessel", "voyage"))
        if not all((vessel, voyage, source["license"], source["primary_definition"])):
            raise ValueError("Incomplete source attribution")
        hits = track_hits(
            cache, area, [nav.Fix(t, v["lon"], v["lat"]) for t, v in csv_fixes(path)]
        )
        fixes = dict(csv_fixes(path, {t for h in hits for t in interval(h)}))
        if sha256_file(path) != source["sha256"]:
            raise ValueError("Track changed during discovery")
        for h in hits:
            try:
                pool.append(candidate(h, vessel, voyage, source, fixes))
            except ValueError as exc:
                rejected.append(
                    dict(
                        group=h["acquisition_group"],
                        vessel=vessel,
                        voyage=voyage,
                        status=str(exc),
                    )
                )
    result = []
    checks = screen(groups + pool, known, points)[len(groups) :]
    for entry, r in zip(pool, checks, strict=True):
        if r["status"] == "lead":
            result.append(entry)
        else:
            rejected.append(r)
    return result, rejected, points
