"""Phase 8F known-ship detection study: freeze first, read imagery later.

freeze and verify use metadata only. fetch, read and score need the owner's
separate imagery approval, recorded as approval.json in the private study
folder and naming the exact protocol digest. No model is trained or promoted.
"""

import argparse
import hashlib
import io
import json
import shutil
from collections import Counter
from http.client import HTTPException
from pathlib import Path
from typing import Any

import numpy as np
import scipy

from agents import navigation_intake as intake
from agents import phase5_hh as hh
from agents import phase8f_score as scoring
from agents import phase8f_sources as sources
from agents import phase75 as ranking
from agents.artifacts import REPO_ROOT, sha256_file
from agents.calibration import CalibrationError
from agents.phase8f_sources import encode, save
from agents.public_cache import PublicCacheError, publish_once, read_metadata

Row = dict[str, Any]
SEAL = REPO_ROOT / "docs/evidence/phase8f_preregistration.json"
VERSIONS = {"numpy": "2.5.4", "scipy": "1.18.1"}
MIN_FREE = 8 * 1024**3
V7_V8_SHIPS = ("Maria S. Merian", "Meteor")
# Every agents module that ran in a traced survey, crop reader and scorer, then
# the modules that only supply pinned constants to them. The synthetic run in
# tests/unit/test_phase8f.py fails if a module it calls is missing.
MODULES = (
    "acquisition",
    "ais_validation",
    "artifacts",
    "azimuth_motion",
    "calibration",
    "hh_hv_blind_return",
    "hh_hv_candidates",
    "hh_hv_native",
    "hh_hv_shoreline",
    "m184_motion",
    "mastertrack",
    "navigation_archive",
    "navigation_exposure",
    "navigation_intake",
    "navigation_measurements",
    "navigation_raster",
    "navigation_timing",
    "phase5_hh",
    "phase75",
    "phase8a_context",
    "phase8a_pangaea",
    "phase8a_r2r",
    "phase8e_cohort",
    "phase8e_screen",
    "phase8f",
    "phase8f_forecast",
    "phase8f_geoid",
    "phase8f_score",
    "phase8f_shore",
    "phase8f_sources",
    "public_cache",
    "track_geometry",
    # Constants only.
    "hh_hv_blind_pack",
    "navigation_annotation",
    "navigation_water",
    "phase7",
    "public_tracks",
    "voyage_overlap",
)


def require(condition: object, reason: str) -> None:
    if not condition:
        raise ValueError(reason)


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def load(path: Path, limit: int = 64 * 1024**2) -> Any:
    require(path.resolve() == path.absolute(), "Redirected study file")
    return json.loads(read_metadata(path, limit))


def versions() -> Row:
    return {"numpy": np.__version__, "scipy": scipy.__version__}


def roster(rows: list[Row]) -> list[Row]:
    """Everything a scorer needs, fixed before any measurement is opened."""
    return [
        {
            k: r[k]
            for k in (
                "ship voyage product candidate forecast archive source shore_m ice"
            ).split()
        }
        for r in sorted(rows, key=lambda r: str(r["product"]))
        if r["selected"]
    ]


def outline(rows: list[Row]) -> Row:
    """Public counts. No product, position or time of a pass."""
    chosen = [r for r in rows if r["selected"]]
    strata = scoring.RULES["strata"]
    return {
        "leads": len(rows),
        "outcomes": dict(Counter(r["status"] for r in rows)),
        "selected": len(chosen),
        "by_ship": dict(Counter(r["ship"] for r in chosen)),
        "by_voyage": dict(Counter(r["voyage"] for r in chosen)),
        "ice": sum(r["ice"] for r in chosen),
        "near_shore": sum(r["shore_m"] < strata["near_shore_m"] for r in chosen),
        "under_way": sum(
            r["forecast"]["speed_m_s"] >= strata["under_way_m_s"] for r in chosen
        ),
        "by_pass": dict(Counter(r["forecast"]["pass"] for r in chosen)),
        "raster_bytes": sum(
            size
            for r in chosen
            for name, (size, _) in r["archive"]["listing"].items()
            if name.startswith("measurement/")
        ),
    }


def protocol(cohort: Row) -> bytes:
    """Code and rules are recomputed. The cohort block is carried by the seal."""
    return encode(
        {
            "schema": "phase8f.preregistration.v1",
            "question": "How often does Phase 7.5 list a known research ship?",
            "sampling": sources.RULES,
            "analysis": scoring.RULES,
            "numeric_versions": VERSIONS,
            "sha256_lf": {
                f"agents/{m}.py": sha(
                    (REPO_ROOT / f"agents/{m}.py").read_bytes().replace(b"\r\n", b"\n")
                )
                for m in MODULES
            },
            "cohort": cohort,
            "imagery_opened": False,
            "imagery_approval": "separate, by the owner, for this exact digest",
        }
    )


def commitment(rows: list[Row]) -> Row:
    chosen = roster(rows)
    return {
        "counts": outline(rows),
        "survey_sha256": sha(encode(rows)),
        "roster_sha256": sha(encode(chosen)),
        "navigation": sorted(
            (
                {"voyage": v, **dict(s)}
                for v, s in {
                    r["voyage"]: tuple(sorted(r["source"].items())) for r in chosen
                }.items()
            ),
            key=lambda s: str(s["voyage"]),
        ),
    }


def lock(create: list[Row] | None = None) -> str:
    """Verify, or with a finished survey create, the public seal."""
    if create is not None:
        body = protocol(commitment(create))
        with SEAL.open("xb") as stream:
            stream.write(body)
    saved = read_metadata(SEAL).replace(b"\r\n", b"\n")
    require(protocol(json.loads(saved)["cohort"]) == saved, "Phase 8F protocol drift")
    return sha(saved)


def frozen(root: Path) -> tuple[str, list[Row]]:
    """The seal plus the private roster it commits to."""
    seal = lock()
    cohort = load(SEAL)["cohort"]
    rows: list[Row] = load(root / "roster.json")
    require(sha(encode(rows)) == cohort["roster_sha256"], "Changed roster")
    return seal, rows


def freeze(root: Path, offline: bool) -> str:
    require(not SEAL.exists(), "Already frozen")
    require(versions() == VERSIONS, "Use the frozen numerical environment")
    leads = load(root / "leads.json")["passes"]
    rows = sources.survey(root, leads, offline)
    # A second pass from saved files only must give the same bytes.
    replay = sources.survey(root, leads, True, lambda *_: None)
    require(encode(rows) == encode(replay), "Survey does not replay offline")
    save(root / "survey.json", rows)
    save(root / "roster.json", roster(rows))
    return lock(rows)


def approved(root: Path) -> tuple[str, list[Row]]:
    """Refuse any imagery step without the owner's approval of this digest."""
    seal, rows = frozen(root)
    path = root / "approval.json"
    require(path.exists(), "Imagery not approved by the owner")
    note = load(path)
    require(
        note.get("protocol") == seal and note.get("imagery_approved") is True,
        "Approval is for a different protocol",
    )
    require(versions() == VERSIONS, "Use the frozen numerical environment")
    return seal, rows


def _paths(root: Path, cache: Path, row: Row) -> tuple[Path, Path]:
    hit = row["candidate"]
    return (
        sources.folder(cache, hit),
        root / "crops" / (hit["acquisition_group"] + ".json"),
    )


def decode(folder: Path, row: Row) -> tuple[bytes, Row]:
    """Calibrate the one frozen window. Reads only the tiles that cover it."""
    hit = row["candidate"]
    plan: Row = {
        "window": row["forecast"]["window"],
        "tiles": [],
        "read_windows": [],
    }
    for band in hh._BANDS:
        doc, cal = intake._metadata(folder, hit, band)
        with hh.Raster(folder / f"measurement/iw-{band.lower()}.tiff") as raster:
            tiles, extent = intake._plan(raster, cal, plan["window"], doc)
        plan["tiles"].append(sorted(map(list, tiles)))
        plan["read_windows"].append(extent)
    payload = hh._crop(plan, folder, {"candidate": hit})
    return payload, plan


def fetch(root: Path, cache: Path, *, close: str = "", keep: bool = True) -> int:
    """Download, check and crop each pass in turn. Shows no detection result.

    A stopped run resumes. Files that match their frozen checksums but cannot be
    decoded are technical failures. Files that cannot be obtained stop the run.
    close names the one pass, by acquisition group, to record as unavailable, so
    an outage or a full disk can never fail the passes that follow.
    """
    seal, rows = approved(root)
    require(not (root / "result.json").exists(), "Already scored")
    groups = {r["candidate"]["acquisition_group"] for r in rows}
    require(not close or close in groups, "Unknown pass to close")
    cache.mkdir(parents=True, exist_ok=True)
    for row in rows:
        folder, receipt = _paths(root, cache, row)
        if receipt.exists():
            continue
        prefix, files = row["archive"]["prefix"], row["archive"]["listing"]
        record: Row = {"protocol": seal, "product": row["product"], "failure": None}
        missing = sum(s for n, (s, _) in files.items() if not (folder / n).exists())
        require(
            shutil.disk_usage(cache).free > MIN_FREE + missing,
            "Stopped: low disk space",
        )
        hashes = {}
        try:
            for name, (size, tag) in sorted(files.items()):
                item = intake.Measurement(name, size, tag)
                if not (folder / name).exists():
                    intake._stage(folder, prefix, item, None)
                hashes[name] = intake._local(folder / name, item)
            require(
                all(
                    hashes[k] == v
                    for k, v in row["archive"]["annotation_sha256"].items()
                ),
                "Changed annotation",
            )
        except (OSError, ValueError, HTTPException, PublicCacheError) as exc:
            if close != row["candidate"]["acquisition_group"]:
                raise
            record["failure"] = f"source unavailable ({type(exc).__name__})"
        if record["failure"] is None:
            record["source_sha256"] = hashes
            try:
                payload, plan = decode(folder, row)
                publish_once(receipt.with_suffix(".npy"), payload)
                record |= {"file_sha256": sha(payload), "plan": plan}
            except (ValueError, ArithmeticError, CalibrationError) as exc:
                record["failure"] = f"unreadable window ({type(exc).__name__})"
        save(receipt, record)
        if not keep:
            shutil.rmtree(folder)
        print(
            "Ready", sum(_paths(root, cache, r)[1].exists() for r in rows), flush=True
        )
    return len(rows)


def score(root: Path, cache: Path) -> Row:
    """Rank every frozen crop once, then publish the private and public results."""
    seal, rows = approved(root)
    cases = []
    for row in rows:
        _, receipt = _paths(root, cache, row)
        require(receipt.exists(), "Every pass needs a crop or a recorded failure")
        record = load(receipt)
        require(
            record["protocol"] == seal and record["product"] == row["product"],
            "Crop from another protocol",
        )
        result = None
        if record["failure"] is None:
            path = receipt.with_suffix(".npy")
            require(sha256_file(path) == record["file_sha256"], "Changed crop")
            image = np.load(io.BytesIO(path.read_bytes()), allow_pickle=False)
            x, y = row["forecast"]["window"][:2]
            px, line = row["forecast"]["target"]
            try:
                ranked = ranking.rank(image)["rows"]
            except ValueError as exc:
                record["failure"] = f"window not scorable ({exc})"
            else:
                result = scoring.window(ranked, (px - x, line - y))
        cases.append(
            {k: row[k] for k in ("ship", "voyage", "product", "shore_m", "ice")}
            | {
                "speed_m_s": row["forecast"]["speed_m_s"],
                "pass": row["forecast"]["pass"],
                "ship_in_v7_v8": row["ship"] in V7_V8_SHIPS,
                "failure": record["failure"],
                "result": result,
            }
        )
    summary = scoring.summarize(cases) | {"protocol": seal}
    save(root / "result.json", {"protocol": seal, "cases": cases})
    save(root / "summary.json", summary)
    return summary


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    sub.add_parser("freeze").add_argument("--online", action="store_true")
    sub.add_parser("verify")
    sub.add_parser("replay", help="Repeat the survey offline against the seal")
    get = sub.add_parser("fetch", help="Needs approval.json")
    get.add_argument("--close", default="", metavar="ACQUISITION_GROUP")
    get.add_argument("--discard-rasters", action="store_true")
    sub.add_parser("score", help="Needs approval.json")
    args = parser.parse_args()
    root, cache = sources.ROOT, sources.CACHE
    if args.action == "freeze":
        print(freeze(root, not args.online))
    elif args.action == "verify":
        print(lock())
    elif args.action == "replay":
        seal, _ = frozen(root)
        rows = sources.survey(root, load(root / "leads.json")["passes"], True)
        require(
            commitment(rows) == load(SEAL)["cohort"], "Survey differs from the seal"
        )
        print(seal)
    elif args.action == "fetch":
        print(fetch(root, cache, close=args.close, keep=not args.discard_rasters))
    else:
        print(encode(score(root, cache)).decode(), end="")


if __name__ == "__main__":
    main()
