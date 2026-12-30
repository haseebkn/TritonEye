"""Gate 2 reads only the approved Phase 9D range union, at most once."""

from __future__ import annotations

import argparse
import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any

from agents import phase9b, phase9d
from agents.artifacts import REPO_ROOT, digest
from agents.phase5_vv import _range
from agents.phase9d import RUN
from agents.phase9d_sources import ROOT
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
APPROVED = "d1b1e257b28efee5ba31833e338d122937657cf977097c5724fa2dc667da9df3"
MANIFEST = RUN / "acquisition.json"
START = RUN / "start.json"
MODULES = (
    "phase9d_acquire",
    "phase9d_counts",
    "phase9d_run",
    "phase9d_windows",
    "baseline_statistics",
    "phase8f_score",
    "phase8gd_labrador",
    "phase9b_acquire",
    "phase9b_windows",
    "phase9c_run",
    "phase9c_counts",
)


def analysis() -> Row:
    return {m: phase9b._hash(REPO_ROOT / "agents" / (m + ".py")) for m in MODULES}


def plan() -> Row:
    if phase9d.verify() != APPROVED:
        raise ValueError("Unexpected Phase 9D digest")
    record: Row = phase9d._load(phase9d.PUBLIC)["plan"]
    if digest(record) != APPROVED:
        raise ValueError("Plan changed")
    return record


def validate(private: Row, public: Row) -> list[Row]:
    entries: list[Row] = private["entries"]
    selected = set(private["selected_orbits"])
    reserve = set(private["reserve_orbits"])
    clearance = public["clearance"]
    if (
        digest(private) != public["roster_sha256"]
        or phase9d.outline(entries) != public["layout"]
        or len(selected) != clearance["selected_orbits"]
        or len(reserve) != clearance["unopened_reserve_orbits"]
        or selected & reserve
        or digest(sorted(reserve)) != clearance["unopened_reserve_sha256"]
        or not {r["orbit"] for r in entries} <= selected
    ):
        raise ValueError("Changed roster, read layout or reserve")
    return entries


def roster() -> list[Row]:
    public = plan()
    if (
        ROOT.resolve() != ROOT
        or any(p.resolve() != p for p in ROOT.rglob("*"))
        or phase9b._environment() != public["environment"]
    ):
        raise ValueError("Unexpected private path or environment")
    return validate(phase9d._load(phase9d.PRIVATE), public)


def markers(entries: list[Row], started: str) -> dict[Path, Row]:
    products: dict[str, list[Row]] = defaultdict(list)
    for e in entries:
        products[e["candidate"]["product_id"]].append(e)
    records = {}
    for pid, group in products.items():
        first = group[0]
        records[RUN / "exposed" / (pid + ".json")] = dict(
            plan_sha256=APPROVED,
            exposed=True,
            started_utc=started,
            orbit=first["orbit"],
            product_id=pid,
            acquisition_group=first["candidate"]["acquisition_group"],
            windows=[
                dict(
                    token=e["token"],
                    centre_lon_lat=[e["lon"], e["lat"]],
                    storage_radius_m=max(b["bound_m"] for b in e["plan"].values()),
                    storage_xywh={k: v["storage_xywh"] for k, v in e["plan"].items()},
                )
                for e in group
            ],
        )
    return records


def _fetch(key: str, req: phase9d.Request) -> Row:
    try:
        data = _range(*req)
    except (OSError, HTTPException):
        return dict(failure="transport")
    except ValueError as exc:
        if str(exc) != "Short archive byte range":
            raise
        return dict(failure="short_read")
    if len(data) != req[-1]:
        raise ValueError("Invalid range response")
    checksum = hashlib.sha256(data).hexdigest()
    publish_once(RUN / "tiles" / (key + ".bin"), data)
    tile(key, req[-1], checksum)
    return dict(sha256=checksum)


def tile(key: str, length: int, checksum: str) -> bytes:
    data = read_metadata(RUN / "tiles" / (key + ".bin"), length)
    if len(data) != length or hashlib.sha256(data).hexdigest() != checksum:
        raise ValueError("Changed cached tile")
    return data


def acquire(approval: str) -> None:
    if approval != APPROVED or RUN.exists():
        raise ValueError("Need the approved digest and an unopened study")
    code = analysis()
    if phase9d.verify(local=True) != approval:
        raise ValueError("Changed offline replay")
    entries = roster()
    requests = phase9d.requests(entries)
    started = datetime.now(UTC).isoformat()
    records = markers(entries, started)
    start = dict(
        plan_sha256=APPROVED,
        started_utc=started,
        analysis_sha256_lf=code,
        ranges_sha256=digest(sorted(requests)),
    )
    if code != analysis():
        raise ValueError("Analysis changed during preflight")
    RUN.mkdir(exist_ok=False)
    publish_once(START, _json(start))
    for path, record in records.items():
        publish_once(path, _json(record))
    print(
        "Preflight matched. Exposure records written for",
        len(records),
        "products.",
        flush=True,
    )
    saved = {}
    keys = list(requests)
    with ThreadPoolExecutor(max_workers=4) as pool:
        for i in range(0, len(keys), 4):
            batch = {k: pool.submit(_fetch, k, requests[k]) for k in keys[i : i + 4]}
            for k, job in batch.items():
                saved[k] = job.result()
                publish_once(RUN / "receipts" / (k + ".json"), _json(saved[k]))
            if len(saved) % 60 == 0 or len(saved) == len(keys):
                print("Range receipts", len(saved), "of", len(keys), flush=True)
    manifest = dict(
        start=start, finished_utc=datetime.now(UTC).isoformat(), tiles=saved
    )
    publish_once(MANIFEST, _json(manifest))
    check(entries)
    print("Acquisition digest", digest(manifest))
    print("Failed ranges", sum("failure" in v for v in saved.values()))


def check(entries: list[Row]) -> Row:
    manifest = phase9d._load(MANIFEST)
    start = manifest["start"]
    records = markers(entries, start["started_utc"])
    requests = phase9d.requests(entries)
    states = manifest["tiles"]
    if (
        start["plan_sha256"] != APPROVED
        or start["analysis_sha256_lf"] != analysis()
        or start["ranges_sha256"] != digest(sorted(requests))
        or not plan()["registered_utc"]
        < start["started_utc"]
        <= manifest["finished_utc"]
        or _json(start) != read_metadata(START)
        or set(states) != set(requests)
        or set(records) != set((RUN / "exposed").iterdir())
        or any(read_metadata(p) != _json(v) for p, v in records.items())
    ):
        raise ValueError("Changed acquisition, exposure or code")
    files = set()
    receipts = set()
    for key, r in states.items():
        path = RUN / "receipts" / (key + ".json")
        receipts.add(path)
        if read_metadata(path) != _json(r):
            raise ValueError("Changed range receipt")
        if set(r) == {"sha256"}:
            tile(key, requests[key][-1], r["sha256"])
            files.add(RUN / "tiles" / (key + ".bin"))
        elif r not in (dict(failure="transport"), dict(failure="short_read")):
            raise ValueError("Invalid read outcome")
    if files != set((RUN / "tiles").glob("*")) or receipts != set(
        (RUN / "receipts").iterdir()
    ):
        raise ValueError("Unexpected files in range cache")
    return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--acquire", metavar="APPROVED_DIGEST", required=True)
    acquire(parser.parse_args().acquire)
