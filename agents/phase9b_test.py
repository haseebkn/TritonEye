"""One paired Phase 9B scoring run. Verification never calls the detector."""

from __future__ import annotations

import argparse
import json
import math
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gb, phase9b
from agents import phase9b_acquire as acquisition
from agents import phase9b_counts as stats
from agents import phase9b_windows as windows
from agents.artifacts import digest
from agents.phase9b_sample import STRATA
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9b_results.json"
SCORES = acquisition.ROOT / "scores"
ACQUIRED = "25de822653496acb0b51158f9e7cd9b6d2102202cde4f043e505a033fd3dc323"


def _code() -> Row:
    modules = (
        "phase9b_test",
        "phase9b_windows",
        "phase9b_counts",
        "phase9b_acquire",
        "phase8gd_labrador",
    )
    return {m: phase9b._hash(Path(__file__).with_name(m + ".py")) for m in modules}


def _visit(
    entry: Row, visit: Row, land: STRtree, projected: STRtree, prior: Row | None
) -> Row:
    result: Row = dict(token=entry["token"], failure=visit["failure"], counts=None)
    if visit["failure"]:
        return result
    try:
        image, xml, checks = windows.decode(entry, visit, land)
        result.update(checks)
        if prior is None:
            ranking = windows.rank(image)
        elif "ranking" in prior:
            ranking = prior["ranking"]
        elif prior["failure"] == "incomplete_support":
            raise windows.WindowError("incomplete_support")
        else:
            raise ValueError("Missing saved ranking")
        result["ranking"] = ranking
        result.update(windows.count(ranking, xml, entry["window"], land, projected))
    except windows.WindowError as exc:
        result["failure"] = str(exc)
    return result


def _aggregate(private: Row, manifest: Row, saved: list[Row]) -> Row:
    frozen = acquisition.plan()
    records = []
    for entry, result in zip(private["entries"], saved, strict=True):
        if entry["token"] != result["token"]:
            raise ValueError("Visit order changed")
        records.append(
            dict(
                block=entry["block"],
                group=entry["stratum"],
                zone=entry["zone"],
                core_m2=entry["water"]["core_m2"],
                full_m2=entry["water"]["full_m2"],
                failure=result["failure"],
                counts=result["counts"],
            )
        )
    strata = {}
    for key in STRATA:
        group = [r for r in records if r["group"] == key]
        result = stats.summarize(group)
        expected = frozen["selection"]["strata"][key]
        if (
            result["planned_visits"] != expected["planned_windows"]
            or result["planned_blocks"] != expected["blocks"]
            or result["planned_core_km2"] != expected["core_water_km2"]
            or result["full_water_km2"] != expected["full_water_km2"]
        ):
            raise ValueError("Group or area drift")
        if key == "ice_context":
            result["descriptive_by_zone"] = {
                zone: stats.breakdown([r for r in group if r["zone"] == zone])
                for zone in ("coastal", "offshore")
            }
        strata[key] = result
    acquired = [k for v in manifest["visits"] for k in v["tiles"]]
    grids = [r for r in saved if "dn_sha256" in r]
    checks = [c for r in grids for c in r["calibration"]]
    allowed = {
        k: req[-1]
        for e in private["entries"]
        for k, req in acquisition._requests(e).items()
    }
    return dict(
        schema="phase9b.results.v1",
        approved_plan_sha256=acquisition.APPROVED,
        roster_sha256=digest(private),
        acquisition_sha256=digest(manifest),
        private_results_sha256=digest(saved),
        code_sha256_lf=_code(),
        visits_exposed=len(records),
        acquired_tiles=len(acquired),
        acquired_compressed_bytes=sum(allowed[k] for k in acquired),
        decoded_pairs=len(grids),
        grid_sha256=digest([[r["dn_sha256"], r["sigma_sha256"]] for r in grids]),
        samples_checked=sum(c["checked_pixels"] for c in checks),
        max_calibration_difference_db=max(
            (c["max_difference_db"] for c in checks), default=None
        ),
        planned_core_km2=math.fsum(r["core_m2"] for r in records) / 1e6,
        evaluated_water_km2=math.fsum(r["core_m2"] for r in records if not r["failure"])
        / 1e6,
        scored_windows=sum("ranking" in r for r in saved),
        processed_windows=sum(r["failure"] is None for r in saved),
        target_per_water_km2=stats.TARGET,
        per_stratum_alpha=stats.ALPHA,
        strata=strata,
        pretraining_overlap="unknown",
        false_alarms_per_water_km2=None,
        precision=None,
        recall=None,
        labels_admitted=0,
        reference="phase75",
        existing_test_access=False,
        operational_alerts=0,
    )


def _run(*, score: bool) -> Row:
    private = acquisition.roster()
    manifest = acquisition.check(private)
    if digest(manifest) != ACQUIRED:
        raise ValueError("Acquisition changed since the approved transfer")
    code = _code()
    coast = phase8gb._land()
    land = STRtree(coast.values)
    projected = STRtree(coast.to_crs(3347).values)
    if score:
        if PUBLIC.exists():
            raise ValueError("Results already published")
        SCORES.mkdir(exist_ok=False)
    saved = []
    for entry, visit in zip(private["entries"], manifest["visits"], strict=True):
        path = SCORES / (entry["token"] + ".json")
        prior = None if score else json.loads(read_metadata(path, 64 * 1024**2))
        if not score and not isinstance(prior, dict):
            raise ValueError("Missing private score")
        row = _visit(entry, visit, land, projected, prior)
        if score:
            publish_once(path, _json(row))
        if read_metadata(path, 64 * 1024**2) != _json(row):
            raise ValueError("Offline evidence differs from saved score")
        saved.append(row)
    if code != _code() or len(list(SCORES.iterdir())) != len(saved):
        raise ValueError("Code or private score inventory changed")
    result = _aggregate(private, manifest, saved)
    if score:
        publish_once(PUBLIC, _json(dict(report=result, report_sha256=digest(result))))
    return result


def verify(*, local: bool = False) -> Row:
    frozen = acquisition.plan()
    published = json.loads(read_metadata(PUBLIC))
    report: Row = published["report"]
    if (
        digest(report) != published["report_sha256"]
        or report["approved_plan_sha256"] != acquisition.APPROVED
        or report["acquisition_sha256"] != ACQUIRED
        or report["roster_sha256"] != frozen["roster_sha256"]
        or report["code_sha256_lf"] != _code()
        or report["visits_exposed"] != frozen["layout"]["passes"]
        or report["acquired_tiles"] > frozen["layout"]["planned_tiles"]
        or report["acquired_compressed_bytes"]
        > frozen["layout"]["planned_compressed_bytes"]
        or report["labels_admitted"] != 0
        or any(
            report[k] is not None
            for k in ("false_alarms_per_water_km2", "precision", "recall")
        )
    ):
        raise ValueError("Published evidence or scope changed")
    if local and _json(_run(score=False)) != _json(report):
        raise ValueError("Changed private replay")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--score", metavar="APPROVED_DIGEST")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.score is not None:
        if args.score != acquisition.APPROVED:
            parser.error("The approved Phase 9B digest is required")
        _run(score=True)
    report = verify(local=args.local)
    print("Processed", report["processed_windows"], "of", report["visits_exposed"])
    for key in STRATA:
        result = report["strata"][key]
        print(key, result["outcome"], result["evaluated_water_km2"])
        print(result["counts"])
        print(
            "Strict ceiling and limit:",
            result["strict_observed_ceiling"],
            result["strict_poisson_upper"],
        )
    print("Report SHA-256", digest(report))
