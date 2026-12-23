"""Recheck Phase 2 candidates against one-second ship navigation, without pixels."""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any
from zipfile import BadZipFile

from agents.artifacts import REPO_ROOT, digest
from agents.ingest.storage import STORAGE_BLOCKED_EXIT, StorageBlockedError
from agents.mastertrack import PROFILES, bracket, read_seconds, refine
from agents.mastertrack_source import ARCHIVES as ARCHIVES
from agents.mastertrack_source import ensure_archive
from agents.navigation_annotation import ensure_annotation
from agents.navigation_exposure import check_exposure
from agents.navigation_timing import estimate
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT
from agents.public_tracks import SOURCES

PHASE2 = REPO_ROOT / "docs/evidence/public_navigation_20261211.json"
PHASE2_RUN = "147d2c1d1599f9822963ace28408355ee54447edaf91c793ff70f56763b92969"
OUTPUT = ROOT / "refinement"
Row = dict[str, Any]


def _inputs() -> tuple[Row, dict[str, list[Row]]]:
    """Require the exact aggregate and the corresponding private run."""
    receipt = json.loads(read_metadata(PHASE2))
    if digest(receipt) != PHASE2_RUN:
        raise ValueError("Phase 2 release mismatch")
    folder = ROOT / "runs" / PHASE2_RUN
    private = json.loads(read_metadata(folder / "private.json"))
    region = json.loads(read_metadata(AREA))["features"][0]["geometry"]
    if (
        digest(private) != receipt["private_evidence_sha256"]
        or digest(region) != receipt["area_sha256"]
        or digest(json.loads(read_metadata(folder / "public_summary.json")))
        != PHASE2_RUN
        or private["voyages"].keys() != ARCHIVES.keys()
    ):
        raise ValueError("Phase 2 inputs do not match the saved evidence")
    return region, {v: private["voyages"][v]["candidates"] for v in ARCHIVES}


def _summarize(rows: list[Row]) -> Row:
    direct = [r for r in rows if r["status"] == "direct_navigation"]
    shifts = [r["midpoint_shift_m"] for r in direct]
    return {
        "candidates": len(rows),
        "outcomes": dict(Counter(r["status"] for r in rows)),
        "bracketing_samples": sum(r["sample_count"] for r in rows),
        "flags": {
            k: sum(r["flag_counts"].get(k, 0) for r in rows)
            for k in ("1", "2", "3", "INTERP", "GAP")
        },
        "median_midpoint_shift_m": round(median(shifts), 1) if shifts else None,
        "max_midpoint_shift_m": round(max(shifts), 1) if shifts else None,
        "max_displacement_during_slice_m": (
            round(max(r["displacement_m"] for r in direct), 1) if direct else None
        ),
    }


def assess(*, download: bool = False) -> tuple[Row, Row]:
    area, candidates = _inputs()
    priority = [
        c
        for group in candidates.values()
        for c in group
        if c["polarization"] == "VV/VH"
    ]
    if len(priority) != 1:
        raise ValueError("Expected one Phase 2 VV/VH candidate")
    exposure = check_exposure(priority[0])
    voyages: Row = {}
    windows: dict[str, list[Row]] = {}
    for voyage, hits in candidates.items():
        archive = ARCHIVES[voyage]
        path = ensure_archive(voyage, ROOT / "high_rate", offline=not download)
        seconds = read_seconds(path, voyage, [bracket(c) for c in hits])
        rows = [refine(c, seconds, area) for c in hits]
        windows[voyage] = rows
        voyages[voyage] = {
            "doi": archive.doi,
            "license": SOURCES[voyage].license,
            "archive_sha256": archive.sha256,
            "archive_bytes": archive.size,
            "archive_rows": sum(PROFILES[voyage][1]),
            **_summarize(rows),
        }
    all_rows = [r for group in windows.values() for r in group]
    by_pol = {
        pol: _summarize([r for r in all_rows if r["polarization"] == pol])
        for pol in ("VV/VH", "HH/HV")
    }
    priority_row = next(row for row in all_rows if row["polarization"] == "VV/VH")
    timing = estimate(
        ensure_annotation(ROOT / "high_rate", offline=not download),
        priority[0],
        priority_row,
    )
    private = {"phase2_run": PHASE2_RUN, "windows": windows, "vv_vh_timing": timing}
    summary = {
        "schema": "tritoneye.navigation_refinement.v1",
        "status": "navigation_only",
        "phase2_run": PHASE2_RUN,
        "private_evidence_sha256": digest(private),
        "archive_rows": sum(v["archive_rows"] for v in voyages.values()),
        "voyages": voyages,
        "totals": _summarize(all_rows),
        "by_polarization": by_pol,
        "vv_vh_exposure": exposure,
        "vv_vh_timing": {
            k: timing[k]
            for k in (
                "status",
                "extract_sha256",
                "offset_from_midpoint_s",
                "movement_from_midpoint_m",
                "difference_from_line_clock_ms",
            )
            if k in timing
        },
        "native_row_time_verified": False,
        "valid_pixels_verified": False,
        "identity_verified": False,
        "training_approved": False,
        "labels_admitted": 0,
    }
    return summary, private


def _encode(row: Row) -> bytes:
    return (json.dumps(row, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--download",
        action="store_true",
        help="Fetch missing public ZIPs and annotation metadata",
    )
    mode.add_argument("--verify", type=Path, help="Verify an aggregate offline")
    args = parser.parse_args(argv)
    try:
        public, local = assess(download=args.download)
        key = digest(public)
        folder = OUTPUT / key
        if args.verify:
            if digest(json.loads(read_metadata(args.verify))) != key:
                raise ValueError("Refinement aggregate differs from replay")
            if digest(json.loads(read_metadata(folder / "private.json"))) != digest(
                local
            ):
                raise ValueError("Refinement private evidence differs from replay")
        else:
            publish_once(folder / "private.json", _encode(local))
            publish_once(folder / "public_summary.json", _encode(public))
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "status": public["status"],
                    "imagery_cleared": False,
                    **public["totals"],
                }
            )
        )
        return 0
    except StorageBlockedError as exc:
        print(str(exc), file=sys.stderr)
        return STORAGE_BLOCKED_EXIT
    except (
        BadZipFile,
        ValueError,
        OSError,
        KeyError,
        TypeError,
        IndexError,
        OverflowError,
    ) as exc:
        print(f"Navigation refinement incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
