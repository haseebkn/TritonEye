"""Build or verify Phase 9A lists on the 120 previously examined Phase 7 crops."""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from typing import Any

import numpy as np
import scipy

from agents import phase7, phase9a
from agents.artifacts import REPO_ROOT, digest
from agents.phase7_v4 import ANALYSIS
from agents.public_navigation import ROOT, _json

Row = dict[str, Any]
PRIVATE = ROOT / "phase9a/lists.json"
RECEIPT = phase7.phase5.EVIDENCE / "phase9a_development.json"
REFERENCE = "ac817f95f32bc5d58b0b40761e8a535dbd120545f0c851e6a5cf70495667cd22"


def _window(result: Row, source: Row) -> Row:
    """Join the saved surface classifications by peak, never by rank."""
    surfaces = {
        tuple(xy): shore["physical_surface"]
        for xy, shore in zip(source["raw"], source["shore"], strict=True)
    }
    if len(surfaces) != len(source["raw"]) or sorted(surfaces) != sorted(
        tuple(r["xy"]) for r in result["rows"]
    ):
        raise ValueError("Phase 7 peak mismatch")
    rows = [r | {"surface": surfaces[tuple(r["xy"])]} for r in result["rows"]]
    return dict(
        setting=source["setting"],
        rows=rows,
        priority_xy=result["priority_xy"],
        strict_xy=result["strict_xy"],
    )


def _summary(windows: list[Row]) -> Row:
    peaks = [r for w in windows for r in w["rows"]]
    water = [r for r in peaks if r["surface"] == "water"]
    return dict(
        windows=len(windows),
        raw=len(peaks),
        priority=sum(len(w["priority_xy"]) for w in windows),
        dual=sum(r["reason"] == "dual" for r in peaks),
        strict=sum(len(w["strict_xy"]) for w in windows),
        mapped_water=dict(
            raw=len(water),
            priority=sum(r["reason"] != "defer" for r in water),
            strict=sum(r["strict"] for r in water),
        ),
    )


def replay(*, verify: bool) -> Row:
    """Reproduce both frozen inputs and the cutoff before saving any output."""
    analysis = phase7.phase5._checked(phase7.OUT / "analysis.json", ANALYSIS)
    sources = {r["file_sha256"]: r for r in analysis["rows"]}
    settings = Counter(r["setting"] for r in sources.values())
    if len(sources) != len(analysis["rows"]) or settings != {
        "water_sampled": 117,
        "mixed": 3,
    }:
        raise ValueError("Unexpected development cohort")
    windows: dict[str, Row] = {}
    references = {}
    for row, folder in phase7.records():
        key = row["file_sha256"]
        if key not in sources or key in windows:
            raise ValueError("Unexpected or duplicate development window")
        result = phase9a.rank(phase7.image(row, folder), polarizations=("HH", "HV"))
        references[key] = result["reference"]
        windows[key] = _window(result, sources[key])
    if windows.keys() != sources.keys() or digest(references) != REFERENCE:
        raise ValueError("Incomplete cohort or Phase 7.5 ranking drift")
    calibration = [
        r["hh_contrast_3_db"]
        for w in windows.values()
        if w["setting"] == "water_sampled"
        for r in w["rows"]
    ]
    if len(calibration) != 964 or max(calibration) != phase9a.HH_CUTOFF_DB:
        raise ValueError("Phase 9A development cutoff drift")
    private = dict(
        rule=phase9a.RULE, hh_cutoff_db=phase9a.HH_CUTOFF_DB, windows=windows
    )
    receipt = dict(
        schema="phase9a.development.v1",
        rule=phase9a.RULE,
        hh_cutoff_db=phase9a.HH_CUTOFF_DB,
        calibration_peaks=len(calibration),
        phase7_analysis_sha256=ANALYSIS,
        phase75_results_sha256=REFERENCE,
        detector_config_sha256=phase7.generator.CONFIG_SHA256,
        code_sha256_lf={
            name: hashlib.sha256(
                (REPO_ROOT / "agents" / name).read_bytes().replace(b"\r\n", b"\n")
            ).hexdigest()
            for name in ("hh_hv_candidates.py", "phase75.py", "phase9a.py")
        },
        versions=dict(numpy=np.__version__, scipy=scipy.__version__),
        lists_sha256=digest(private),
        by_setting={
            s: _summary([w for w in windows.values() if w["setting"] == s])
            for s in settings
        },
        labels_admitted=0,
        false_alarms_per_water_km2=None,
        precision=None,
        recall=None,
        operational_alerts=0,
    )
    # Never create local lists that conflict with a published receipt.
    if verify or RECEIPT.exists():
        phase7.hh._save(RECEIPT, _json(receipt), True)
    phase7.hh._save(PRIVATE, _json(private), verify)
    if not verify:
        phase7.hh._save(RECEIPT, _json(receipt), False)
    return receipt


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--build", action="store_true", help="Write missing files only")
    mode.add_argument("--verify", action="store_true", help="Compare without writing")
    report = replay(verify=parser.parse_args().verify)
    print(json.dumps(report["by_setting"], indent=2, sort_keys=True))
    print("Lists SHA-256:", report["lists_sha256"])
