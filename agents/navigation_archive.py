"""Inventory public S3 object metadata for one original SAFE per survey site.

No image reads. By default use the normalized observations captured from
the public bucket. --check-live requires an exact match with the listings,
independently of the offline replay. The ETags are opaque object metadata.
"""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any

from agents.acquisition import native_acquisition_group
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

HOST = "sentinel-s1-l1c.s3.eu-central-1.amazonaws.com"
OUTPUT = ROOT / "archive"
HH = "cec2b503cb8f3cc5c2f21732c16d7ff6b9518a670ef4bb8989691afbfeba796e"
VV = "ac46a06a05c002cd029c438b4699d3d7253068a7a96fc2249dde7bf5fc575251"
Row = dict[str, Any]


def _source(name: str, folder: str, key: str) -> Row:
    path = REPO_ROOT / f"docs/evidence/navigation_{name}_20261212.json"
    released = json.loads(read_metadata(path))
    local = ROOT / folder / key
    data: Row = json.loads(read_metadata(local / "private.json"))
    if (
        digest(released) != key
        or digest(json.loads(read_metadata(local / "public_summary.json"))) != key
        or digest(data) != released["private_evidence_sha256"]
    ):
        raise ValueError("Unverified discovery source")
    return data


def _prefix(name: str, mode: str) -> str:
    if (
        mode not in ("DV", "DH")
        or not native_acquisition_group(name)
        or name.split("_")[1:4] != ["IW", "GRDH", "1S" + mode]
        or not name.endswith(".SAFE")
        or name.endswith("_COG.SAFE")
    ):
        raise ValueError("Expected original matching IW GRDH SAFE")
    date = datetime.fromisoformat(name.split("_")[4])
    return f"GRD/{date.year}/{date.month}/{date.day}/IW/{mode}/{name[:-5]}/"


def select() -> dict[str, str]:
    """Earliest original per VV/VH site and earliest isolated M184 proposal."""
    vv = _source("vv_discovery", "vv_discovery/runs", VV)
    hh = _source("hh_inventory", "hh_inventory", HH)
    result = {}
    for site in sorted(vv["anchors"]):
        names = [
            r["representative"]["Name"]
            for r in vv["leads"]
            if site in r["sites"] and "_COG." not in r["representative"]["Name"]
        ]
        result[site] = _prefix(min(names, key=lambda n: n.split("_")[4]), "DV")
    m184 = [
        r["candidate"]["product_name"]
        for r in hh["groups"]
        if r["voyage"] == "M184" and not r["hold_reasons"]
    ]
    result["M184"] = _prefix(min(m184, key=lambda n: n.split("_")[4]), "DH")
    if len(set(result.values())) != 4:
        raise ValueError("Expected four distinct public archive probes")
    return result


def _required(prefix: str) -> set[str]:
    return {
        template.format(b)
        for b in (("hh", "hv") if "/DH/" in prefix else ("vv", "vh"))
        for template in (
            "measurement/iw-{}.tiff",
            "annotation/iw-{}.xml",
            "annotation/calibration/calibration-iw-{}.xml",
        )
    }


def _validate(prefix: str, record: Row) -> None:
    if record.keys() != _required(prefix):
        raise ValueError("Missing or unexpected object")
    for size, etag in record.values():
        if (
            type(size) is not int
            or size <= 0
            or not re.fullmatch(r"[a-f0-9]{32}(-[0-9]+)?", etag)
        ):
            raise ValueError("Invalid listing metadata")


def _parse(data: bytes, prefix: str) -> Row:
    if b"<!DOCTYPE" in data.upper() or len(data) > 1024**2:
        raise ValueError("Unexpected listing format")
    root = ET.fromstring(data.decode("utf-8-sig"))
    items = root.findall("{*}Contents")
    if (
        root.findtext("{*}Name") != "sentinel-s1-l1c"
        or root.findtext("{*}Prefix") != prefix
        or root.findtext("{*}IsTruncated") != "false"
        or root.findtext("{*}KeyCount") != str(len(items))
    ):
        raise ValueError("Incomplete or unrelated listing")
    result = {}
    for item in items:
        key = item.findtext("{*}Key", "")
        if not key.startswith(prefix):
            raise ValueError("Foreign archive key")
        suffix = key[len(prefix) :]
        if suffix in _required(prefix):
            if suffix in result:
                raise ValueError("Duplicate object")
            result[suffix] = [
                int(item.findtext("{*}Size", "0")),
                item.findtext("{*}ETag", "").strip('"'),
            ]
    _validate(prefix, result)
    return result


def _live(prefix: str) -> Row:
    connection = HTTPSConnection(HOST, timeout=30)
    try:
        connection.request("GET", "/?list-type=2&prefix=" + prefix)
        response = connection.getresponse()
        if response.status != 200:
            raise ValueError(f"Archive returned HTTP {response.status}")
        return _parse(response.read(1024**2 + 1), prefix)
    finally:
        connection.close()


def assess(prefixes: dict[str, str], *, live: bool = False) -> tuple[Row, Row]:
    observations: Row = {}
    for source in ("vv_discovery", "hh_inventory"):
        if source == "vv_discovery" and set(prefixes) == {"M184"}:
            continue
        path = ROOT / source / "listings.json"
        if live and not path.exists():
            continue
        listing = json.loads(read_metadata(path))
        if not isinstance(listing, dict):
            raise ValueError("Expected an object inventory")
        if observations.keys() & listing.keys():
            raise ValueError("Duplicate survey entry")
        observations.update(listing)
    if live:
        for site, prefix in prefixes.items():
            current = _live(prefix)
            if site in observations and observations[site] != current:
                raise ValueError("Public archive changed")
            observations[site] = current
    if observations.keys() != prefixes.keys():
        raise ValueError("Incomplete survey")
    rows = {}
    for site, prefix in prefixes.items():
        record = observations[site]
        _validate(prefix, record)
        rows[site] = {
            "bands": "HH/HV" if "/DH/" in prefix else "VV/VH",
            "measurement_bytes": sum(
                v[0] for k, v in record.items() if k.startswith("measurement/")
            ),
            "metadata_bytes": sum(
                v[0] for k, v in record.items() if k.startswith("annotation/")
            ),
        }
    private = {"prefixes": prefixes, "objects": observations}
    return {
        "schema": "tritoneye.navigation_archive.v1",
        "status": "listing_only",
        "source_host": HOST,
        "vv_discovery_run": VV,
        "hh_inventory_run": HH,
        "private_evidence_sha256": digest(private),
        "entries": rows,
        "measurement_objects": 2 * len(rows),
        "annotation_and_calibration_objects": 4 * len(rows),
        "imagery_cleared": False,
        "object_bytes_verified": False,
        "labels_admitted": 0,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--queries", action="store_true", help="Print the four public listing URLs"
    )
    mode.add_argument(
        "--check-live",
        action="store_true",
        help="Match the public bucket listings online",
    )
    mode.add_argument("--verify", type=Path, help="Replay normalized records offline")
    parser.add_argument(
        "--hh-only", action="store_true", help="Check only the M184 HH/HV proposal"
    )
    args = parser.parse_args(argv)
    try:
        prefixes = select()
        if args.hh_only:
            prefixes = {"M184": prefixes["M184"]}
        if args.queries:
            print(
                json.dumps(
                    {
                        s: f"https://{HOST}/?list-type=2&prefix={p}"
                        for s, p in prefixes.items()
                    }
                )
            )
            return 0
        public, private = assess(prefixes, live=args.check_live)
        if args.check_live:
            for source in ("vv_discovery", "hh_inventory"):
                path = ROOT / source / "listings.json"
                if not path.exists():
                    records = {
                        s: record
                        for s, record in private["objects"].items()
                        if (s == "M184") == (source == "hh_inventory")
                    }
                    if records:
                        publish_once(path, _json(records))
        key = digest(public)
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Listing result mismatch")
        for name, obj in (("private", private), ("public_summary", public)):
            path = OUTPUT / key / (name + ".json")
            if args.verify:
                if read_metadata(path) != _json(obj):
                    raise ValueError("Saved record differs")
            else:
                publish_once(path, _json(obj))
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "live": args.check_live,
                    "entries": public["entries"],
                }
            )
        )
        return 0
    except (
        KeyError,
        TypeError,
        ValueError,
        IndexError,
        OSError,
        ET.ParseError,
        HTTPException,
    ) as exc:
        print(f"Archive verification incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
