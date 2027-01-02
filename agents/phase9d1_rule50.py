"""Fixed Phase 9D.1 companion for offline development checks only."""

from __future__ import annotations

import argparse
import math
from pathlib import Path
from typing import Any

import numpy as np

from agents import phase9a_replay, phase9b, phase9b_test, phase9d, phase75
from agents import phase9d1_hh_run as previous
from agents import phase9d1_joint as joint
from agents import phase9d1_run as source
from agents import phase9d1_structure as study
from agents import phase9d1_structure_check as check
from agents import phase9d1_structure_run as run
from agents.artifacts import digest
from agents.phase9d1_misses import Peak
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
PUBLIC = phase9b.EVIDENCE / "phase9d1_rule50_freeze.json"
PLAN = phase9b.EVIDENCE.parent / "PHASE9D1_RULE50_FREEZE.md"
STRUCTURE = "9c08595c2e63a6b95ac2c7587b3af21f5d0448c8f478242185e2b538f277e41e"
CHECK = "a9fba45ede7d72deb46556d295d0abe2c355c8c6a8c94ebe87c755eb79ec6c09"
ROSTER = "a92679507df57bc2f7a79047c0acc54cec1fb403f53cfe951485dbfa0f541470"
CUT = float.fromhex("0x1.187a680000000p+1")
START = joint.Rule(None, -6, 1)
MODULES = """
phase7 phase7_collect phase75 phase9a phase9a_replay hh_hv_candidates
phase9d1 phase9d1_support phase9d1_margin phase9d1_misses phase9d1_joint
phase9d1_structure phase9d1_structure_check phase9d1_rule50
phase8gb phase8gb_screen hh_hv_shoreline phase9b_counts baseline_statistics
""".split()


def smooth(texture: float) -> bool:
    if not 0 <= texture < math.inf:
        raise ValueError("Invalid HH texture")
    return texture < CUT


def texture(power: np.ndarray[Any, Any], x: int, y: int) -> float:
    patch = power[y - 30 : y + 31, x - 30 : x + 31]
    if power.shape != (512, 512) or patch.shape != (61, 61):
        raise ValueError("Incomplete HH support")
    return study._halfwidth(patch[phase75.RING])


def keep(peak: Peak, fine_hh: float) -> bool:
    """The smooth-water check applies only to additions."""
    return peak.kept()[1] or (START.adds(peak) and smooth(fine_hh))


def receipt() -> Row:
    main = previous.evidence(run.PUBLIC, STRUCTURE)
    follow = previous.evidence(check.PUBLIC, CHECK)
    rule = main["rules"][50]
    if (
        rule["index"] != 50
        or rule["start"] != 6
        or rule["measurement"] != "fine_hh"
        or study.RULES[49] != (6, check.FINE)
        or START != joint.GRID[6]
        or follow["rule"] != 50
        or follow["binding"]["structure_sha256"] != STRUCTURE
        or any(main["selection"][n]["rule"] != 50 for n in joint.NAMES)
        or phase9b._hash(phase9a_replay.RECEIPT) != phase9b.DEVELOPMENT
    ):
        raise ValueError("Changed study or ranking")
    return dict(
        schema="phase9d1.rule50.freeze.v1",
        development_only=True,
        automatic_promotion=False,
        independent_testing=False,
        reference="phase75",
        margin_row=2,
        joint_row=6,
        structure_rule=50,
        measurement="fine_hh",
        comparison="strictly_below",
        cutoff_db=CUT,
        cutoff_hex=CUT.hex(),
        original_additions=rule["added_water"],
        structure_sha256=STRUCTURE,
        check_sha256=CHECK,
        measurements_sha256=main["measurements"]["sha256"],
        phase9b_sha256=source.NL,
        phase9a_sha256_lf=phase9b.DEVELOPMENT,
        roster_sha256=ROSTER,
        windows=117,
        plan_sha256_lf=phase9b._hash(PLAN),
        code_sha256_lf={
            m: phase9b._hash(Path(__file__).with_name(m + ".py")) for m in MODULES
        },
    )


def origin() -> None:
    """Reconstruct the archived cutoff on the original workload data only."""
    main = previous.evidence(run.PUBLIC, STRUCTURE)
    measurements = phase9d._load(run.PRIVATE)
    if digest(measurements) != main["measurements"]["sha256"]:
        raise ValueError("Changed original measurements")
    pairs = source.saved(
        previous.evidence(phase9b_test.PUBLIC, source.NL),
        phase9b.PRIVATE,
        phase9b_test.SCORES,
    )
    water = run.workload(pairs, measurements["windows"]["workload"])
    fitted = study.fit(water, main["room"])
    if (
        len(pairs) != 24
        or -fitted.cuts[49] != CUT
        or fitted.water[49] != main["rules"][50]["added_water"]
    ):
        raise ValueError("Rule 50 cutoff or original counts differ")


def verify() -> Row:
    saved = phase9d._load(PUBLIC)
    expected = receipt()
    if saved != dict(freeze=expected, freeze_sha256=digest(expected)):
        raise ValueError("Rule 50 freeze changed")
    return expected


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument(
        "--freeze", action="store_true", help="Verify origin and write the receipt once"
    )
    mode.add_argument("--verify", action="store_true", help="Verify public commitments")
    mode.add_argument(
        "--origin", action="store_true", help="Also reproduce the cutoff offline"
    )
    args = parser.parse_args()
    if args.freeze:
        record = receipt()
        origin()
        publish_once(PUBLIC, _json(dict(freeze=record, freeze_sha256=digest(record))))
    record = verify()
    if args.origin:
        origin()
    print("Frozen rule 50", digest(record))
    print("HH fine texture strictly below", CUT, "dB", CUT.hex())
    print("Original additions", record["original_additions"])


if __name__ == "__main__":
    main()
