"""Phase 8F cohort from public metadata. This module never opens a measurement.

Input is the private lead list. For each lead: exact catalogue record, prior-use
screen, primary one-second navigation, shoreline distance, archive listing,
annotations and forecast. The selection rule then runs once over every pass that
survives. Radar rasters are neither downloaded nor read here.
"""

import csv
import hashlib
import json
from collections import Counter
from collections.abc import Callable, Iterable, Iterator
from datetime import datetime, timedelta
from itertools import pairwise
from pathlib import Path
from typing import Any
from urllib.parse import quote

from agents import navigation_archive as archive
from agents import navigation_exposure as exposure
from agents import navigation_intake as intake
from agents import phase8a_pangaea as pangaea
from agents import phase8a_r2r as r2r
from agents import phase8e_cohort as cohort
from agents import phase8e_screen as screen
from agents import phase8f_forecast as motion
from agents import phase8f_geoid as geoid
from agents import phase8f_shore as shore
from agents.ais_validation import finite_number, parse_utc, utc_string
from agents.mastertrack import bracket, position
from agents.phase8a_context import Context
from agents.public_cache import PublicCache, publish_once, read_metadata
from agents.track_geometry import distance_m

Row = dict[str, Any]
ROOT = Path("G:/My Drive/TritonEye Dataset/phase8f")
# Large public files that can be downloaded again. Hashes are kept in ROOT.
CACHE = Path("D:/workspace/triton-phase8f")
SECOND = timedelta(seconds=1)
RULES: Row = {
    "product": "Original online Sentinel-1 IW GRDH HH/HV SAFE, six single-part files",
    "prior_use": "Orbit never used, held or staged. Voyage never used.",
    "edge_m": 10_000,
    "padding_s": 10,
    "max_step_m": 15,
    "pangaea": "flag 1 (primary sensor) on every whole second",
    "r2r": (
        "GPS quality 1 or 2 fixes no more than 2 s apart around every whole "
        "second, each within 1 s of it, linearly interpolated onto it"
    ),
    "shore_min_m": 1000,
    "spacing_m": 50_000,
    "ship_cap": 12,
    "order": "fewest ship passes, fewest voyage passes, SHA-256 of product name",
    "sea_level": "EGM96 15-minute geoid, " + geoid.SHA256,
    "ice": "any MASIE 4 km ice cell within 3700 m plus one cell diagonal",
}


class RejectedError(ValueError):
    """A lead that fails one published eligibility rule."""


def encode(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, indent=1, allow_nan=False) + "\n").encode()


def save(path: Path, obj: Any) -> None:
    publish_once(cohort.direct(path), encode(obj))


def demand(condition: object, reason: str) -> None:
    if not condition:
        raise RejectedError(reason)


def catalogue(cache: PublicCache, name: str) -> Row:
    url = (
        "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?$filter="
        + quote(f"Name eq '{name}'", safe="'")
        + "&$select=Id,Name,Online,GeoFootprint,ContentDate"
    )
    rows = json.loads(cache.fetch(url))["value"]
    if len(rows) != 1 or rows[0]["Name"] != name:
        raise RejectedError("no single catalogue record")
    record: Row = rows[0]
    return record


def candidate(record: Row) -> Row:
    start, end = (parse_utc(record["ContentDate"][k]) for k in ("Start", "End"))
    if start is None or end is None:
        raise RejectedError("invalid catalogue time")
    hit = {
        "catalogue_record": record,
        "product_name": record["Name"],
        "product_id": record["Id"],
        "acquisition_group": exposure._native(record["Name"]),
        "polarization": "HH/HV",
        "classification": "interior",
        "start_utc": utc_string(start),
        "end_utc": utc_string(end),
        "midpoint_utc": utc_string(start + (end - start) / 2),
    }
    exposure._identity(hit, "HH/HV")
    return hit


def interval(hit: Row) -> list[datetime]:
    """Whole seconds over the slice, with ten more on each side."""
    span, pad = bracket(hit), RULES["padding_s"]
    return [span[0] + i * SECOND for i in range(-pad, len(span) + pad)]


def resample(
    raw: list[tuple[datetime, float, float]], wanted: Iterable[datetime]
) -> dict[datetime, Row]:
    """Put quality-checked fixes with fractional stamps onto whole seconds.

    Seconds without a fix within one second on both sides stay absent.
    """
    result: dict[datetime, Row] = {}
    times = [r[0] for r in raw]
    if any(b <= a for a, b in pairwise(times)):
        raise ValueError("Unordered or repeated navigation time")
    for t in wanted:
        before = max((r for r in raw if r[0] <= t), default=None)
        after = min((r for r in raw if r[0] >= t), default=None)
        if (
            before is None
            or after is None
            or t - before[0] > SECOND
            or after[0] - t > SECOND
        ):
            continue
        gap = (after[0] - before[0]).total_seconds()
        f = (t - before[0]).total_seconds() / gap if gap else 0.0
        result[t] = {
            "lon": before[1] + f * (after[1] - before[1]),
            "lat": before[2] + f * (after[2] - before[2]),
            "flag": "1",
        }
    return result


def r2r_rows(
    lines: Iterable[str], wanted: list[datetime]
) -> Iterator[tuple[datetime, float, float]]:
    """Fixes with GPS quality 1 or 2 from two seconds before to two after."""
    low, high = (
        utc_string(t)[:19] for t in (min(wanted) - 2 * SECOND, max(wanted) + 2 * SECOND)
    )
    reader = csv.reader((x for x in lines if not x.startswith("#")), strict=True)
    if next(reader, None) != r2r._HEADER_BEST:
        raise ValueError("Unexpected R2R columns")
    for row in reader:
        if not low <= row[0][:19] <= high or row[3] not in r2r.QUALITY:
            continue
        t, lon, lat = parse_utc(row[0]), finite_number(row[1]), finite_number(row[2])
        if t is None or lon is None or lat is None:
            continue
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            raise ValueError("Invalid R2R position")
        yield t, lon, lat


def navigation(lead: Row, wanted: list[list[datetime]], offline: bool) -> Row:
    """Primary fixes for each pass of one voyage, with the source receipt."""
    voyage = lead["voyage"]
    if lead.get("onesec_doi") is None:
        store = r2r.Store(CACHE, offline)
        info = r2r.product(store, voyage)
        path, meta = r2r.fetch(store, info, "bestres")
        source = r2r.source(info, meta) | {"primary_definition": RULES["r2r"]}
        fixes: dict[datetime, Row] = {}
        for span in wanted:
            with path.open(encoding="utf-8", newline="") as f:
                fixes |= resample(list(r2r_rows(f, span)), span)
        return {"source": source, "fixes": fixes}
    number = lead["onesec_doi"].split(".")[-1]
    name = voyage.replace("/", "_") + "_mastertrack.zip"
    url = f"https://download.pangaea.de/dataset/{number}/files/{name}"
    path = CACHE / "sources" / "pangaea" / name
    receipt = path.with_name(name + ".json")
    if not receipt.exists():
        if offline:
            raise ValueError("Navigation not cached")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(name + ".partial")
        _, sha, size = r2r._get(url, stream_to=partial, hosts=pangaea.HOSTS)
        partial.replace(path)
        save(receipt, {"url": url, "sha256": sha, "bytes": size})
    meta = cohort.read(receipt)
    times = {t for span in wanted for t in span}
    source = {
        "url": meta["url"],
        "doi": lead["onesec_doi"],
        "sha256": meta["sha256"],
        "license": pangaea.LICENSE,
        "primary_definition": pangaea.PRIMARY,
    }
    fixes = {
        t: f
        for t, f in pangaea.seconds(path, meta["sha256"], times).items()
        if f["flag"] == "1"
    }
    return {"source": source, "fixes": fixes}


def tracked(hit: Row, fixes: dict[datetime, Row]) -> Row:
    """Complete, continuous fixes and the ship's position at the slice midpoint."""
    times = interval(hit)
    demand(all(t in fixes for t in times), "incomplete primary positions")
    rows = [{"time": utc_string(t), **fixes[t]} for t in times]
    demand(
        all(
            distance_m(a["lon"], a["lat"], b["lon"], b["lat"]) <= RULES["max_step_m"]
            for a, b in pairwise(rows)
        ),
        "discontinuous positions",
    )
    middle = parse_utc(hit["midpoint_utc"])
    if middle is None:
        raise ValueError("Invalid midpoint")
    lon, lat = position(fixes, middle)
    return {"fixes": rows, "lon": lon, "lat": lat}


def geoid_grid(offline: bool) -> Path:
    path = CACHE / "sources" / "geoid" / "egm96_15.gtx"
    if not path.exists():
        demand(not offline, "geoid grid not cached")
        path.parent.mkdir(parents=True, exist_ok=True)
        partial = path.with_name(path.name + ".partial")
        r2r._get(geoid.URL, stream_to=partial, hosts=geoid.HOSTS)
        partial.replace(path)
    return path


def folder(root: Path, hit: Row) -> Path:
    return cohort.folder(root, hit)


def annotations(root: Path, hit: Row, offline: bool) -> tuple[Path, Row]:
    """Stage the listing and four XML files. Record, but never fetch, rasters."""
    prefix = archive._prefix(hit["product_name"], "DH")
    path = folder(root, hit)
    listing = path / "listing.json"
    if not listing.exists() and not offline:
        save(listing, archive._live(prefix))
    files = cohort.read(listing)
    archive._validate(prefix, files)
    demand(all(len(tag) == 32 for _, tag in files.values()), "multipart archive file")
    hashes = {}
    for name, (size, tag) in sorted(files.items()):
        if not name.startswith("annotation/"):
            continue
        item = intake.Measurement(name, size, tag)
        if not offline:
            intake._stage(path, prefix, item, None)
        hashes[name] = intake._local(path / name, item)
    return path, {"prefix": prefix, "listing": files, "annotation_sha256": hashes}


def predicted(path: Path, hit: Row, fixes: list[Row], sea_level_m: float) -> Row:
    """Forecast, the window centred on it, and full product and LUT checks."""
    for band in motion.BANDS:
        intake._metadata(path, hit, band)
    hh, hv = (read_metadata(path / f"annotation/iw-{b}.xml") for b in ("hh", "hv"))
    result = motion.forecast(hit, fixes, (hh, hv), sea_level_m)
    x, y = (round(v) - 256 for v in result["target"])
    timing = intake._metadata(path, hit, "HH")[0]["timing"]
    width, height = int(timing["numberOfSamples"]), int(timing["numberOfLines"])
    demand(
        x >= 0 and y >= 0 and x + 512 <= width and y + 512 <= height,
        "window outside the image",
    )
    return result | {"window": [x, y, 512, 512]}


def choose(rows: list[Row]) -> list[Row]:
    """The published rule. Input order never matters."""

    def key(r: Row) -> str:
        return hashlib.sha256(r["product"].encode()).hexdigest()

    kept: list[Row] = []
    left = sorted(rows, key=key)
    while True:
        ships = Counter(r["ship"] for r in kept)
        voyages = Counter((r["ship"], r["voyage"]) for r in kept)
        left = [
            r
            for r in left
            if ships[r["ship"]] < RULES["ship_cap"]
            and all(
                distance_m(r["lon"], r["lat"], q["lon"], q["lat"]) >= RULES["spacing_m"]
                for q in kept
            )
        ]
        if not left:
            return kept
        best = min(
            left,
            key=lambda r: (ships[r["ship"]], voyages[r["ship"], r["voyage"]], key(r)),
        )
        kept.append(best)
        left.remove(best)


def survey(
    root: Path, leads: list[Row], offline: bool, log: Callable[..., object] = print
) -> list[Row]:
    """Apply every eligibility rule to every lead, in a fixed order."""
    cache = PublicCache(root / "catalogue", offline=offline)
    context = Context(root, offline)
    blocked, old = screen._excluded()
    used = {v.casefold() for v in old}
    earlier = cohort._prior(root)
    grid = geoid_grid(offline)
    rows: list[Row] = []
    for lead in leads:
        row: Row = {k: lead[k] for k in ("ship", "voyage", "product")}
        try:
            hit = candidate(catalogue(cache, lead["product"]))
            demand(hit["catalogue_record"]["Online"], "offline product")
            orbit = screen._orbit(hit["acquisition_group"])
            demand(orbit not in blocked, "orbit already used or held")
            demand(lead["voyage"].casefold() not in used, "voyage already used")
            row |= {"candidate": hit, "orbit": orbit, "status": "pending"}
        except RejectedError as exc:
            row["status"] = str(exc)
        rows.append(row)
    pending = [r for r in rows if r["status"] == "pending"]
    demand(len({r["orbit"] for r in pending}) == len(pending), "repeated orbit")
    for voyage in sorted({r["voyage"] for r in pending}):
        group = [r for r in pending if r["voyage"] == voyage]
        lead = next(x for x in leads if x["voyage"] == voyage)
        spans = [interval(r["candidate"]) for r in group]
        nav = navigation(lead, spans, offline)
        for r in group:
            try:
                r |= tracked(r["candidate"], nav["fixes"]) | {"source": nav["source"]}
                here = [r["lon"], r["lat"]]
                demand(here[1] > 63, "outside the Arctic search area")
                try:
                    cohort._geometry(r["candidate"], here)
                except ValueError as exc:
                    raise RejectedError(f"geographic check: {exc}") from None
                demand(
                    all(distance_m(*here, *p) > RULES["spacing_m"] for p in earlier),
                    "near an earlier window",
                )
            except RejectedError as exc:
                r["status"] = str(exc)
        log(voyage, dict(Counter(r["status"] for r in group)))
    pending = [r for r in rows if r["status"] == "pending"]
    for r, (land, metres) in zip(
        pending, shore.clearance([(r["lon"], r["lat"]) for r in pending]), strict=True
    ):
        r["shore_m"] = int(metres)
        if land or metres < RULES["shore_min_m"]:
            r["status"] = "under 1 km from shore"
    for r in rows:
        if r["status"] != "pending":
            continue
        try:
            path, r["archive"] = annotations(root, r["candidate"], offline)
            (level,) = geoid.undulation(grid, [(r["lon"], r["lat"])])
            r["forecast"] = predicted(path, r["candidate"], r["fixes"], level)
            when = parse_utc(r["candidate"]["midpoint_utc"])
            if when is None:
                raise ValueError("Invalid midpoint")
            masie, meta = context.masie(when)
            r["ice"] = masie.ice(r["lon"], r["lat"], 3700)["ice_cells"] > 0
            r["ice_sha256"] = meta["sha256"]
            r["status"] = "eligible"
        except RejectedError as exc:
            r["status"] = str(exc)
        log(r["voyage"], r["candidate"]["midpoint_utc"][:16], r["status"])
    chosen = {
        r["product"] for r in choose([r for r in rows if r["status"] == "eligible"])
    }
    for r in rows:
        r["selected"] = r["product"] in chosen
    return rows
