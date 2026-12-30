"""Acquire only Phase 9B's approved ranges, recording exposure before each pass."""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any

from agents import phase8gd_plan as spans
from agents import phase9b
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_measurements import Measurement
from agents.phase5_vv import _range
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
APPROVED = "5fd31b2f9e8bd54d9717f5234c76107d48e8436886728fedc65c98a055cd9c1b"
ROOT = REPO_ROOT / "data/research/phase9b_run"
MANIFEST = ROOT / "acquisition.json"


def plan() -> Row:
    if phase9b.verify() != APPROVED:
        raise ValueError("Unapproved plan")
    record: Row = json.loads(read_metadata(phase9b.PUBLIC))["plan"]
    if digest(record) != APPROVED:
        raise ValueError("Changed approval")
    return record


def roster() -> Row:
    public = plan()
    private: Row = json.loads(read_metadata(phase9b.PRIVATE, 64 * 1024**2))
    if (
        digest(private) != public["roster_sha256"]
        or phase9b._layout(private) != public["layout"]
        or phase9b._environment() != public["environment"]
        or ROOT.resolve() != ROOT
        or any(p.resolve() != p for p in ROOT.rglob("*"))
    ):
        raise ValueError("Changed roster, environment or run path")
    return private


def _requests(entry: Row) -> dict[str, tuple[str, Measurement, int, int]]:
    archive = entry["archive"]
    prefix = archive["prefix"]
    result = {}
    for pol in ("HH", "HV"):
        name = f"measurement/iw-{pol.lower()}.tiff"
        item = Measurement(name, *archive["listing"][name])
        for _, _, offset, length in entry["plan"][pol]["tile_xy_offset_length"]:
            request = (prefix, item, offset, length)
            result[spans.key(*request)] = request
    if {k: v[-1] for k, v in result.items()} != spans.ranges({"entries": [entry]}):
        raise ValueError("Range plan mismatch")
    return result


def _exposure(entry: Row) -> Row:
    return dict(
        approved_plan_sha256=APPROVED,
        exposed=True,
        token=entry["token"],
        product_id=entry["product"]["Id"],
        orbit=entry["orbit"],
        acquisition_group=entry["acquisition_group"],
        centre_lon_lat=entry["centre_lon_lat"],
        storage_radius_m=max(v["bound_m"] for v in entry["plan"].values()),
    )


def _marker(entry: Row) -> Path:
    # Give the existing UUID inventory a visible exclusion for future searches.
    return ROOT / "exposed" / f'{entry["product"]["Id"]}.json'


def _visit(entry: Row) -> Row:
    requests = _requests(entry)
    marker = _marker(entry)
    if marker.exists():
        raise ValueError("Already exposed. Do not attempt this visit again.")
    record = dict(_exposure(entry), started_utc=datetime.now(UTC).isoformat())
    publish_once(marker, _json(record))
    tiles = {}
    failure = None
    for key, request in requests.items():
        try:
            body = _range(*request)
        except (OSError, HTTPException):
            failure = "transport"
            break
        except ValueError as exc:
            if str(exc) != "Short archive byte range":
                raise  # Changed ETag, object size, status or range must halt.
            failure = "short_read"
            break
        if len(body) != request[-1]:
            failure = "short_read"
            break
        publish_once(ROOT / "tiles" / (key + ".bin"), body)
        tiles[key] = hashlib.sha256(body).hexdigest()
    result = dict(exposure=record, failure=failure, tiles=tiles)
    publish_once(ROOT / "receipts" / (entry["token"] + ".json"), _json(result))
    return result


def tile(key: str, length: int, expected: str) -> bytes:
    data = read_metadata(ROOT / "tiles" / (key + ".bin"), length)
    if len(data) != length or hashlib.sha256(data).hexdigest() != expected:
        raise ValueError("Changed tile evidence")
    return data


def check(private: Row) -> Row:
    manifest: Row = json.loads(read_metadata(MANIFEST))
    rows = manifest["visits"]
    if (
        manifest["approved_plan_sha256"] != APPROVED
        or manifest["roster_sha256"] != digest(private)
        or manifest["reader_sha256_lf"] != phase9b._hash(Path(__file__))
    ):
        raise ValueError("Changed acquisition binding")
    expected: set[Path] = set()
    for entry, row in zip(private["entries"], rows, strict=True):
        marker = _marker(entry)
        receipt = ROOT / "receipts" / (entry["token"] + ".json")
        exposure = row["exposure"]
        if (
            exposure != dict(_exposure(entry), started_utc=exposure["started_utc"])
            or read_metadata(marker) != _json(exposure)
            or read_metadata(receipt) != _json(row)
        ):
            raise ValueError("Changed exposure record")
        expected.update((marker, receipt))
        requests = _requests(entry)
        n = len(row["tiles"])
        if (
            row["failure"] not in (None, "transport", "short_read")
            or (row["failure"] is None) != (n == len(requests))
            or set(row["tiles"]) != set(list(requests)[:n])
        ):
            raise ValueError("Inconsistent visit status or tile plan")
        for key, sha in row["tiles"].items():
            tile(key, requests[key][-1], sha)
            expected.add(ROOT / "tiles" / (key + ".bin"))
    actual = {
        p for name in ("exposed", "receipts", "tiles") for p in (ROOT / name).rglob("*")
    }
    if expected != actual:
        raise ValueError("Unexpected private acquisition file")
    return manifest


def acquire(approval: str) -> Row:
    if approval != APPROVED or ROOT.exists():
        raise ValueError("Need original approval and an unopened sample")
    if phase9b.verify(local=True) != approval:
        raise ValueError("Preflight drift")
    private = roster()
    for entry in private["entries"]:
        _requests(entry)
    ROOT.mkdir(exist_ok=False)
    print("Offline preflight matched. Starting bounded reads.", flush=True)
    rows = []
    for entry in private["entries"]:
        rows.append(_visit(entry))
        print(
            "Visited",
            len(rows),
            "Tiles",
            sum(len(r["tiles"]) for r in rows),
            "Failed",
            sum(r["failure"] is not None for r in rows),
            flush=True,
        )
    manifest = dict(
        approved_plan_sha256=approval,
        roster_sha256=digest(private),
        reader_sha256_lf=phase9b._hash(Path(__file__)),
        visits=rows,
    )
    publish_once(MANIFEST, _json(manifest))
    return check(private)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acquire", metavar="APPROVED_DIGEST")
    args = parser.parse_args()
    result = acquire(args.acquire) if args.acquire is not None else check(roster())
    print("Verified private acquisition SHA-256", digest(result))
