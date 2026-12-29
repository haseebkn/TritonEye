"""Reconcile older length records with 8G-B's private, timed AIS brackets.

An old MMSI match is a research lead only. Nothing here verifies a hull,
authorizes a new scene, reports vessel dimensions or reopens a rejected pass.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
from collections import defaultdict
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from agents import navigation_vv_external as external
from agents import phase8gb, phase8gb_ais, phase8gb_screen
from agents.ais_validation import finite_number, valid_mmsi
from agents.artifacts import REPO_ROOT, digest, sha256_file
from agents.hh_hv_offshore import _HEADER
from agents.public_cache import read_metadata

Row = dict[str, Any]
History = dict[str, set[float]]
BASELINE = "b14faca66bf1ed15db653978f2f667e4104c2d595ed07fc1a570a8655235657e"
FROZEN = "19fcedb4b94be3ae85a2346f844c95c56710035b9b87c07159076a7de08f6b3b"


def _supports() -> list[Row]:
    baseline = json.loads(read_metadata(phase8gb.RECEIPT))
    if digest(baseline) != BASELINE:
        raise ValueError("Changed bracket study")
    expected = baseline["local"]["search"]
    region, rows, catalogue = phase8gb_screen._catalogue(phase8gb.ROOT)
    products = [p for p in rows if not p["ContentDate"]["Start"].startswith("2026-02")]
    traffic, supports = phase8gb_ais.screen(products, region)
    if (
        digest(catalogue) != digest(expected["catalogue"])
        or any(v != expected["traffic"][k] for k, v in traffic.items())
        or traffic["positive_length_on_either_endpoint"]
        or expected["traffic"]["isolated_motion_leads"]
        or any(p["ContentDate"]["Start"][:4] != "2026" for p in products)
    ):
        raise ValueError("Reassess the size search against the new traffic inputs")
    return supports


def _daily(
    path: Path, day: date, wanted: set[bytes], history: History
) -> tuple[int, int, str]:
    """Read bounded batches. Validate the fixed-width prefix before filtering."""
    sha = hashlib.sha256()
    stamp = day.isoformat().encode()
    total = selected = 0
    with path.open("rb") as stream:
        header = stream.readline()
        if header.rstrip(b"\r\n") != _HEADER:
            raise ValueError("Unexpected historical AIS header")
        sha.update(header)
        while lines := stream.readlines(4 * 1024**2):
            total += len(lines)
            sha.update(b"".join(lines))
            for line in lines:
                key = line[:9]
                if not key.isdigit() or line[9:10] != b"," or line[10:20] != stamp:
                    raise ValueError("Unexpected AIS identifier or date")
                if key not in wanted:
                    continue
                row = next(csv.reader([line.decode("latin1")], strict=True))
                if len(row) != len(_HEADER.split(b",")):
                    raise ValueError("Malformed historical AIS record")
                selected += 1
                values = history.setdefault(key.decode(), set())
                length = finite_number(row[12])
                if length is not None and length > 0:
                    values.add(length)
    if not total:
        raise ValueError("Empty historical AIS archive")
    return total, selected, sha.hexdigest()


def _external(raw: bytes, wanted: set[str]) -> tuple[int, History]:
    """Use timestamps and length metadata only. Never touch external chips."""
    if hashlib.sha256(raw).hexdigest() != external._SHA:
        raise ValueError("Changed external vessel metadata")
    history: History = {}
    matches = 0
    for item in csv.DictReader(io.StringIO(raw.decode("utf-8")), strict=True):
        year = datetime.fromtimestamp(int(item["timestamp_s1"]), UTC).year
        if not 2020 <= year <= 2024:
            raise ValueError("Recheck external time overlap")
        token = str(valid_mmsi(item["vessel_mmsi"]))
        if token in wanted:
            matches += 1
            values = history.setdefault(token, set())
            length = finite_number(item["vessel_length"])
            if length is not None and length > 0:
                values.add(length)
    return matches, history


def _summary(supports: list[Row], history: History) -> Row:
    positive = {k for k, values in history.items() if values}
    moving = [
        r for r in supports if r["moving"] and r["spans"] and r["displacement_moving"]
    ]
    return {
        "brackets": len(supports),
        "identities": len({r["mmsi"] for r in supports}),
        "motion_qualified_brackets": len(moving),
        "motion_qualified_identities": len({r["mmsi"] for r in moving}),
        "historical_token_matches": len(history),
        "tokens_with_historical_length": len(positive),
        "tokens_with_conflicting_lengths": sum(len(v) > 1 for v in history.values()),
        "brackets_with_historical_length": sum(r["mmsi"] in positive for r in supports),
        "motion_brackets_with_historical_length": sum(
            r["mmsi"] in positive for r in moving
        ),
        "overlapping_length_source_dates": 0,
        "independently_verified_hull_lengths": 0,
        "size_threshold_m": None,
        "new_eligible_passes": 0,
        "labels_admitted": 0,
    }


def _scan(root: Path, *, rebuild: bool) -> Row:
    supports = _supports()
    tokens = {r["mmsi"] for r in supports}
    wanted = {key.encode() for key in tokens}
    raw = read_metadata(external.OUTPUT / "ship_labels_metadata.csv")
    matched, extra = _external(raw, tokens)
    cache = root / "size/aggregate.json"
    cached = None
    if not rebuild and cache.exists():
        if cache.resolve() != cache:
            raise ValueError("Indirect aggregate path")
        cached = json.loads(read_metadata(cache))
        if digest(cached) != FROZEN:
            raise ValueError("Size aggregate changed")

    hashes = {}
    daily: History = defaultdict(set)
    total = hits = 0
    for d in range(1, 11):
        day = date(2025, 1, d)
        name = f"ais-{day.isoformat()}"
        path = REPO_ROOT / "data/raw" / name / name
        if path.resolve() != path:
            raise ValueError("Indirect AIS archive path")
        if cached is not None:
            hashes[day.isoformat()] = sha256_file(path)
        else:
            count, selected, sha = _daily(path, day, wanted, daily)
            total += count
            hits += selected
            hashes[day.isoformat()] = sha
    if cached is not None:
        if hashes != cached["daily_sha256"]:
            raise ValueError("Historical AIS input changed")
        return dict(cached)
    for token, values in extra.items():
        daily[token].update(values)
    return dict(
        _summary(supports, daily),
        phase8gb_sha256=BASELINE,
        daily_sha256=hashes,
        daily_rows=total,
        daily_rows_matching_token=hits,
        external_metadata_sha256=external._SHA,
        external_rows=external._COUNT,
        external_rows_matching_token=matched,
    )


def screen(root: Path, *, rebuild: bool = False) -> Row:
    """Verify raw file hashes on every run. Force full row replay with rebuild."""
    result = _scan(root, rebuild=rebuild)
    if digest(result) != FROZEN:
        raise ValueError("Size evidence changed")
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--rebuild", action="store_true", help="Read every AIS row")
    args = parser.parse_args()
    result = screen(REPO_ROOT / "data/research/phase8gc", rebuild=args.rebuild)
    print(json.dumps(result, sort_keys=True, indent=2))
