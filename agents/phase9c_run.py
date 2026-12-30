"""Single controlled read and score, with a separate detector-free replay."""

from __future__ import annotations

import argparse
import hashlib
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from http.client import HTTPException
from pathlib import Path
from typing import Any

import numpy as np

from agents import navigation_intake as intake
from agents import phase8f_sources as src
from agents import phase8gd_plan, phase9a, phase9b_acquire
from agents import phase9c as study
from agents import phase9c_counts as stats
from agents import phase9c_native as native
from agents.artifacts import digest
from agents.navigation_measurements import Measurement
from agents.phase5_vv import _range
from agents.phase9b_windows import WindowError, rank
from agents.phase9c import REPORT, RUN, load
from agents.phase9c_sources import ROOT
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
MANIFEST = RUN / "acquisition.json"
SCORES = RUN / "scores"


def exposures(entries: list[Row], stamp: str, started: str) -> dict[Path, Row]:
    groups: dict[str, list[Row]] = defaultdict(list)
    for e in entries:
        groups[e["candidate"]["product_id"]].append(e)
    out = {}
    for key, rows in groups.items():
        hit = rows[0]["candidate"]
        out[RUN / "exposed" / (key + ".json")] = dict(
            plan_sha256=stamp,
            started_utc=started,
            exposed=True,
            product_id=key,
            orbit=rows[0]["orbit"],
            acquisition_group=hit["acquisition_group"],
            windows=[
                dict(
                    token=r["token"],
                    centre_lon_lat=[r["lon"], r["lat"]],
                    storage_radius_m=max(b["bound_m"] for b in r["plan"].values()),
                )
                for r in rows
            ],
        )
    return out


def fetch(key: str, req: study.Request) -> Row:
    try:
        data = _range(*req)
    except (OSError, HTTPException):
        return dict(failure="transport")
    except ValueError as exc:
        if str(exc) != "Short archive byte range":
            raise
        return dict(failure="short_read")
    if len(data) != req[-1]:
        raise ValueError("Invalid range length")
    publish_once(RUN / "tiles" / (key + ".bin"), data)
    return dict(sha256=hashlib.sha256(data).hexdigest())


def acquire(stamp: str) -> None:
    if RUN.exists():
        raise ValueError("Already opened")
    entries = study.roster(stamp)
    allowed = study.requests(entries)
    started = datetime.now(UTC).isoformat()
    markers = exposures(entries, stamp, started)
    RUN.mkdir(exist_ok=False)
    for path, row in markers.items():
        publish_once(path, _json(row))
    saved = {}
    keys = list(allowed)
    print("Pass records written before opening", len(markers), "products", flush=True)
    with ThreadPoolExecutor(max_workers=4) as workers:
        for i in range(0, len(keys), 4):
            jobs = {k: workers.submit(fetch, k, allowed[k]) for k in keys[i : i + 4]}
            for k, job in jobs.items():
                saved[k] = job.result()
            if len(saved) % 40 == 0 or len(saved) == len(keys):
                print("Range receipts", len(saved), "of", len(keys), flush=True)
    manifest = dict(
        plan_sha256=stamp,
        started_utc=started,
        finished_utc=datetime.now(UTC).isoformat(),
        tiles=saved,
    )
    publish_once(MANIFEST, _json(manifest))
    print("Acquisition digest", digest(manifest))
    print("Failed reads", sum("failure" in v for v in saved.values()))


def tile(key: str, length: int, sha: str) -> bytes:
    body = read_metadata(RUN / "tiles" / (key + ".bin"), length)
    if len(body) != length or hashlib.sha256(body).hexdigest() != sha:
        raise ValueError("Changed tile evidence")
    return body


def check(entries: list[Row], stamp: str) -> Row:
    manifest = load(MANIFEST)
    allowed = study.requests(entries)
    markers = exposures(entries, stamp, manifest["started_utc"])
    if (
        set(allowed) != set(manifest["tiles"])
        or manifest["plan_sha256"] != stamp
        or manifest["started_utc"] <= load(study.PUBLIC)["plan"]["registered_utc"]
        or manifest["finished_utc"] < manifest["started_utc"]
        or set(markers) != set((RUN / "exposed").iterdir())
        or any(read_metadata(p) != _json(v) for p, v in markers.items())
    ):
        raise ValueError("Changed exposure or acquisition")
    files = set()
    for key, r in manifest["tiles"].items():
        if "sha256" in r:
            tile(key, allowed[key][-1], r["sha256"])
            files.add(RUN / "tiles" / (key + ".bin"))
        elif r.get("failure") not in ("transport", "short_read"):
            raise ValueError("Unrecognized read failure")
    if files != set((RUN / "tiles").glob("*")):
        raise ValueError("Unexpected cache contents")
    return manifest


def decode(entry: Row, manifest: Row) -> tuple[np.ndarray[Any, Any], Row]:
    pending = phase9b_acquire._requests(entry)
    states = manifest["tiles"]
    for k in pending:
        if "failure" in states[k]:
            raise WindowError(states[k]["failure"])
    hit = entry["candidate"]
    folder, archive = src.annotations(ROOT, hit, True)
    if archive != entry["archive"]:
        raise ValueError("Changed annotation")

    def read(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        key = phase8gd_plan.key(prefix, item, offset, length)
        if key not in pending:
            raise ValueError("Unplanned tile")
        pending.pop(key)
        return tile(key, length, states[key]["sha256"])

    window = entry["window"]
    raw = []
    calibrated = []
    checks = []
    for pol in native.BANDS:
        doc, cal = intake._metadata(folder, hit, pol)
        tif = native.raster(folder, archive, pol)
        tiles, rect = intake._plan(tif, cal, window, doc)
        band = entry["plan"][pol]
        if (
            rect != band["storage_xywh"]
            or tif.spans != band["directory"]
            or [tif.tile_width, tif.tile_height] != band["tile_size"]
            or tif.ranges(tiles) != band["tile_xy_offset_length"]
        ):
            raise ValueError("Changed storage plan")
        try:
            dn = np.ascontiguousarray(tif.decode(read, window, tiles), dtype="<u2")
        except ValueError as exc:
            if "TIFF" not in str(exc):
                raise
            raise WindowError("decode") from exc
        if dn.shape != (512, 512) or not dn.all():
            raise WindowError("invalid_sample")
        try:
            sigma, cal_check = intake._calibrate(dn, cal, *window[:2])
        except ValueError as exc:
            raise WindowError("calibration") from exc
        raw.append(dn)
        calibrated.append(sigma)
        checks.append(cal_check)
    if pending:
        raise ValueError("Missing planned tile")
    image = np.ascontiguousarray(calibrated, dtype="<f4")
    if not np.isfinite(image).all() or (image <= -60).any():
        raise WindowError("incomplete_support")
    return image, dict(
        dn_sha256=hashlib.sha256(np.stack(raw).tobytes()).hexdigest(),
        sigma_sha256=hashlib.sha256(image.tobytes()).hexdigest(),
        calibration=checks,
    )


def compare(entry: Row, ranked: Row) -> Row:
    rows = ranked["rows"]
    ref = ranked["reference"]["rows"]
    if (
        ranked["rule"] != phase9a.RULE
        or ranked["hh_cutoff_db"] != phase9a.HH_CUTOFF_DB
        or [(p["xy"], p["reason"]) for p in rows]
        != [(p["xy"], p["reason"]) for p in ref]
        or ranked["priority_xy"] != [p["xy"] for p in ref if p["reason"] != "defer"]
        or ranked["strict_xy"] != [p["xy"] for p in rows if p["strict"]]
        or any(p not in ranked["priority_xy"] for p in ranked["strict_xy"])
    ):
        raise ValueError("Reference or strict subset changed")
    x, y = entry["forecast"]["target"]
    a, b = entry["window"][:2]
    return stats.compare(rows, (x - a, y - b))


def evaluate(stamp: str, *, score: bool) -> Row:
    entries = study.roster(stamp)
    manifest = check(entries, stamp)
    if score:
        if REPORT.exists():
            raise ValueError("Already published")
        SCORES.mkdir(exist_ok=False)
    cases = []
    hashes = []
    for entry in entries:
        path = SCORES / (entry["token"] + ".json")
        previous = {} if score else load(path)
        try:
            image, calibration = decode(entry, manifest)
            ranked = rank(image) if score else previous["ranking"]
            item = dict(
                failure=None,
                ranking=ranked,
                calibration=calibration,
                result=compare(entry, ranked),
            )
        except WindowError as exc:
            item = dict(failure=str(exc), result=None)
        item["token"] = entry["token"]
        if score:
            publish_once(path, _json(item))
        if read_metadata(path) != _json(item):
            raise ValueError("Saved score mismatch")
        hashes.append(digest(item))
        cases.append(
            {k: entry.get(k) for k in ("group", "ship", "voyage", "size", "orbit")}
            | item
        )
        if score and len(cases) % 10 == 0:
            print("Accounted for", len(cases), "windows", flush=True)
    if {p.name for p in SCORES.iterdir()} != {r["token"] + ".json" for r in entries}:
        raise ValueError("Unexpected score files")
    allowed = study.requests(entries)
    acquired = {k for k, v in manifest["tiles"].items() if "sha256" in v}
    out = dict(
        plan_sha256=stamp,
        acquisition_sha256=digest(manifest),
        scores_sha256=digest(hashes),
        exposed_windows=len(entries),
        acquired_ranges=len(acquired),
        acquired_bytes=sum(allowed[k][-1] for k in acquired),
        groups=stats.aggregate(cases),
        gate_m=100,
        labels_admitted=0,
        recall=None,
        precision=None,
        automatic_promotion=False,
    )
    if score:
        publish_once(REPORT, _json(dict(report=out, report_sha256=digest(out))))
    return out


def verify(local: bool = False) -> Row:
    stamp = study.verify()
    published = load(REPORT)
    report: Row = published["report"]
    plan = load(study.PUBLIC)["plan"]["layout"]
    if (
        digest(report) != published["report_sha256"]
        or report["plan_sha256"] != stamp
        or report["exposed_windows"] != plan["windows"]
        or report["acquired_ranges"] > plan["ranges"]
        or report["acquired_bytes"] > plan["compressed_bytes"]
        or report["automatic_promotion"]
        or report["labels_admitted"]
        or report["recall"] is not None
        or report["precision"] is not None
    ):
        raise ValueError("Published scope or evidence changed")
    for key, group in plan["groups"].items():
        result = report["groups"][key]
        if (
            result["planned"] != group["windows"]
            or result["scored"] + sum(result["failures"].values()) != result["planned"]
        ):
            raise ValueError("Missing outcomes")
    if local and _json(report) != _json(evaluate(stamp, score=False)):
        raise ValueError("Offline replay differs")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    action = parser.add_mutually_exclusive_group(required=True)
    action.add_argument("--acquire", metavar="PLAN_DIGEST")
    action.add_argument("--score", metavar="PLAN_DIGEST")
    action.add_argument("--verify", action="store_true")
    action.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.acquire:
        acquire(args.acquire)
    else:
        if args.score:
            evaluate(args.score, score=True)
        results = verify(args.local)
        print("Report digest", digest(results))
        groups = results["groups"]
        for name, g in [(k, groups[k]) for k in ("gps", "near_prior", "ais")] + list(
            groups["ais_reported_length"].items()
        ):
            c = g["by_radius_m"]["100"]
            print(
                name,
                "scored",
                g["scored"],
                "raw",
                c["raw"],
                "priority",
                c["priority"],
                "strict",
                c["strict"],
                "losses",
                g["losses"],
            )
        print("Primary decision", groups["gps"]["decision"])
