"""Acquire and calibrate one bounded native window per frozen archive probe.

The centre is selected from the navigation or coverage inventory before
decoding. Only the requested crop leaves the tiled reader. No split assignment,
labels, classifier inference or operational alerts.
"""

import argparse
import hashlib
import io
import json
import math
import os
import sys
import tempfile
import xml.etree.ElementTree as ET
from collections.abc import Callable
from contextlib import ExitStack, closing
from http.client import HTTPException, HTTPSConnection
from itertools import product
from pathlib import Path
from typing import Any

import numpy as np

from agents import navigation_archive as archive
from agents.artifacts import digest
from agents.calibration import CalibrationError, interpolate_lut
from agents.calibration import Calibrator as Calibrator
from agents.hh_hv_native import _element, _text
from agents.hh_hv_native import _xml as _xml
from agents.ingest.storage import StorageBlockedError, require_space
from agents.navigation_annotation import _FIELDS, _HEADER, _TIMING
from agents.navigation_exposure import (
    _GUARD_M,
    _distance,
    _edge_gap,
    _gap,
    _inventory,
    _ring,
    _xy,
    proposal_radius,
)
from agents.navigation_measurements import Measurement as Measurement
from agents.navigation_measurements import _local as _local
from agents.navigation_measurements import _verify
from agents.navigation_raster import Raster
from agents.navigation_timing import _blend, _inverse, _time
from agents.navigation_vv_discovery import _historical
from agents.navigation_water import check_water
from agents.navigation_window import _extent_m
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT, _json
from agents.track_geometry import _location

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
_ARCHIVE = "4599bb7d49be8875326e7dd13f8637979dfce386aa4ebab228f7e2cc90262e4f"
OUTPUT = ROOT / "intake"
_SITES = ("M184", "central", "west", "east")


def _manifest(site: str) -> tuple[str, dict[str, Measurement]]:
    public, private = archive.assess(archive.select())
    if site not in _SITES or digest(public) != _ARCHIVE:
        raise ValueError("Unrecognized site or changed public archive inventory")
    return private["prefixes"][site], {
        key: Measurement(key, size, etag)
        for key, (size, etag) in private["objects"][site].items()
    }


def _target(folder: Path, key: str) -> Path:
    path = folder / key
    if path.resolve() != path.absolute() or path.is_symlink():
        raise ValueError("Unsafe intake cache path")
    return path


def audit(site: str) -> Row:
    """Verify any staged objects as opaque bytes without opening the raster."""
    _, objects = _manifest(site)
    verified = {}
    missing = []
    for key, item in sorted(objects.items()):
        path = _target(OUTPUT / site, key)
        try:
            verified[key] = {"bytes": item.size, "sha256": _local(path, item)}
        except FileNotFoundError:
            missing.append(key)
    return {
        "schema": "tritoneye.navigation_intake_objects.v1",
        "archive_run": _ARCHIVE,
        "site": site,
        "status": "incomplete" if missing else "all_six_present",
        "verified": verified,
        "missing": missing,
        "source_bytes": sum(v["bytes"] for v in verified.values()),
        "pixels_decoded": 0,
        "labels_admitted": 0,
    }


def _stage(folder: Path, prefix: str, item: Measurement, source: Path | None) -> None:
    """Verify into a temporary sibling, then publish exclusively."""
    path = _target(folder, item.filename)
    if path.exists():
        _local(path, item)
        if source is not None:
            _local(source, item)
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    require_space(path.parent, item.size, phase="native probe import")
    fd, name = tempfile.mkstemp(dir=path.parent, suffix=".part")
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            if source is not None:
                with source.open("rb") as stream:
                    sha = _verify(item, stream.read, out)
            else:
                match = f'"{item.etag}"'
                with closing(HTTPSConnection(archive.HOST, timeout=120)) as conn:
                    conn.request(
                        "GET", "/" + prefix + item.filename, headers={"If-Match": match}
                    )
                    with conn.getresponse() as response:
                        if (
                            response.status != 200
                            or response.getheader("ETag") != match
                            or response.getheader("Content-Length") != str(item.size)
                        ):
                            raise ValueError("Changed archive response")
                        sha = _verify(item, response.read, out)
            out.flush()
            os.fsync(out.fileno())
        try:
            if os.name == "nt":
                os.rename(tmp, path)
            else:
                os.link(tmp, path)
        except FileExistsError:
            if _local(path, item) != sha:
                raise ValueError("Conflicting intake bytes") from None
    finally:
        tmp.unlink(missing_ok=True)


def _identify(files: list[Path], objects: dict[str, Measurement]) -> dict[str, Path]:
    """Do not trust the browser-assigned filename, including numeric suffixes."""
    matched: dict[str, Path] = {}
    for path in files:
        if path.is_symlink() or not path.is_file():
            raise ValueError("Expected an ordinary downloaded file")
        size = path.stat().st_size
        possible = [k for k, v in objects.items() if v.size == size]
        if len(possible) > 1:
            with path.open("rb") as stream:
                md5 = hashlib.file_digest(
                    stream, lambda: hashlib.md5(usedforsecurity=False)
                ).hexdigest()
            possible = [k for k in possible if objects[k].etag == md5]
        if len(possible) != 1 or possible[0] in matched:
            raise ValueError(f"Unexpected or duplicate input ({size} bytes)")
        matched[possible[0]] = path
    return matched


def _selection(site: str, prefix: str) -> Row:
    name = prefix.rstrip("/").split("/")[-1] + ".SAFE"
    if site == "M184":
        hh = archive._source("hh_inventory", "hh_inventory", archive.HH)
        (entry,) = [
            g
            for g in hh["groups"]
            if g["candidate"]["product_name"] == name
            and g["voyage"] == site
            and not g["hold_reasons"]
        ]
        candidate = entry["candidate"]
        return {
            "candidate": candidate,
            "refined": entry["refined"],
            "ids": entry["retained_variant_ids"],
            "bands": ["HH", "HV"],
            "radius_m": entry["exposure"]["proposed_roi_radius_m"],
        }
    vv = archive._source("vv_discovery", "vv_discovery/runs", archive.VV)
    (lead,) = [
        r
        for r in vv["leads"]
        if r["representative"]["Name"] == name and site in r["sites"]
    ]
    lon, lat = vv["anchors"][site]
    record = lead["representative"]
    return {
        "candidate": {
            "lon": lon,
            "lat": lat,
            "catalogue_record": record,
            "product_name": name,
            "acquisition_group": lead["group"],
            "start_utc": record["ContentDate"]["Start"],
            "end_utc": record["ContentDate"]["End"],
        },
        "refined": None,
        "ids": lead["catalogue_ids"],
        "bands": ["VV", "VH"],
        "radius_m": 15000,
    }


def _spatial_guard(selection: Row, read_bound: int, crop_bound: int) -> Row:
    """Re-screen the actual storage envelope, including adjacent navigation areas."""
    hit = selection["candidate"]
    lon, lat = hit["lon"], hit["lat"]
    center = _xy(lon, lat)
    if crop_bound >= selection["radius_m"] or read_bound >= 20000:
        raise ValueError("Crop or storage exceeds review scope")
    area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    _, proposals = _historical(area)
    priors, tests, known, info = _inventory(set(selection["ids"]))
    if info["prior_metadata_uuid_match"] or hit["acquisition_group"] in known:
        raise ValueError("Previously exposed acquisition")
    scene = _ring(hit["catalogue_record"]["GeoFootprint"])
    held = [_ring(geom) for geom in tests]
    if any(_distance(scene, r) == 0 for r in held):
        raise ValueError("Protected scene overlap")
    for ring in (_ring(area), scene):
        if _location(ring, center) != 1 or _edge_gap(center, ring) <= read_bound:
            raise ValueError("Storage envelope crosses regional or scene boundary")
    # MSM123 has already been read. Its storage envelope and every protected,
    # planned and prior area constrain the full set of decoded storage tiles.
    # Other HH/HV proposals are still unassigned catalogue observations. Keep
    # any nearby storage exposure dependent, even if the crop is isolated.
    distances = [
        *(_gap(center, r) for r in held),
        *(_gap(center, _ring(row["geometry"])) for row in priors),
        *(
            math.dist(center, _xy(h["lon"], h["lat"])) - 20000
            for h in proposals
            if h["polarization"] == "VV/VH"
        ),
    ]
    proposed: dict[str, float] = {}
    for h in proposals:
        group = h["acquisition_group"]
        if h["polarization"] == "HH/HV" and group != hit["acquisition_group"]:
            gap = math.dist(center, _xy(h["lon"], h["lat"])) - proposal_radius(
                h["movement_buffer_m"]
            )
            proposed[group] = min(proposed.get(group, math.inf), gap)
    remaining = math.floor(min(distances) - read_bound)
    if remaining <= _GUARD_M or min(proposed.values()) - crop_bound <= _GUARD_M:
        raise ValueError("Storage envelope conflicts with another area")
    return {
        "read_bound_m": read_bound,
        "crop_bound_m": crop_bound,
        "storage_to_protected_m_floor": remaining,
        "crop_to_unassigned_m_floor": math.floor(min(proposed.values()) - crop_bound),
        "dependent_groups": sorted(
            k for k, g in proposed.items() if g - read_bound <= _GUARD_M
        ),
    }


def _guard(
    selection: Row,
    read_bound: int,
    crop_bound: int,
    water_check: Callable[[float, float, float], Row] | None = None,
) -> Row:
    guard = _spatial_guard(selection, read_bound, crop_bound)
    hit = selection["candidate"]
    water = (water_check or check_water)(hit["lon"], hit["lat"], selection["radius_m"])
    if not water["water_eligible"]:
        raise ValueError("Insufficient offshore clearance")
    return {**guard, "water": water}


def _metadata(folder: Path, hit: Row, pol: str) -> tuple[Row, Calibrator]:
    suffix = f"iw-{pol.lower()}.xml"
    root = _xml(folder / "annotation" / suffix)
    path = folder / "annotation/calibration" / ("calibration-" + suffix)
    lut = _xml(path)
    if root.tag != "product" or lut.tag != "calibration":
        raise ValueError("Expected Sentinel-1 annotation and calibration")
    name = hit["product_name"].split("_")
    header = {key: _text(_element(root, "adsHeader"), key) for key in _HEADER}
    for xml in (root, lut):
        node = _element(xml, "adsHeader")
        if (
            any(_text(node, k) != v for k, v in header.items())
            or _text(node, "swath") != "IW"
            or int(_text(node, "imageNumber")) != (1 if pol in ("HH", "VV") else 2)
            or header["missionId"] != name[0]
            or header["polarisation"] != pol
            or header["mode"] != "IW"
            or header["productType"] != "GRD"
            or int(header["absoluteOrbitNumber"]) != int(name[6])
            or int(header["missionDataTakeId"]) != int(name[7], 16)
        ):
            raise ValueError("Mismatched annotation or LUT identity")
    image = _element(root, "imageAnnotation/imageInformation")
    clock = {k: _text(image, k) for k in _TIMING}
    interval = float(clock["azimuthTimeInterval"])
    first, last = (_time(clock[f"product{k}LineUtcTime"]) for k in ("First", "Last"))
    width, height = int(clock["numberOfSamples"]), int(clock["numberOfLines"])
    if (
        not 0.001 < interval < 0.002
        or not 512 <= min(width, height) <= max(width, height) <= 100000
        or any(float(clock[k + "PixelSpacing"]) != 10 for k in ("range", "azimuth"))
        or _text(root, ".//thermalNoiseCorrectionPerformed") != "false"
        or abs((last - first).total_seconds() - (height - 1) * interval) > 2e-6
        or first != _time(header["startTime"])
        or last != _time(header["stopTime"])
        or abs((first - _time(hit["start_utc"])).total_seconds()) >= 0.001
        or abs((last - _time(hit["end_utc"])).total_seconds()) >= 0.001
    ):
        raise ValueError("Incompatible annotation timing, spacing or noise state")
    grid = _element(root, "geolocationGrid/geolocationGridPointList")
    points = {}
    for point in grid:
        data = [_text(point, k) for k in _FIELDS]
        y, x = int(data[0]), int(data[1])
        if (
            (y, x) in points
            or not 0 <= x < width
            or not 0 <= y < height
            or not -90 <= float(data[2]) <= 90
            or not -180 <= float(data[3]) <= 180
            or abs((_time(data[4]) - first).total_seconds() - interval * y) > interval
        ):
            raise ValueError("Invalid annotation grid or line clock")
        points[y, x] = data
    if len(points) != int(grid.attrib["count"]) or not 16 <= len(points) <= 4096:
        raise ValueError("Incomplete geolocation grid")
    vectors = _element(lut, "calibrationVectorList")
    cal = Calibrator(str(path))
    if (
        len(vectors) != int(vectors.attrib["count"])
        or len(vectors) != len(cal.lut_lines)
        or min(len(cal.lut_lines), len(cal.lut_pixels)) < 2
        or any(
            not np.all(np.isfinite(axis)) or not np.all(np.diff(axis) > 0)
            for axis in (cal.lut_lines, cal.lut_pixels)
        )
        or not np.all(np.isfinite(cal.lut_values) & (cal.lut_values > 0))
        or any(
            _text(v, "pixel").split() != _text(vectors[0], "pixel").split()
            for v in vectors
        )
    ):
        raise ValueError("Unusable calibration grid")
    return {"header": header, "timing": clock, "points": points}, cal


def _locate(first: Row, second: Row, hit: Row) -> tuple[Row, float, float]:
    points = first["points"]
    if first["timing"] != second["timing"] or points != second["points"]:
        raise ValueError("Bands are not co-registered")
    rows = sorted({k[0] for k in points})
    cols = sorted({k[1] for k in points})
    if len(rows) * len(cols) != len(points):
        raise ValueError("Incomplete geolocation mesh")
    target = hit["lon"], hit["lat"]
    matches = []
    for i, j in product(range(1, len(rows) - 2), range(1, len(cols) - 2)):
        cell = [points[k] for k in product(rows[i : i + 2], cols[j : j + 2])]
        try:
            u, v = _inverse([(float(p[3]), float(p[2])) for p in cell], target)
        except ValueError:
            continue
        x, y = (_blend([float(p[k]) for p in cell], u, v) for k in (1, 0))
        local = [points[k] for k in product(rows[i - 1 : i + 3], cols[j - 1 : j + 3])]
        matches.append(
            (
                {
                    "headers": [first["header"], second["header"]],
                    "timing": first["timing"],
                    "points": local,
                },
                x,
                y,
            )
        )
    if len(matches) != 1:
        raise ValueError("Missing or ambiguous interior location")
    return matches[0]


def _plan(
    tif: Raster, cal: Calibrator, window: list[int], doc: Row
) -> tuple[set[tuple[int, int]], list[int]]:
    info = doc["timing"]
    x, y, w, h = window
    tw, th = tif.tile_width, tif.tile_height
    left, top = x // tw, y // th
    right, bottom = (x + w - 1) // tw + 1, (y + h - 1) // th + 1
    if (
        tif.width != int(info["numberOfSamples"])
        or tif.height != int(info["numberOfLines"])
        or min(x, y) < 0
        or right * tw > tif.width
        or bottom * th > tif.height
        or (right - left) * (bottom - top) > 16
        or not cal.lut_lines[0] <= y <= y + h - 1 <= cal.lut_lines[-1]
        or not cal.lut_pixels[0] <= x <= x + w - 1 <= cal.lut_pixels[-1]
    ):
        raise ValueError("Raster layout or LUT cannot supply the bounded crop")
    return set(product(range(left, right), range(top, bottom))), [
        left * tw,
        top * th,
        (right - left) * tw,
        (bottom - top) * th,
    ]


def _calibrate(dn: Array, cal: Calibrator, x: int, y: int) -> tuple[Array, Row]:
    if dn.shape != (512, 512) or dn.dtype != np.uint16 or not np.any(dn):
        raise ValueError("Invalid digital numbers")
    db = cal.to_sigma0_db(dn, y, x)
    # Cross-check a dispersed set with the pointwise float64 LUT path.
    iy, ix = np.nonzero(dn)
    iy, ix = iy[::1021], ix[::1021]
    scale = interpolate_lut(
        cal.lut_lines, cal.lut_pixels, cal.lut_values, iy + y, ix + x
    )
    error = np.max(np.abs(db[iy, ix] - 20 * np.log10(dn[iy, ix] / scale)))
    if not np.isfinite(db).all() or not error < 1e-4:
        raise ValueError("Calibration cross-check failed")
    return db, {
        "valid_pixels": int(np.count_nonzero(dn)),
        "checked_pixels": len(ix),
        "max_difference_db": round(float(error), 7),
        "median_db": round(float(np.median(db[dn > 0])), 3),
    }


def process(site: str) -> tuple[Row, Row, Array]:
    prefix, objects = _manifest(site)
    folder = OUTPUT / site
    chosen = _selection(site, prefix)
    hashes = {k: _local(_target(folder, k), v) for k, v in objects.items()}
    return _process_window(
        folder,
        site,
        prefix,
        chosen,
        hashes,
        sum(o.size for o in objects.values()),
        _ARCHIVE,
        Raster,
    )


def _process_window(
    folder: Path,
    site: str,
    prefix: str,
    chosen: Row,
    hashes: dict[str, str],
    source_bytes: int,
    archive_run: str,
    raster: Callable[[Path], Raster],
    water_check: Callable[[float, float, float], Row] | None = None,
) -> tuple[Row, Row, Array]:
    """Calibrate a verified source or replay its approved native crop."""
    hit = chosen["candidate"]
    bands = chosen["bands"]
    meta, cals = zip(*(_metadata(folder, hit, b) for b in bands), strict=True)
    doc, col, row = _locate(meta[0], meta[1], hit)
    center = _xy(hit["lon"], hit["lat"])
    x, y = math.floor(col + 0.5) - 256, math.floor(row + 0.5) - 256
    window = [x, y, 512, 512]
    arrays = []
    stats = {}
    with ExitStack() as stack:
        files = [
            stack.enter_context(raster(folder / "measurement" / f"iw-{b.lower()}.tiff"))
            for b in bands
        ]
        plans = [_plan(t, c, window, doc) for t, c in zip(files, cals, strict=True)]
        read_bound = max(_extent_m(extent, doc, center) for _, extent in plans)
        guard = _guard(chosen, read_bound, _extent_m(window, doc, center), water_check)
        for b, t, c, (tiles, _) in zip(bands, files, cals, plans, strict=True):
            dn = np.asarray(
                t.read_window(*window, allowed_tiles=tiles), dtype=np.uint16
            )
            db, stats[b] = _calibrate(dn, c, x, y)
            arrays.append(db)
    values = np.ascontiguousarray(arrays, dtype="<f4")
    dependent = guard.pop("dependent_groups")
    guard["unassigned_storage_dependencies"] = len(dependent)
    private = {
        **chosen,
        "dependent_groups": dependent,
        "prefix": prefix,
        "source_sha256": hashes,
        "window": window,
        "center_pixel": col,
        "center_line": row,
        "annotation": doc,
        "read_windows": [extent for _, extent in plans],
    }
    public = {
        "schema": "tritoneye.navigation_intake.v1",
        "site": site,
        "archive_run": archive_run,
        "bands": bands,
        "verified_objects": len(hashes),
        "source_bytes": source_bytes,
        "guard": guard,
        "sigma0_sha256": hashlib.sha256(values.tobytes()).hexdigest(),
        "private_evidence_sha256": digest(private),
        "shape": list(values.shape),
        "calibration": stats,
        "labels_admitted": 0,
        "split_assigned": False,
        "operational_alerts": 0,
        "training_approved": False,
    }
    return public, private, values


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", choices=_SITES, required=True)
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="Verify and cache files before decoding pixels",
    )
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--import-files", type=Path, nargs="+")
    group.add_argument("--download", action="store_true")
    group.add_argument("--urls", action="store_true")
    group.add_argument(
        "--audit",
        action="store_true",
        help="Check all staged objects without decoding any pixels",
    )
    group.add_argument("--verify", type=Path)
    args = parser.parse_args(argv)
    if args.stage_only and not (args.import_files or args.download):
        parser.error("--stage-only requires --download or --import-files")
    try:
        prefix, objects = _manifest(args.site)
        folder = OUTPUT / args.site
        if args.urls:
            print(json.dumps([f"https://{archive.HOST}/{prefix}{k}" for k in objects]))
            return 0
        if args.audit:
            record = audit(args.site)
            publish_once(
                _target(folder / "objects", digest(record) + ".json"), _json(record)
            )
            print(json.dumps({"run": digest(record), **record}))
            return 2 if record["missing"] else 0
        if args.import_files:
            for k, source in _identify(args.import_files, objects).items():
                _stage(folder, prefix, objects[k], source)
            pending = [k for k in objects if not (folder / k).is_file()]
            if pending:
                print(json.dumps({"status": "incomplete", "missing": pending}))
                return 2
        if args.download:
            for item in objects.values():
                _stage(folder, prefix, item, None)
        if args.stage_only:
            record = audit(args.site)
            print(json.dumps(record))
            return 2 if record["missing"] else 0
        public, private, values = process(args.site)
        key = digest(public)
        out = folder / "runs" / key
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Intake report differs from replay")
        blob = io.BytesIO()
        np.save(blob, values, allow_pickle=False)
        for name, body in (
            ("sigma0.npy", blob.getvalue()),
            ("private.json", _json(private)),
            ("public_summary.json", _json(public)),
        ):
            path = _target(out, name)
            if args.verify:
                if read_metadata(path) != body:
                    raise ValueError("Saved intake differs from replay")
            else:
                publish_once(path, body)
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "calibration": public["calibration"],
                }
            )
        )
        return 0
    except (
        ValueError,
        TypeError,
        IndexError,
        KeyError,
        ArithmeticError,
        OSError,
        HTTPException,
        CalibrationError,
        StorageBlockedError,
        ET.ParseError,
    ) as exc:
        print(f"Intake incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
