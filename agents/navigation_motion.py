"""Offline differential Doppler and independent algorithm check of Phase 3."""

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from agents import navigation_review as review
from agents.artifacts import REPO_ROOT, digest
from agents.azimuth_motion import compare, predict
from agents.independent_radar import analyze
from agents.motion_annotation import ORBIT_SHA256 as ORBIT_SHA256
from agents.motion_annotation import ensure_orbit
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import ROOT, _json

REVIEW = "9a55755f81ff0ca986e382338c09855a6fc801f4dad75fc840ec38fc5d8b2d7f"
RECEIPT = REPO_ROOT / "docs/evidence/navigation_review_20261212.json"
Row = dict[str, Any]


def _validate_inputs() -> tuple[Row, Row]:
    public = review._load(RECEIPT)
    folder = ROOT / "review" / REVIEW
    local = review._load(folder / "private.json")
    if (
        digest(public) != REVIEW
        or digest(review._load(folder / "public_summary.json")) != REVIEW
        or digest(local) != public["private_evidence_sha256"]
    ):
        raise ValueError("Unrecognized radar review")
    rules = review._load(review.CONFIG)
    if (
        digest(rules) != review.PROTOCOL
        or digest(rules) != public["protocol_sha256"]
        or rules["input_run"] != local["input_run"]
    ):
        raise ValueError("Changed review protocol")
    return rules, local


def _decision(blind: Row) -> Row:
    """Separate same-scene algorithm support from independent evidence of identity."""
    counts = {
        k: blind.get(k)
        for k in ("vv_count", "vh_count", "vv_extended_count", "vh_extended_count")
    }
    pairs = blind["peaks"]
    if blind["status"] != "ok":
        status = "insufficient_support"
    elif counts["vv_extended_count"] or counts["vh_extended_count"]:
        status = "abstain_extended_or_clipped"
    elif len(pairs) > 1 or any(p["ambiguous"] for p in pairs):
        status = "abstain_competing_pairs"
    elif not pairs:
        status = "abstain_no_pair"
    else:
        status = "one_pair_unverified"
    return {
        "method": blind["version"],
        "status": status,
        **counts,
        "paired_components": len(pairs),
        "independent_observation": False,
    }


def assess(*, download: bool = False) -> tuple[Row, Row]:
    rules, original = _validate_inputs()
    candidate, timing, annotation, _ = review._inputs_for_review(rules)
    folder = ROOT / "refinement" / rules["input_run"]
    receipt = review._load(folder / "public_summary.json")
    refined = review._load(folder / "private.json")
    if (
        digest(receipt) != rules["input_run"]
        or digest(refined) != receipt["private_evidence_sha256"]
        or timing != original["timing"]
    ):
        raise ValueError("Unverified motion inputs")
    (window,) = [
        r
        for group in refined["windows"].values()
        for r in group
        if r["product_id"] == candidate["product_id"]
    ]
    orbit = ensure_orbit(ROOT / "high_rate", offline=not download)
    # Predict before decoding. The candidate was previously reviewed, so
    # this is retrospective even though no observed offset enters predict().
    prediction = predict(orbit, timing, annotation, window["fixes"])
    vv, vh, plan, water, hashes = review.bounded_chips(
        candidate, timing, annotation, rules, download=False
    )
    result = original["vv_vh"]
    if (
        digest(plan) != digest(result["plan"])
        or hashes != result["measurements_sha256"]
        or digest(water) != digest(review._load(RECEIPT)["vv_vh"]["water"])
    ):
        raise ValueError("Changed source or radar support")
    blind = analyze(vv, vh)
    col, row = plan["window"][:2]
    reference = (timing["pixel"] - col, timing["line"] - row)
    spacing = float(annotation["timing"]["azimuthPixelSpacing"])
    (peak,) = [p for p in result["screen"]["peaks"] if p["inside_search"]]
    residuals = compare(prediction, tuple(peak["peak_xy"]), reference, spacing)
    if residuals["uncorrected_m"] != peak["nominal_offset_m"]:
        raise ValueError("Cannot reproduce original nominal separation")
    for point in blind["peaks"]:
        point["residuals"] = compare(
            prediction, (point["x"], point["y"]), reference, spacing
        )
    private = {
        "phase3_review": REVIEW,
        "orbit_sha256": ORBIT_SHA256,
        "prediction": prediction,
        "screen": blind,
        "residuals": residuals,
    }
    public = {
        "schema": "tritoneye.navigation_motion.v1",
        "phase3_review": REVIEW,
        "orbit_sha256": ORBIT_SHA256,
        "private_evidence_sha256": digest(private),
        "status": "retrospective_single_window",
        "navigation_prediction": prediction,
        "original_peak": residuals,
        "second_screen": _decision(blind),
        "independent_identity_verified": False,
        "training_approved": False,
        "evaluation_approved": False,
        "labels_admitted": 0,
    }
    return public, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--download", action="store_true", help="Fetch missing orbit annotations only"
    )
    mode.add_argument(
        "--verify", type=Path, help="Reproduce the aggregate and private record offline"
    )
    args = parser.parse_args(argv)
    try:
        public, private = assess(download=args.download)
        key = digest(public)
        folder = ROOT / "motion" / key
        for name, item in (("private", private), ("public_summary", public)):
            path = folder / (name + ".json")
            if args.verify:
                if read_metadata(path) != _json(item):
                    raise ValueError("Motion evidence differs from replay")
            else:
                publish_once(path, _json(item))
        if args.verify and digest(review._load(args.verify)) != key:
            raise ValueError("Motion aggregate mismatch")
        print(
            json.dumps(
                {
                    "run": key,
                    "verified": bool(args.verify),
                    "original_peak": public["original_peak"],
                    "second_screen": public["second_screen"]["status"],
                    "labels_admitted": 0,
                }
            )
        )
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        ArithmeticError,
    ) as exc:
        print(f"Motion review incomplete ({exc}).", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
