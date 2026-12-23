"""Acquire and replay the 47 outstanding offshore VV/VH survey windows.

The catalogue fixes the three anchors and original SAFE names. No vessel
positions or pixel values participate in selection. Whole-object intake and
conditional byte-range intake have distinct evidence levels. Both retain the
original TIFF directory bytes and approved compressed tiles for offline replay.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import mmap
import re
import sys
import tempfile
import xml.etree.ElementTree as ET
from contextlib import closing, nullcontext
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any, Self

import numpy as np

from agents import navigation_archive, navigation_intake, navigation_water
from agents.acquisition import native_acquisition_group
from agents.artifacts import digest
from agents.calibration import CalibrationError
from agents.ingest.storage import StorageBlockedError, require_space
from agents.navigation_measurements import Measurement as Measurement
from agents.navigation_measurements import _local
from agents.navigation_raster import Raster as Raster
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT
from agents.public_navigation import _json as _json

archive = navigation_archive
intake = navigation_intake
water = navigation_water

Row = dict[str, Any]
OUTPUT = ROOT / "phase5" / "vv"
_XML_LIMIT = 8 * 1024**2
_SPAN_LIMIT = 4 * 2048**2 + 4096


class SurveyBatch:
    """Reuse polygon geometry at an identical anchor within one invocation."""

    def __init__(self) -> None:
        self._water: dict[tuple[float, float, float], bytes] = {}

    def check(self, lon: float, lat: float, radius: float) -> Row:
        key = lon, lat, radius
        if key not in self._water:
            self._water[key] = _json(water.check_water(*key))
        else:
            # The expensive polygon scan is deterministic for these bytes.
            # Recheck the small controls and the entire SHP, even on cache hits.
            water._screen_scope(*key)
            shp = water._LAND
            prj = shp.with_suffix(".prj")
            if shp.resolve() != shp or prj.resolve() != prj:
                raise ValueError("Unexpected shoreline reference path")
            if hashlib.sha256(prj.read_bytes()).hexdigest() != water._PRJ_SHA:
                raise ValueError("Unverified shoreline CRS")
            with (
                shp.open("rb") as stream,
                mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as data,
            ):
                if hashlib.sha256(data).hexdigest() != water._LAND_SHA:
                    raise ValueError("Unverified shoreline polygons")
        value: Row = json.loads(self._water[key])
        return value


def plan() -> list[Row]:
    source = archive._source("vv_discovery", "vv_discovery/runs", archive.VV)
    prefixes = archive.select()
    rows = []
    for lead in source["leads"]:
        (site,) = lead["sites"]
        name = lead["representative"]["Name"]
        prefix = archive._prefix(name, "DV")
        if native_acquisition_group(name) != lead["group"]:
            raise ValueError("Inconsistent acquisition identity")
        if prefix == prefixes["central"]:
            continue
        rows.append(
            {
                "group": lead["group"],
                "site": site,
                "name": name,
                "date": lead["representative"]["ContentDate"]["Start"][:10],
                "prefix": prefix,
                "listing_url": f"https://{archive.HOST}/?list-type=2&prefix={prefix}",
                "urls": {
                    key: f"https://{archive.HOST}/{prefix}{key}"
                    for key in sorted(archive._required(prefix))
                },
                "prior_listing": prefix == prefixes[site],
            }
        )
    if len(rows) != 47 or len({r["group"] for r in rows}) != len(rows):
        raise ValueError("Changed offshore discovery set")
    return sorted(rows, key=lambda r: (r["date"], r["group"]))


def _parse_listing(path: Path, row: Row) -> Row:
    body = read_metadata(path, 1024**2)
    if body.decode("utf-8-sig").lstrip().startswith("<"):
        return archive._parse(body, row["prefix"])
    data = json.loads(body)
    if not isinstance(data, dict):
        raise ValueError("Expected an object inventory")
    raw = data.get(row["group"], data)
    if not isinstance(raw, dict):
        raise ValueError("Expected one inventory per acquisition")
    archive._validate(row["prefix"], raw)
    return raw


def _listing(
    row: Row, path: Path | None = None, *, online: bool = False, replay: bool = False
) -> dict[str, Measurement]:
    folder = OUTPUT / row["group"]
    target = intake._target(folder, "listing.json")
    records: list[Row] = []
    if row["prior_listing"]:
        prefix, known = intake._manifest(row["site"])
        if prefix != row["prefix"]:
            raise ValueError("Wrong original archive listing")
        records.append({k: [m.size, m.etag] for k, m in known.items()})
    if replay or target.exists():
        records.append(_parse_listing(target, row))
    if path is not None:
        records.append(_parse_listing(path, row))
    if not records:
        if not online:
            raise FileNotFoundError("Supply a public bucket listing with --listing")
        records.append(archive._live(row["prefix"]))
    if any(r != records[0] for r in records):
        raise ValueError("Public object listing has changed")
    objects = {}
    for k, (size, tag) in sorted(records[0].items()):
        if "-" in tag or size > (_XML_LIMIT if k.endswith(".xml") else 2**31):
            raise ValueError("Unsupported multipart or oversized object")
        objects[k] = Measurement(k, size, tag)
    if not replay:
        publish_once(target, _json(records[0]))
    return objects


def _directory(folder: Path, objects: dict[str, Measurement]) -> dict[str, Path]:
    """Match opaque downloads in a shared directory. Never modify that directory."""
    matched = {}
    for path in sorted(folder.iterdir()):
        if path.is_symlink() or not path.is_file():
            continue
        size = path.stat().st_size
        possible = [
            k for k, item in objects.items() if k not in matched and item.size == size
        ]
        if not possible:
            continue
        with path.open("rb") as stream:
            md5 = hashlib.file_digest(
                stream, lambda: hashlib.md5(usedforsecurity=False)
            ).hexdigest()
        for k in possible:
            if objects[k].etag == md5:
                matched[k] = path
    return matched


def _range(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
    end = offset + length - 1
    match = f'"{item.etag}"'
    with closing(HTTPSConnection(archive.HOST, timeout=120)) as conn:
        conn.request(
            "GET",
            "/" + prefix + item.filename,
            headers={
                "Range": f"bytes={offset}-{end}",
                "If-Match": match,
            },
        )
        with conn.getresponse() as response:
            if (
                response.status != 206
                or response.getheader("ETag") != match
                or response.getheader("Content-Range")
                != f"bytes {offset}-{end}/{item.size}"
                or response.getheader("Content-Length") != str(length)
            ):
                raise ValueError("Changed or non-partial archive response")
            data = response.read(length + 1)
            if len(data) != length:
                raise ValueError("Short archive byte range")
            return data


class _TileCache(Raster):
    """Use the unmodified IFD and window reader over immutable byte ranges."""

    def __init__(
        self,
        folder: Path,
        prefix: str,
        item: Measurement,
        source: Path | None,
        expected: Row | None,
        spans: Row,
    ) -> None:
        self.folder = folder / "ranges" / Path(item.filename).name
        self.prefix, self.item = prefix, item
        self.source, self.expected, self.spans = source, expected, spans
        self._size = item.size

    def __enter__(self) -> Self:
        self._metadata()
        return self

    def __exit__(self, *_: object) -> None:
        pass

    def _read(self, offset: int, length: int) -> bytes:
        if offset < 0 or not 1 <= length <= _SPAN_LIMIT or offset + length > self._size:
            raise ValueError("Invalid TIFF byte range")
        path = intake._target(self.folder, f"{offset}-{length}.bin")
        if self.expected is not None:
            data = read_metadata(path, length)
        elif self.source is not None:
            with self.source.open("rb") as stream:
                stream.seek(offset)
                data = stream.read(length)
        else:
            data = _range(self.prefix, self.item, offset, length)
        if len(data) != length:
            raise ValueError("Short TIFF byte range")
        fingerprint = [length, hashlib.sha256(data).hexdigest()]
        if self.expected is None:
            publish_once(path, data)
        elif self.expected[path.name] != fingerprint:
            raise ValueError("TIFF byte range changed before decoding")
        self.spans[path.name] = fingerprint
        return data


def _process(
    row: Row,
    objects: dict[str, Measurement],
    paths: dict[str, Path],
    *,
    ranges: bool,
    previous: Row | None = None,
    batch: SurveyBatch | None = None,
) -> tuple[Row, Row, bytes]:
    folder = OUTPUT / row["group"]
    hashes = {}
    spans: Row = {}
    for key, item in objects.items():
        if key.endswith(".xml"):
            hashes[key] = _local(intake._target(folder, key), item)
        elif not ranges:
            if previous is None:
                hashes[key] = _local(paths[key], item)
            else:
                sha = previous["source_sha256"][key]
                if not re.fullmatch("[0-9a-f]{64}", sha):
                    raise ValueError("Invalid source hash")
                if key in paths and _local(paths[key], item) != sha:
                    raise ValueError("Measurement changed")
                hashes[key] = sha

    def raster(path: Path) -> Raster:
        key = "measurement/" + path.name
        spans[key] = {}
        expected = None if previous is None else previous["ranges"][key]
        if previous is not None and not isinstance(expected, dict):
            raise ValueError("Missing retained TIFF ranges")
        return _TileCache(
            folder, row["prefix"], objects[key], paths.get(key), expected, spans[key]
        )

    chosen = intake._selection(row["site"], row["prefix"])
    listing = {k: [m.size, m.etag] for k, m in objects.items()}
    listing_hash = digest({"prefix": row["prefix"], "objects": listing})
    size = sum(objects[k].size for k in hashes)
    public, private, values = intake._process_window(
        folder,
        row["site"],
        row["prefix"],
        chosen,
        hashes,
        size,
        listing_hash,
        raster,
        batch.check if batch else None,
    )
    span_bytes = sum(v[0] for file in spans.values() for v in file.values())
    private.update(plan=row, ranges=spans, listing=listing)
    public.update(
        schema="tritoneye.phase5_vv.v1",
        discovery_sha256=archive.VV,
        listing_sha256=listing_hash,
        private_evidence_sha256=digest(private),
        measurement_verification="conditional_ranges" if ranges else "whole_objects",
        source_bytes=size + (span_bytes if ranges else 0),
        retained_tiff_bytes=span_bytes,
    )
    buf = io.BytesIO()
    np.save(buf, values, allow_pickle=False)
    return public, private, buf.getvalue()


def verify(row: Row, *, batch: SurveyBatch | None = None) -> tuple[Row, Row]:
    """Recompute from retained TIFF ranges. Rehash whole TIFFs if retained."""
    folder = OUTPUT / row["group"]
    target = intake._target(folder, "public_summary.json")
    if not target.exists():
        raise FileNotFoundError("No completed Phase 5 window")
    try:
        return _verify(row, folder, target, batch)
    except FileNotFoundError as exc:
        raise ValueError("Incomplete inputs for a completed window") from exc


def _verify(
    row: Row, folder: Path, target: Path, batch: SurveyBatch | None
) -> tuple[Row, Row]:
    expected = read_metadata(target)
    public = json.loads(expected)
    private = json.loads(read_metadata(intake._target(folder, "private.json")))
    if public["private_evidence_sha256"] != digest(private) or private["plan"] != row:
        raise ValueError("Unverified private window receipt")
    objects = _listing(row, replay=True)
    paths = {
        k: intake._target(folder, k)
        for k in objects
        if k.endswith(".tiff") and intake._target(folder, k).exists()
    }
    result, evidence, data = _process(
        row,
        objects,
        paths,
        ranges=public["measurement_verification"] == "conditional_ranges",
        previous=private,
        batch=batch,
    )
    if (
        _json(result) != expected
        or evidence != private
        or read_metadata(intake._target(folder, "sigma0.npy")) != data
    ):
        raise ValueError("Window replay mismatch")
    return result, evidence


def _run(row: Row, args: argparse.Namespace, batch: SurveyBatch | None = None) -> Row:
    folder = OUTPUT / row["group"]
    if args.verify or (
        intake._target(folder, "public_summary.json").exists()
        and not args.import_files
        and not args.listing
    ):
        result, _ = verify(row, batch=batch)
        return {"status": "verified", "run": digest(result)}
    online = args.download or args.range_download
    objects = _listing(row, args.listing, online=online)
    sources = (
        _directory(args.import_dir, objects)
        if args.import_dir
        else intake._identify(args.import_files or [], objects)
    )
    with (
        tempfile.TemporaryDirectory(dir=folder)
        if args.ephemeral and args.download
        else nullcontext(None)
    ) as tmp:
        paths = {}
        missing = []
        for k, item in objects.items():
            if k.endswith(".tiff") and args.range_download:
                continue
            path = intake._target(folder, k)
            source = sources.get(k)
            if k.endswith(".tiff") and args.ephemeral and not path.exists():
                if source is not None:
                    paths[k] = source
                    continue
                if tmp is not None:
                    path = intake._target(Path(tmp), k)
            if source is not None or online:
                intake._stage(
                    Path(tmp) if tmp and path.is_relative_to(tmp) else folder,
                    row["prefix"],
                    item,
                    source,
                )
            if path.is_file():
                paths[k] = path
            else:
                missing.append(k)
        if missing:
            return {"status": "incomplete", "missing": missing}
        require_space(folder, 64 * 1024**2, phase="Phase 5 offshore window")
        public, private, data = _process(
            row, objects, paths, ranges=args.range_download, batch=batch
        )
        publish_once(intake._target(folder, "sigma0.npy"), data)
        publish_once(intake._target(folder, "private.json"), _json(private))
        publish_once(intake._target(folder, "public_summary.json"), _json(public))
        return {
            "status": "calibrated",
            "run": digest(public),
            "source_bytes": public["source_bytes"],
            "calibration": public["calibration"],
        }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    scope = parser.add_mutually_exclusive_group(required=True)
    scope.add_argument("--group")
    scope.add_argument("--all", action="store_true")
    scope.add_argument("--plan", action="store_true")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--download", action="store_true")
    mode.add_argument("--range-download", action="store_true")
    mode.add_argument("--import-files", type=Path, nargs="+")
    mode.add_argument("--import-dir", type=Path)
    mode.add_argument("--verify", action="store_true")
    parser.add_argument("--listing", type=Path)
    parser.add_argument(
        "--ephemeral",
        action="store_true",
        help="Discard only our temporary full TIFF downloads",
    )
    args = parser.parse_args(argv)
    if args.listing and not args.group or args.import_files and not args.group:
        parser.error("--listing and --import-files require --group")
    if args.verify and (args.listing or args.ephemeral):
        parser.error("--verify is read-only")
    try:
        rows = plan()
        if args.plan:
            publish_once(intake._target(OUTPUT.parent, "vv_plan.json"), _json(rows))
            print(json.dumps(rows))
            return 0
        if args.group:
            rows = [r for r in rows if r["group"] == args.group]
            if not rows:
                raise ValueError("Unknown or already exposed acquisition")
    except (ValueError, KeyError, TypeError, OSError) as exc:
        print(f"Survey plan refused ({exc})", file=sys.stderr)
        return 1
    status = 0
    batch = SurveyBatch()
    for row in rows:
        try:
            item = _run(row, args, batch)
            if item["status"] == "incomplete" and not status:
                status = 2
        except FileNotFoundError as exc:
            item = {"status": "incomplete", "reason": str(exc)}
            status = status or 2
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
            item = {"status": "refused", "reason": str(exc)}
            status = 1
        print(json.dumps({"group": row["group"], **item}), flush=True)
    return status


if __name__ == "__main__":
    raise SystemExit(main())
