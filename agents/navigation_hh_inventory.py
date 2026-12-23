"""Offline HH/HV intake from the frozen navigation review and expansion.

An isolated catalogue proposal permits metadata investigation only. Archive
prefixes are hypotheses, never an assertion that a file exists. This command
does not open annotations, SAR pixels, models or labels, or allocate splits.
"""

import argparse
import json
import math
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.acquisition import native_acquisition_group
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_compatibility import assess_compatibility
from agents.navigation_expansion import _exposure, _separation
from agents.navigation_exposure import _GUARD_M, proposal_radius
from agents.navigation_exposure import _xy as _xy
from agents.navigation_refinement import PHASE2_RUN, _inputs
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT
from agents.public_navigation import _json as _json

Row = dict[str, Any]
OUTPUT = ROOT / "hh_inventory"
EVIDENCE = REPO_ROOT / "docs/evidence"
REFINEMENT = "84d4b9573b6e84e5fcabafa9e7f6c83ce5a273c039f970cb7a93bd1af49868e6"
REVIEW = "9a55755f81ff0ca986e382338c09855a6fc801f4dad75fc840ec38fc5d8b2d7f"
EXPANSION = "f911a139ea3a70627ac2962f45f69da888c6a78b3e43abe02635585b370f374b"
_RUNS = {
    "phase2": PHASE2_RUN,
    "refinement": REFINEMENT,
    "review": REVIEW,
    "expansion": EXPANSION,
}
_HULLS = {
    "Meteor": ["M184", "M212", "M213"],
    "Maria S. Merian": ["MSM111", "MSM120", "MSM123", "MSM129_2"],
}


def _release(stage: str) -> tuple[Row, Row]:
    key = _RUNS[stage]
    public = json.loads(read_metadata(EVIDENCE / f"navigation_{stage}_20261212.json"))
    folder = ROOT / ("expansion/runs" if stage == "expansion" else stage) / key
    local = json.loads(read_metadata(folder / "private.json"))
    if (
        digest(public) != key
        or digest(json.loads(read_metadata(folder / "public_summary.json"))) != key
        or digest(local) != public["private_evidence_sha256"]
    ):
        raise ValueError(f"Unverified {stage} evidence")
    return public, local


def _sources() -> tuple[list[Row], set[str], Row, int]:
    """Rebuild the original exposure checks and both generations of pair guards."""
    area, originals = _inputs()
    _, refined = _release("refinement")
    review, inspected = _release("review")
    summary, expansion = _release("expansion")
    compat = assess_compatibility(originals, refined["windows"])
    if (
        refined["phase2_run"] != PHASE2_RUN
        or inspected["input_run"] != REFINEMENT
        or expansion["phase2_run"] != PHASE2_RUN
        or summary["area_sha256"] != digest(area)
        or digest(compat) != digest(inspected["hh_hv"])
        or compat["separation_guard_m"] != _GUARD_M
        or (set(originals) | set(expansion["voyages"]))
        != {v for voyages in _HULLS.values() for v in voyages}
    ):
        raise ValueError("Inconsistent navigation lineage or exposure")
    old = {
        f"{voyage}/{i}": hit
        for voyage, hits in originals.items()
        for i, hit in enumerate(hits, 1)
    }
    paired = {
        old[k]["acquisition_group"]
        for pair in compat["navigation_roi_pairs_within_guard"]
        for k in pair
    }
    rows: list[Row] = []
    (previous,) = [h for h in old.values() if h["polarization"] == "VV/VH"]
    for record in compat["by_candidate"]:
        key = record["candidate"]
        group, idx = key.split("/")
        hit = old[key]
        rows.append(
            {
                "voyage": group,
                "coarse": hit,
                "refined": refined["windows"][group][int(idx) - 1],
                "exposure": _exposure(hit),
                "source": "review",
                "reference_datatake": record["reference_datatake"],
            }
        )
    additions = []
    edges = set()
    for voyage, data in expansion["voyages"].items():
        for entry in data["candidates"]:
            hit = entry["coarse"]
            if entry["status"] == "edge":
                edges.add(hit["acquisition_group"])
                continue
            if (
                entry["voyage"] != voyage
                or entry["status"] != "direct_interior"
                or entry["phase2_repeat"]
                or not entry["unanimous_interior"]
                or entry["variant_disagreement"]
                or digest(_exposure(hit)) != digest(entry["exposure"])
            ):
                raise ValueError("Expansion coverage or exposure changed")
            additions.append(hit)
            rows.append({**entry, "source": "expansion", "reference_datatake": False})
    separation, pairs = _separation(list(old.values()), additions)
    if (
        separation != summary["navigation_separation"]
        or pairs != expansion["navigation_pairs_within_guard"]
        or len({r["coarse"]["acquisition_group"] for r in rows}) != 14
        or edges & {h["acquisition_group"] for h in additions}
    ):
        raise ValueError("Changed navigation inventory or pair conflicts")
    paired.update(k for pair_set in pairs.values() for pair in pair_set for k in pair)
    # The previously decoded VV/VH area can be wider than its original proposal.
    prior: Row = {
        "center": _xy(previous["lon"], previous["lat"]),
        "radius": review["vv_vh"]["window_plan"]["read_envelope_m"],
    }
    if prior["radius"] < proposal_radius(previous["movement_buffer_m"]):
        raise ValueError("Missing original VV/VH exposure")
    return rows, paired, prior, len(edges)


def _archive_prefix(hit: Row) -> str:
    """Public archive path template for manual metadata discovery only."""
    name = hit["product_name"]
    if (
        not name.endswith(".SAFE")
        or name.endswith("_COG.SAFE")
        or name.split("_")[1:4] != ["IW", "GRDH", "1SDH"]
        or not native_acquisition_group(name)
        or native_acquisition_group(name) != hit["acquisition_group"]
    ):
        raise ValueError("Expected an original Sentinel-1 IW GRDH HH/HV slice")
    day = datetime.fromisoformat(name.split("_")[4])
    return (
        "https://sentinel-s1-l1c.s3.eu-central-1.amazonaws.com/GRD/"
        f"{day.year}/{day.month}/{day.day}/IW/DH/{name.removesuffix('.SAFE')}/"
    )


def _group(records: list[Row], paired: set[str], prior: Row) -> Row:
    # Never silently select an easier variant, another slice or another ship.
    rows = sorted(records, key=lambda r: r["coarse"]["product_name"])
    stems = {
        (
            row["voyage"],
            row["source"],
            tuple(row["coarse"]["product_name"].split("_")[:8]),
            row["coarse"]["lon"],
            row["coarse"]["lat"],
            row["refined"]["lon"],
            row["refined"]["lat"],
        )
        for row in rows
    }
    choices = [r for r in rows if not r["coarse"]["product_name"].endswith("_COG.SAFE")]
    if len(stems) != 1 or len(choices) != 1:
        raise ValueError("Ambiguous acquisition or missing native variant")
    chosen = choices[0]
    candidate = chosen["coarse"]
    voyage = chosen["voyage"]
    (vessel,) = [ship for ship, voyages in _HULLS.items() if voyage in voyages]
    group = candidate["acquisition_group"]
    prefix = _archive_prefix(candidate)
    reasons: set[str] = set()
    if group in paired:
        reasons.add("near_navigation_proposal")
    if candidate["catalogue_record"]["Online"] is not True:
        reasons.add("not_online_in_catalogue")
    for item in rows:
        hit = item["coarse"]
        exposure = item["exposure"]
        radius = exposure["proposed_roi_radius_m"]
        if (
            hit["polarization"] != "HH/HV"
            or hit["acquisition_group"] != group
            or hit["product_id"] != item["refined"]["product_id"]
            or radius != proposal_radius(hit["movement_buffer_m"])
            or exposure["separation_guard_m"] != _GUARD_M
        ):
            raise ValueError("Inconsistent native candidate")
        if item["reference_datatake"] or exposure["known_identity_match"]:
            reasons.add("prior_identity")
        if exposure["proposed_roi_conflict"]:
            reasons.add("prior_roi_conflict")
        if not exposure["proposed_roi_inside_footprint"]:
            reasons.add("outside_footprint")
        center = _xy(hit["lon"], hit["lat"])
        if math.dist(center, prior["center"]) - radius - prior["radius"] <= _GUARD_M:
            reasons.add("near_previous_read")
    return {
        "acquisition_group": group,
        "platform": group.split("_")[0],
        "year": int(candidate["start_utc"][:4]),
        "voyage": voyage,
        "vessel_group": vessel,
        "source": chosen["source"],
        "candidate": candidate,
        "refined": chosen["refined"],
        "exposure": chosen["exposure"],
        "retained_variant_ids": [r["coarse"]["product_id"] for r in rows],
        "hold_reasons": sorted(reasons),
        "archive_prefix": None if reasons else prefix,
    }


def _summary(groups: list[Row]) -> Row:
    return {
        "groups": len(groups),
        "held": sum(bool(g["hold_reasons"]) for g in groups),
        "isolated_metadata_proposals": sum(not g["hold_reasons"] for g in groups),
        "unverified_archive_prefixes": sum(
            g["archive_prefix"] is not None for g in groups
        ),
        "hold_reasons": dict(Counter(k for g in groups for k in g["hold_reasons"])),
    }


def assess() -> tuple[Row, Row]:
    rows, paired, prior, edges = _sources()
    by_group: dict[str, list[Row]] = defaultdict(list)
    for row in rows:
        by_group[row["coarse"]["acquisition_group"]].append(row)
    groups = [_group(by_group[k], paired, prior) for k in sorted(by_group)]
    private = {"input_runs": _RUNS, "groups": groups}
    strata: dict[str, list[Row]] = defaultdict(list)
    for group in groups:
        strata[f"{group['year']}_{group['platform']}"].append(group)
    return {
        "schema": "tritoneye.navigation_hh_inventory.v1",
        "status": "metadata_only",
        "input_runs": _RUNS,
        "private_evidence_sha256": digest(private),
        "totals": _summary(groups),
        "excluded_edge_groups": edges,
        "by_year_platform": {k: _summary(v) for k, v in sorted(strata.items())},
        "by_vessel_group": {
            ship: {
                "voyages": voyages,
                **_summary([g for g in groups if g["vessel_group"] == ship]),
            }
            for ship, voyages in _HULLS.items()
        },
        "separation_guard_m": _GUARD_M,
        "archives_probed": 0,
        "water_verified": False,
        "imagery_cleared": False,
        "detector_run": False,
        "split_assigned": False,
        "identity_verified": False,
        "training_approved": False,
        "evaluation_approved": False,
        "labels_admitted": 0,
    }, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", type=Path, help="Replay both saved outputs offline")
    args = parser.parse_args(argv)
    try:
        public, private = assess()
        key = digest(public)
        folder = OUTPUT / key
        if args.verify and digest(json.loads(read_metadata(args.verify))) != key:
            raise ValueError("Inventory receipt differs from replay")
        for name, obj in (("private", private), ("public_summary", public)):
            path = folder / f"{name}.json"
            if args.verify:
                if read_metadata(path) != _json(obj):
                    raise ValueError("Saved inventory differs from replay")
            else:
                publish_once(path, _json(obj))
        print(
            json.dumps({"run": key, "verified": bool(args.verify), **public["totals"]})
        )
        return 0
    except (
        ValueError,
        OSError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
    ) as exc:
        print(f"HH/HV inventory incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
