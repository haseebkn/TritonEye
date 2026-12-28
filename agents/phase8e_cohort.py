"""Metadata-first selection and bounded native reads for Phase 8E."""

from __future__ import annotations

import io
import json
import math
import re
from collections import Counter, defaultdict
from datetime import datetime
from itertools import combinations
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import numpy as np

from agents import hh_hv_blind_return as blind
from agents import navigation_exposure as exposure
from agents import phase5_hh as hh
from agents import phase8e_screen as screen
from agents.artifacts import digest, sha256_file
from agents.public_cache import read_metadata
from agents.track_geometry import boundary_distance_m, covers, distance_m

Row = dict[str, Any]
ENV = ("ice", "coast", "rough")
V8_ROSTER = "b52e6ecf2d6f8dba46919c8451ff6c860d5c035b15f0af735d8f70e2822f01d0"
RULES: Row = {
    "sensor": "Original Sentinel-1 IW GRDH HH/HV, 10 m, calibrated 512x512",
    "unit": "One focal window per pass. Independent documents before pixels.",
    "pair": "Distinct hulls with synchronized reference positions 0 < d <= 20 px",
    "weak": "Independent low-return evidence plus documented isolated position",
    "control": "Independent exhaustive absence evidence, never AIS silence",
    "balance": "Within-pass contrast matched on both other factors per factor",
    "coast_below_m": 4000,
    "rough_min_m": 2.5,
    "minimum_hulls_and_voyages": 5,
    "minimum_targets": 10,
    "spacing_m": {"same_pass": 7000, "other_pass": 50000},
    "limits": "99 windows maximum. No replacement or prior pass reuse.",
}


def require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def direct(path: Path) -> Path:
    require(
        path.resolve() == path.absolute() and not path.is_symlink(), "Redirected path"
    )
    return path


def read(path: Path) -> Row:
    obj = json.loads(read_metadata(direct(path)), object_pairs_hook=blind._unique)
    if not isinstance(obj, dict):
        raise ValueError("Expected a JSON object")
    return obj


def number(value: Any) -> bool:
    return type(value) in (int, float) and math.isfinite(value)


def token(key: Any) -> str:
    if not isinstance(key, str) or not re.fullmatch(
        r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}", key
    ):
        raise ValueError("Invalid private key")
    return key


def _sources(root: Path, sources: Row) -> None:
    for key, ref in sources.items():
        url = urlsplit(ref["url"])
        path = direct(root / "sources" / token(key))
        require(
            url.scheme == "https"
            and url.hostname
            and url.username is None
            and url.password is None
            and isinstance(ref["licence"], str)
            and ref["licence"].strip().lower() not in ("", "unknown", "none")
            and ref["public"] is True
            and path.is_file()
            and path.stat().st_size > 0
            and ref["sha256"] == sha256_file(path),
            "Missing, altered or unlicensed evidence",
        )


def _prior(root: Path) -> list[list[float]]:
    v7 = read(root.parent / "phase8a/validation/current.json")
    require(
        digest(v7) == screen._receipt("phase8a_collection")["roster_sha256"],
        "Changed V7 roster",
    )
    path = direct(root.parent / "phase8d/roster.json")
    require(sha256_file(path) == V8_ROSTER, "Changed V8 roster")
    rows = [w for g in v7["entries"] for w in g["windows"]] + read(path)["rows"]
    require(len(rows) == 200, "Incomplete previous window inventory")
    return [r["center_lon_lat"] for r in rows]


def _geometry(hit: Row, point: list[float]) -> None:
    lon, lat = point
    geo = hit["catalogue_record"]["GeoFootprint"]
    require(
        covers(geo, lon, lat) and boundary_distance_m(geo, lon, lat) > 10000,
        "Window near scene edge",
    )
    if lat <= 63:
        check = exposure.check_exposure(
            dict(hit, lon=lon, lat=lat, movement_buffer_m=6000), polarization="HH/HV"
        )
        require(
            not check["proposed_roi_conflict"]
            and not check["full_scene_intersects_held_out_scene"],
            "Protected region",
        )
        return
    _, ids = exposure._identity(hit, "HH/HV")
    areas, held, _, summary = exposure._inventory(ids)
    north = max(
        y
        for poly in [*held, *(a["geometry"] for a in areas)]
        for ring in poly["coordinates"]
        for _, y in ring
    )
    polys = (
        geo["coordinates"] if geo["type"] == "MultiPolygon" else [geo["coordinates"]]
    )
    require(
        not summary["prior_metadata_uuid_match"]
        and min(y for poly in polys for ring in poly for _, y in ring)
        > max(north + 1, 63),
        "Arctic separation failed",
    )


def references(w: Row, sources: Row, hit: Row, hull: str) -> None:
    kind, targets = w["kind"], w["targets"]
    require(
        isinstance(targets, list)
        and len(targets)
        == {"pair": 2, "weak": 1, "control": 0, "background": 0}.get(kind)
        and len(w["target_hulls"]) == len(targets),
        "Inconsistent target count",
    )
    for xy in targets:
        require(
            isinstance(xy, list)
            and len(xy) == 2
            and all(number(x) and 30 <= x <= 481 for x in xy),
            "Target outside support",
        )
    if targets:
        require(
            w["target_hulls"][0] == hull
            and len({token(k).casefold() for k in w["target_hulls"]}) == len(targets),
            "Distinct target identities required",
        )
    if kind == "pair":
        require(0 < math.dist(*targets) <= 20, "Not a close pair")
    if w.get("weaker_index") is not None:
        require(
            kind == "pair"
            and type(w["weaker_index"]) is int
            and w["weaker_index"] in (0, 1)
            and w["weakness_source"] in sources
            and all(
                sources[w["weakness_source"]]["sha256"]
                != sources[r["source"]]["sha256"]
                for r in w["references"]
            ),
            "Weaker member needs separate evidence",
        )
    refs = w["references"]
    expected = {
        "pair": ["position", "position"],
        "weak": ["position", "weak_isolated"],
        "control": ["exhaustive_empty"],
        "background": [],
    }[kind]
    require([ref["role"] for ref in refs] == expected, "Independent evidence required")
    times: list[datetime] = []
    for ref in refs:
        require(
            ref["source"] in sources
            and ref["independent"] is True
            and isinstance(ref["basis"], str)
            and ref["basis"].strip()
            and ref["method"]
            in {
                "position": ("primary_navigation", "optical", "independent_radar"),
                "weak_isolated": ("independent_radar", "adjudicated_survey"),
                "exhaustive_empty": ("exhaustive_optical", "adjudicated_survey"),
            }[ref["role"]],
            "Unverified independent observation",
        )
        stamp = datetime.fromisoformat(ref["at_utc"])
        require(
            stamp.utcoffset() is not None
            and datetime.fromisoformat(hit["start_utc"])
            <= stamp
            <= datetime.fromisoformat(hit["end_utc"]),
            "Observation outside pass",
        )
        if ref["role"] == "position":
            i = len(times)
            require(
                ref["hull"] == w["target_hulls"][i]
                and ref["xy"] == targets[i]
                and number(ref["uncertainty_m"])
                and 0 < ref["uncertainty_m"] <= 100,
                "Unbound position or uncertainty",
            )
            times.append(stamp)
    if kind == "pair":
        require(abs((times[0] - times[1]).total_seconds()) <= 1, "Unsynchronized pair")
        require(
            sum(ref["uncertainty_m"] for ref in refs) < 10 * math.dist(*targets),
            "Pair separation unresolved by position uncertainty",
        )
    if kind == "weak":
        require(
            sources[refs[0]["source"]]["sha256"]
            != sources[refs[1]["source"]]["sha256"],
            "Weakness needs separate evidence",
        )


def _window(w: Row, sources: Row, hit: Row, hull: str) -> Row:
    references(w, sources, hit, hull)
    xy = w["center_lon_lat"]
    require(
        len(xy) == 2
        and all(number(x) for x in xy)
        and len(w["window"]) == 4
        and w["window"][2:] == [512, 512]
        and all(type(x) is int and x >= 0 for x in w["window"]),
        "Invalid chip",
    )
    _geometry(hit, xy)
    ctx = w["environment"]
    require(
        type(ctx["ice"]) is bool
        and number(ctx["shore_m"])
        and number(ctx["wave_m"])
        and min(ctx["shore_m"], ctx["wave_m"]) >= 0
        and all(ctx[attr + "_source"] in sources for attr in ENV),
        "Missing independent environment evidence",
    )
    return dict(
        w,
        ice=ctx["ice"],
        coast=ctx["shore_m"] < RULES["coast_below_m"],
        rough=ctx["wave_m"] >= RULES["rough_min_m"],
    )


def balance(rows: list[Row]) -> Row:
    """Count within-acquisition contrasts, not pooled environment totals."""
    groups: dict[str, list[Row]] = defaultdict(list)
    for w in rows:
        groups[w["group"]].append(w)
    contrasts: Counter[str] = Counter({k: 0 for k in ENV})
    for windows in groups.values():
        supported = set()
        for a, b in combinations(windows, 2):
            changed = [key for key in ENV if a[key] != b[key]]
            if len(changed) == 1:
                supported.add(changed[0])
        contrasts.update(supported)
    kinds = Counter(w["kind"] for w in rows)
    targets = sum(len(w["targets"]) for w in rows)
    hulls = {w["vessel"].casefold() for w in rows if w["targets"]}
    voyages = {w["voyage"].casefold() for w in rows if w["targets"]}
    tests = dict(
        close_pairs=bool(kinds["pair"]),
        weak=bool(kinds["weak"]),
        controls=bool(kinds["control"]),
        diverse=min(len(hulls), len(voyages)) >= RULES["minimum_hulls_and_voyages"],
        possible_discordances=targets >= RULES["minimum_targets"],
        **{k: contrasts[k] > 0 for k in ENV},
    )
    return dict(
        windows=len(rows),
        groups=len(groups),
        primary_hulls=len(hulls),
        voyages=len(voyages),
        targets=targets,
        kinds=dict(kinds),
        matched_pass_contrasts=dict(contrasts),
        missing=[k for k, ok in tests.items() if not ok],
    )


def folder(root: Path, hit: Row) -> Path:
    return direct(root / "archive" / hit["acquisition_group"] / hit["product_id"])


def select(root: Path, intake: Row) -> tuple[list[Row], Row]:
    require(
        intake["schema"] == "phase8e.intake.v1"
        and intake["selection_before_pixels"] is True,
        "Expected unseen cohort metadata",
    )
    blocked, old_voyages = screen._excluded()
    old = {s.casefold() for s in old_voyages}
    previous = _prior(root)
    _sources(root, intake["sources"])
    used: set[str] = set()
    associated: dict[str, str] = {}
    membership: dict[str, str] = {}
    output: list[Row] = []
    for entry in intake["passes"]:
        hit = entry["candidate"]
        group, _ = exposure._identity(hit, "HH/HV")
        orbit = screen._orbit(group)
        voyage = token(entry["voyage"])
        hull = token(entry["vessel"])
        require(
            orbit not in used
            and orbit not in blocked
            and voyage.casefold() not in old
            and associated.setdefault(voyage.casefold(), hull.casefold())
            == hull.casefold()
            and entry["clearance"] in intake["sources"],
            "Prior or conflicting pass",
        )
        used.add(orbit)
        listing = folder(root, hit) / "listing.json"
        require(
            sha256_file(direct(listing)) == entry["listing_sha256"],
            "Changed source inventory",
        )
        hh.archive._validate(
            hh.archive._prefix(hit["product_name"], "DH"), read(listing)
        )
        rows = [_window(w, intake["sources"], hit, hull) for w in entry["windows"]]
        require(
            sum(bool(w["targets"]) for w in rows) == 1,
            "One focal window per acquisition required",
        )
        for w in rows:
            for member in w["target_hulls"]:
                require(
                    membership.setdefault(member.casefold(), hull.casefold())
                    == hull.casefold(),
                    "Shared vessel across primary comparison clusters",
                )
            point = w["center_lon_lat"]
            gaps = RULES["spacing_m"]
            require(
                all(distance_m(*point, *p) > gaps["other_pass"] for p in previous),
                "Previously sampled geography",
            )
            for earlier in output:
                same = earlier["group"] == group
                gap = distance_m(*point, *earlier["center_lon_lat"])
                require(
                    gap >= gaps["same_pass" if same else "other_pass"],
                    "Overlapping window geography",
                )
                if same:
                    require(
                        max(
                            abs(a - b)
                            for a, b in zip(
                                w["window"][:2], earlier["window"][:2], strict=True
                            )
                        )
                        >= 512,
                        "Overlapping native windows",
                    )
            output.append(dict(w, group=group, vessel=hull, voyage=voyage))
    require(len(output) <= 99, "Pack exceeds 99 windows")
    return output, balance(output)


def decode(path: Path, hit: Row, w: Row, xml: bytes) -> tuple[Any, Row]:
    """Calibrate an authorized native chip and bind all tiles and band digests."""
    x, y = w["window"][:2]
    center = hh.shore.locate(xml, y + 256, x + 256)
    require(distance_m(*center, *w["center_lon_lat"]) < 30, "Center drift")
    # _extent_m expects the reduced local mesh, not the full annotation map.
    first, cal_hh = hh.intake._metadata(path, hit, "HH")
    second, cal_hv = hh.intake._metadata(path, hit, "HV")
    lon, lat = w["center_lon_lat"]
    doc, _, _ = hh.intake._locate(first, second, dict(hit, lon=lon, lat=lat))
    plans = []
    for band, cal in (("HH", cal_hh), ("HV", cal_hv)):
        with hh.Raster(path / f"measurement/iw-{band.lower()}.tiff") as raster:
            plan = hh.intake._plan(raster, cal, w["window"], doc)
        plans.append(plan)
    if lat <= 63:
        center_xy = hh._xy(lon, lat)
        radius = max(hh._extent_m(ext, doc, center_xy) for _, ext in plans)
        _, ids = exposure._identity(hit, "HH/HV")
        selection = dict(candidate=dict(hit, lon=lon, lat=lat), ids=ids, radius_m=6000)
        guard = hh.intake._spatial_guard(
            selection, radius, hh._extent_m(w["window"], doc, center_xy)
        )
        require(not guard["dependent_groups"], "Conflicting navigation area")
    row = dict(
        w,
        tiles=[sorted(map(list, t)) for t, _ in plans],
        read_windows=[ext for _, ext in plans],
    )
    raw = hh._crop(row, path, {"candidate": hit})
    image = np.load(io.BytesIO(raw), allow_pickle=False)
    require(
        np.isfinite(image).all() and image.min() > -60,
        "Invalid calibrated chip",
    )
    return image, row


def native(root: Path, intake: Row, rows: list[Row]) -> tuple[dict[str, Any], Row]:
    """Only after reservation. Check the archive and bind the actual tile plan."""
    images = {}
    provenance: Row = {}
    seen: set[str] = set()
    for entry in intake["passes"]:
        hit = entry["candidate"]
        group = hit["acquisition_group"]
        path = folder(root, hit)
        listing = read(path / "listing.json")
        require(
            sha256_file(path / "listing.json") == entry["listing_sha256"],
            "Listing drift",
        )
        hh.archive._validate(hh.archive._prefix(hit["product_name"], "DH"), listing)
        for name, (size, tag) in listing.items():
            require(len(tag) == 32, "Single-part ETag required")
            item = hh.intake.Measurement(name, size, tag)
            provenance[group + "/" + name] = hh.intake._local(direct(path / name), item)
        xml = read_metadata(path / "annotation/iw-hh.xml")
        for w in rows:
            if w["group"] != group:
                continue
            image, row = decode(path, hit, w, xml)
            require(row["sigma0_sha256"] not in seen, "Duplicate calibrated chip")
            seen.add(row["sigma0_sha256"])
            images[w["id"]] = image
            provenance[w["id"]] = dict(
                tiles=row["tiles"],
                calibration=row["calibration"],
                sha256=row["file_sha256"],
            )
    return images, provenance
