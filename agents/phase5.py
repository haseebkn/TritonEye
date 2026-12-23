"""Freeze offshore split reservations and audit the Phase 5 open-data collection.

The plan depends on survey metadata alone. The private index resolves actual
arrays and their provenance. Public receipts contain no tracks or detections.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import Counter
from datetime import date
from http.client import HTTPException
from itertools import combinations
from pathlib import Path as Path
from typing import Any

import numpy as np

from agents import navigation_archive, phase5_hh, phase5_observations, phase5_vv
from agents.artifacts import REPO_ROOT
from agents.artifacts import digest as digest
from agents.navigation_exposure import _GUARD_M, _xy
from agents.navigation_intake import _target as _target
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT
from agents.public_navigation import _json as _json

archive = navigation_archive
hh = phase5_hh
obs = phase5_observations
vv = phase5_vv

Row = dict[str, Any]
OUTPUT = ROOT / "phase5"
EVIDENCE = REPO_ROOT / "docs/evidence"
OBSERVATIONS = EVIDENCE / "phase5_observations_20261213.json"
PLAN_SHA = "210a9564993e33e50d1a654e3068a2ed558588dfcaa363887af714ba47999830"
HH_SHA = "ca95d5484a3c4ea7c4f52dc9906ba5f03b724468934dbd0ec11f21266be41c13"
OBS_SHA = "47ced176cbff02adc4d86284bd636b35ad3eb5e2ea3aba9c4627a550293e2ef7"
# Fixed before looking at new survey imagery. Central already had one
# development crop in 2022. No eastern/western dates may join development.
BLOCKS = {
    "central": ("train", (2022, 2023)),
    "west": ("validation", (2024,)),
    "east": ("test", (2025,)),
}
GAP_DAYS = 90
MAX_STORAGE_M = 20000


def _read(path: Path) -> bytes:
    if path.resolve() != path.absolute():
        raise ValueError("Indirect collection path")
    return read_metadata(path)


def _checked(path: Path, expected: str) -> Row:
    row = json.loads(_read(path))
    if not isinstance(row, dict) or digest(row) != expected:
        raise ValueError(f"Changed collection evidence in {path.name}")
    return row


def reserve(rows: list[Row], anchors: Row) -> Row:
    """Apply geographic and chronological blocking before checking downloads."""
    if set(anchors) != set(BLOCKS):
        raise ValueError("Unexpected survey sites")
    points = [_xy(*anchors[s]) for s in BLOCKS]
    separation = min(math.dist(a, b) for a, b in combinations(points, 2))
    if not math.isfinite(separation) or separation <= 2 * MAX_STORAGE_M + _GUARD_M:
        raise ValueError("Survey storage envelopes too close")
    dates: dict[str, list[date]] = {name: [] for name, _ in BLOCKS.values()}
    groups: Row = {}
    for row in rows:
        group, site = row["group"], row["site"]
        if group in groups or site not in BLOCKS:
            raise ValueError("Duplicate acquisition or unknown site")
        day = date.fromisoformat(row["date"])
        split, years = BLOCKS[site]
        if day.year not in years:
            split = "excluded"
        else:
            dates[split].append(day)
        groups[group] = {"date": row["date"], "site": site, "reservation": split}
    if not all(dates.values()):
        raise ValueError("Missing a time block")
    gaps = [
        (min(dates[b]) - max(dates[a])).days
        for a, b in (("train", "validation"), ("validation", "test"))
    ]
    if min(gaps) < GAP_DAYS:
        raise ValueError("Insufficient temporal separation")
    return {
        "schema": "tritoneye.phase5_reservations.v1",
        "discovery_sha256": archive.VV,
        "schedule_sha256": digest(rows),
        "storage_clearance_lower_bound_m": math.floor(separation - 2 * MAX_STORAGE_M),
        "temporal_gaps_days": gaps,
        "reservations": groups,
        "training_approved": False,
        "evaluation_approved": False,
    }


def plan() -> tuple[list[Row], Row]:
    rows = vv.plan()
    if digest(rows) != PLAN_SHA:
        raise ValueError("Schedule drift, review before splitting")
    data = archive._source("vv_discovery", "vv_discovery/runs", archive.VV)
    return rows, reserve(rows, data["anchors"])


def _counts(rows: list[Row]) -> dict[str, int]:
    counts = Counter(r["reservation"] for r in rows)
    return {k: counts[k] for k in ("train", "validation", "test", "excluded")}


def _image(path: Path, expected: str) -> str:
    data = _read(path)
    values = np.load(io.BytesIO(data), allow_pickle=False)
    if (
        not isinstance(values, np.ndarray)
        or values.dtype.str != "<f4"
        or values.shape != (2, 512, 512)
        or not values.flags.c_contiguous
        or not np.isfinite(values).all()
        or hashlib.sha256(values.tobytes()).hexdigest() != expected
    ):
        raise ValueError("Invalid or changed calibrated window")
    return hashlib.sha256(data).hexdigest()


def _hh() -> tuple[Row, list[Row]]:
    summary = _checked(hh.SUMMARY, HH_SHA)
    record = _checked(hh.OUTPUT / "private.json", summary["private_sha256"])
    _checked(hh.OUTPUT / "plan.json", summary["plan_sha256"])
    windows = []
    for r in record["windows"]:
        path = hh.OUTPUT / r["file"]
        if (
            r["split"] != "unassigned"
            or not r["parent_acquisition_exposed"]
            or path.parent != hh.OUTPUT
            or path.suffix != ".npy"
            or _image(path, r["sigma0_sha256"]) != r["file_sha256"]
        ):
            raise ValueError("Invalid HH/HV experimental context")
        windows.append(
            {
                "file": path.relative_to(OUTPUT).as_posix(),
                "sha256": r["file_sha256"],
                "sigma0_sha256": r["sigma0_sha256"],
                "group": r["acquisition_group"],
                "site": r["geographic_group"],
                "date": r["start_utc"][:10],
                "bands": r["bands"],
                "setting": r["setting"],
                "reservation": "excluded",
                "reason": "parent_acquisition_exposed",
                "source_selection": record["sources"][r["source"]][
                    "original_selection"
                ],
            }
        )
    return summary, windows


def _observations(run_id: str) -> Row:
    if not isinstance(run_id, str) or not re.fullmatch(r"[0-9a-f]{64}", run_id):
        raise ValueError("Expected an observation run digest")
    folder = OUTPUT / "observations/runs" / run_id
    public = _checked(folder / "public_summary.json", run_id)
    if (
        public["schema"] != "tritoneye.phase5_observations.v1"
        or public["survey_run"] != archive.VV
        or public["labels_admitted"]
        or public["training_approved"]
        or public["evaluation_approved"]
        or public["imagery_cleared"]
    ):
        raise ValueError("Observation run incompatible with survey")
    if run_id == OBS_SHA:
        _checked(OBSERVATIONS, OBS_SHA)
    _checked(folder / "private.json", public["private_evidence_sha256"])
    return public


def _offshore(row: Row, assigned: Row, batch: vv.SurveyBatch) -> Row | None:
    folder = vv.OUTPUT / row["group"]
    receipt = folder / "public_summary.json"
    if folder.resolve() != folder or receipt.is_symlink():
        raise ValueError("Unsafe offshore cache")
    if not receipt.exists():
        return None
    public, private = vv.verify(row, batch=batch)
    if (
        private["dependent_groups"]
        or not public["guard"]["water"]["water_eligible"]
        or public["guard"]["read_bound_m"] >= MAX_STORAGE_M
        or public["guard"]["storage_to_protected_m_floor"] <= _GUARD_M
        or public["site"] != assigned["site"]
        or public["bands"] != ["VV", "VH"]
        or public["labels_admitted"]
        or public["training_approved"]
        or public["split_assigned"]
        or public["operational_alerts"]
    ):
        raise ValueError("Unresolved survey dependency or incompatible window")
    path = folder / "sigma0.npy"
    full = all(public["calibration"][b]["valid_pixels"] == 512**2 for b in ("VV", "VH"))
    return {
        **assigned,
        "group": row["group"],
        "source_selection": "survey",
        "reservation": assigned["reservation"] if full else "excluded",
        "reason": (
            "incomplete_pixels"
            if not full
            else (
                "outside_time_block" if assigned["reservation"] == "excluded" else None
            )
        ),
        "file": path.relative_to(OUTPUT).as_posix(),
        "sha256": _image(path, public["sigma0_sha256"]),
        "sigma0_sha256": public["sigma0_sha256"],
        "bands": public["bands"],
        "setting": "offshore",
        "run": digest(public),
        "verification": public["measurement_verification"],
        "source_bytes": public["source_bytes"],
        "retained_tiff_bytes": public["retained_tiff_bytes"],
    }


def collect(
    rows: list[Row],
    policy: Row,
    selected: set[str] | None = None,
    observation_run: str = OBS_SHA,
) -> tuple[Row, Row]:
    """Reconstruct exactly a saved subset when verifying an older snapshot."""
    hh_public, contexts = _hh()
    observations = _observations(observation_run)
    reservations = policy["reservations"]
    batch = vv.SurveyBatch()
    windows = []
    pending = []
    for row in rows:
        group = row["group"]
        if selected is not None and group not in selected:
            pending.append(group)
            continue
        result = _offshore(row, reservations[group], batch)
        if result is None:
            if selected is not None:
                raise ValueError("A previously verified acquisition is missing")
            pending.append(group)
        else:
            windows.append(result)
    if selected is not None and selected != {r["group"] for r in windows}:
        raise ValueError("Unknown group in snapshot")
    all_windows = contexts + windows
    if len({r["sigma0_sha256"] for r in all_windows}) != len(all_windows):
        raise ValueError("Duplicate calibrated arrays")
    if {r["group"] for r in contexts} & reservations.keys():
        raise ValueError("Exposed acquisition in survey")
    private = {
        "schema": "tritoneye.phase5_index.v1",
        "reservations_sha256": digest(policy),
        "windows": all_windows,
        "pending_groups": pending,
        "hh_run": digest(hh_public),
        "observation_run": digest(observations),
    }
    public = {
        "schema": "tritoneye.phase5.v1",
        "private_sha256": digest(private),
        "schedule_sha256": policy["schedule_sha256"],
        "reservations_sha256": digest(policy),
        "hh_run": digest(hh_public),
        "observation_run": digest(observations),
        "vv_vh": {
            "scheduled": len(rows),
            "calibrated": len(windows),
            "pending": len(pending),
            "by_site": dict(Counter(r["site"] for r in windows)),
            "verification": dict(Counter(r["verification"] for r in windows)),
            "source_bytes": sum(r["source_bytes"] for r in windows),
            "retained_tiff_bytes": sum(r["retained_tiff_bytes"] for r in windows),
            "planned_reservations": _counts(list(reservations.values())),
            "available_reservations": _counts(windows),
            "minimum_storage_clearance_m": policy["storage_clearance_lower_bound_m"],
            "temporal_gaps_days": policy["temporal_gaps_days"],
        },
        "hh_hv": {
            "new_windows": len(contexts),
            "reused_acquisitions": hh_public["acquisitions_reused"],
            "excluded_from_splits": len(contexts),
        },
        "observations_status": observations["status"],
        "survey_status": "partial" if pending else "calibrated",
        "labels_admitted": 0,
        "operational_alerts": 0,
        "accuracy_truth_admitted": False,
        "training_approved": False,
        "evaluation_approved": False,
    }
    return public, private


def run(
    *,
    plan_only: bool = False,
    verify: Path | None = None,
    observation_run: str = OBS_SHA,
) -> Row:
    rows, policy = plan()
    lock = _target(OUTPUT, "reservations_v1.json")
    if verify is None:
        publish_once(lock, _json(policy))
    if _read(lock) != _json(policy):
        raise ValueError("Changed survey reservations")
    if plan_only:
        return {
            "reservations_sha256": digest(policy),
            "counts": _counts(list(policy["reservations"].values())),
        }
    selected = None
    if verify is not None:
        old = json.loads(_read(verify))
        observation_run = old["observation_run"]
        prior = _checked(
            OUTPUT / "runs" / digest(old) / "private.json", old["private_sha256"]
        )
        selected = {r["group"] for r in prior["windows"] if r["bands"] == ["VV", "VH"]}
    public, private = collect(rows, policy, selected, observation_run)
    folder = OUTPUT / "runs" / digest(public)
    if verify is not None and _read(verify) != _json(public):
        raise ValueError("Phase 5 aggregate mismatch")
    for name, item in (("private", private), ("public_summary", public)):
        path = _target(folder, f"{name}.json")
        if verify is None:
            publish_once(path, _json(item))
        if _read(path) != _json(item):
            raise ValueError("Phase 5 snapshot mismatch")
    return public


def finalize() -> int:
    """Build aggregate receipts only after replaying the current local inputs."""
    rows, _ = plan()
    pending = sum(
        not _target(vv.OUTPUT / r["group"], "public_summary.json").is_file()
        for r in rows
    )
    observations = obs.run(*obs._inputs())
    context = observations["survey_context"]
    navigation = observations["amundsen"]
    if (
        pending
        or observations["missing_inputs"]
        or observations["status"] != "screened"
        or navigation["intervals_screened"]
        + navigation.get("intervals_without_rows", 0)
        != navigation["intervals_planned"]
        or context["optical_queries_executed"] != context["optical_queries_prepared"]
    ):
        print(
            json.dumps(
                {
                    "status": "partial",
                    "radar_receipts_missing": pending,
                    "observation_inputs_missing": observations["missing_inputs"],
                    "optical_queries_pending": (
                        context["optical_queries_prepared"]
                        - context["optical_queries_executed"]
                    ),
                }
            )
        )
        return 2
    if digest(hh.run(verify=True)) != HH_SHA:
        raise ValueError("Unexpected HH/HV replay")
    summary = run(observation_run=digest(observations))
    if summary["survey_status"] != "calibrated" or summary["vv_vh"]["pending"]:
        raise ValueError("Survey changed during finalization")
    for name, record in (
        ("phase5_observations_complete.json", observations),
        ("phase5_complete.json", summary),
    ):
        publish_once(_target(EVIDENCE, name), _json(record))
    print(json.dumps({"run": digest(summary), **summary}, sort_keys=True))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--plan", action="store_true")
    mode.add_argument("--snapshot", action="store_true")
    mode.add_argument(
        "--finalize",
        action="store_true",
        help="Audit current local inputs and export complete aggregate receipts",
    )
    mode.add_argument(
        "--resume-download",
        action="store_true",
        help="Resume public radar and observation downloads, then audit the collection",
    )
    mode.add_argument("--verify", type=Path)
    parser.add_argument(
        "--observation-run", help="Digest of a separate observation snapshot"
    )
    args = parser.parse_args(argv)
    if args.observation_run is not None and not args.snapshot:
        parser.error("--observation-run requires --snapshot")
    try:
        if args.finalize:
            return finalize()
        radar_exit = 0
        observation_run = args.observation_run or OBS_SHA
        if args.resume_download:
            run(plan_only=True)
            print(
                "Checking the VV/VH survey and fetching missing ranges...",
                file=sys.stderr,
            )
            radar_exit = vv.main(["--all", "--range-download"])
            print("Checking public observation inputs...", file=sys.stderr)
            inputs = obs._inputs()
            obs._context(inputs[0], download=True)
            observation_run = digest(obs.run(*inputs, download=True))
            print("Replaying the collection offline...", file=sys.stderr)
        data = run(
            plan_only=args.plan, verify=args.verify, observation_run=observation_run
        )
        print(json.dumps({"run": digest(data), **data}, sort_keys=True))
        if args.resume_download:
            if radar_exit:
                return radar_exit
            if (
                data["survey_status"] == "partial"
                or data["observations_status"] == "partial"
            ):
                return 2
        return 2 if args.snapshot and data["survey_status"] == "partial" else 0
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        ArithmeticError,
        csv.Error,
        HTTPException,
    ) as exc:
        print(f"Phase 5 collection refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
