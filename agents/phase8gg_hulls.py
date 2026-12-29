"""Historical registry leads only. GFW v3, CC BY-NC 4.0, private research cache."""

from __future__ import annotations

import csv
import hashlib
import io
import json
from collections import defaultdict
from pathlib import Path
from typing import Any

from agents.ais_validation import finite_number
from agents.artifacts import REPO_ROOT
from agents.phase8gf_ais import _targets
from agents.public_cache import read_metadata

ROOT = REPO_ROOT / "data/research/phase8gg/hulls"
NAME = "fishing-vessels-v3.csv"
DOI = "10.5281/zenodo.14982712"
LICENCE = "cc-by-nc-4.0"
FILES = {
    NAME: "3c62c6be482c4525cd8e187349ee27216b93d0b95d54f234e192c11733dc2c55",
    "14982712.json": "560e857a564802c597e015c3b9d8b7fb1d836547eabc32024e138a9a26d19f1d",
    "schema.json": "ff1a69f252afd358b353f19c4964ddebefedb688955d43c79a8672fdcd2a5f4b",
}


def _read(root: Path, key: str) -> bytes:
    path = root / key
    if path.resolve() != path:
        raise ValueError("Indirect archive path")
    body = read_metadata(path, 115_000_000 if key == NAME else 50_000)
    if hashlib.sha256(body).hexdigest() != FILES[key]:
        raise ValueError("Changed registry archive")
    return body


def _compare(
    stream: io.TextIOBase, columns: list[str], wanted: set[str], motion: set[str]
) -> dict[str, int]:
    rows = csv.reader(stream, strict=True)
    if next(rows, None) != columns:
        raise ValueError("Changed registry schema")
    token, year, length, source = (
        columns.index(k)
        for k in ("mmsi", "year", "length_m_registry", "registries_listed")
    )
    matches: set[str] = set()
    sizes: dict[str, set[float]] = defaultdict(set)
    sourced: set[str] = set()
    years: set[int] = set()
    count = hits = 0
    for record in rows:
        if (
            len(record) != len(columns)
            or not record[year].isascii()
            or not record[year].isdigit()
        ):
            raise ValueError("Malformed annual record")
        years.add(int(record[year]))
        count += 1
        key = record[token]
        if key not in wanted:
            continue
        matches.add(key)
        hits += 1
        value = finite_number(record[length])
        if value is not None and value > 0:
            sizes[key].add(value)
            if record[source].strip().upper() not in {"", "NULL", "NA", "[]", "NONE"}:
                sourced.add(key)
    if not years or min(years) < 2012 or max(years) > 2024:
        raise ValueError("Reassess annual registry coverage")
    return dict(
        rows=count,
        first_year=min(years),
        last_year=max(years),
        matching_rows=hits,
        matching_identities=len(matches),
        identities_with_registry_length=len(sizes),
        identities_with_named_registry_and_length=len(sourced),
        multiple_registry_lengths=sum(len(v) > 1 for v in sizes.values()),
        matching_motion_identities=len(motion & matches),
        motion_identities_with_registry_length=len(motion & sizes.keys()),
    )


def screen(root: Path = ROOT) -> dict[str, Any]:
    record = json.loads(_read(root, "14982712.json"))
    metadata = record["metadata"]
    if metadata["doi"] != DOI or metadata["license"]["id"] != LICENCE:
        raise ValueError("Recheck archive licence")
    columns = [r["name"] for r in json.loads(_read(root, "schema.json"))]
    body = _read(root, NAME)
    expected = next(row for row in record["files"] if row["key"] == NAME)
    if (
        len(body) != expected["size"]
        or "md5:" + hashlib.md5(body, usedforsecurity=False).hexdigest()
        != expected["checksum"]
    ):
        raise ValueError("Changed registry table")
    wanted, leads = _targets()
    motion = {r["token"] for r in leads}
    with io.TextIOWrapper(io.BytesIO(body), encoding="utf-8-sig", newline="") as stream:
        result = _compare(stream, columns, wanted, motion)
    if any(r["start"].year <= result["last_year"] for r in leads):
        raise ValueError("Recheck historical overlap")
    return dict(
        doi=DOI,
        licence=LICENCE,
        sha256=FILES.copy(),
        identities_checked=len(wanted),
        **result,
        verified_assignments=0,
        independently_measured_lengths=0,
        labels_admitted=0,
    )
