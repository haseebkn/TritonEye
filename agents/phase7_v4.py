"""Recheck the specific V4 return and compare anonymous development windows."""

import argparse
import re
from collections import Counter
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
from scipy.ndimage import maximum_filter, uniform_filter
from scipy.special import gammaincc

from agents import hh_hv_blind_return, hh_hv_metrics
from agents import phase7 as study
from agents.public_navigation import _json

metrics = hh_hv_metrics

blind = hh_hv_blind_return

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

REVIEW = "d6ea551a108fd8a03a9da2f18e2a092171f729140ebb0476a1a79f2d7bf76538"
ANALYSIS = "7d5f14a4f624e3ea8819013695b9059c5ceb6f08543c2172ad8a5f80aeafce3c"


def measurements(image: Array, xy: Sequence[int]) -> Array:
    """HH then HV. Reflect the ring, clip the core at real image edges."""
    x, y = xy
    patch = np.pad(image.astype(float), ((0, 0), (20, 20), (20, 20)), mode="symmetric")
    power = 10 ** (patch[:, y : y + 41, x : x + 41] / 10)
    background = (power.sum((1, 2)) - power[:, 13:28, 13:28].sum((1, 2))) / (
        41**2 - 15**2
    )
    core = image[:, max(y - 1, 0) : y + 2, max(x - 1, 0) : x + 2].astype(float)
    contrast = 10 * np.log10((10 ** (core / 10)).mean((1, 2)) / background)
    return np.column_stack((image[:, y, x], 10 * np.log10(background), contrast))


def check_values(image: Array, obj: Row) -> Array:
    # The six numeric fields in the pinned V4 prose, not a general review format.
    text = obj["evidence"]
    reported = [float(v) for v in re.findall(r"= ([+\-]?\d+\.\d+) dB", text)[:6]]
    values = measurements(image, obj["center_xy"])
    ordered = values[::-1] if text.startswith("HV ") else values
    if len(reported) != 6 or not np.allclose(
        ordered.ravel(), reported, rtol=0, atol=0.050001
    ):
        raise ValueError("V4 measurement mismatch")
    return values


def context(hh: Array) -> tuple[int, int, float]:
    """Descriptive HH extremes on a real window. The gamma tail is a ranking device."""
    p = 10 ** (hh.astype(float) / 10)
    bg = (uniform_filter(p, 41) * 41**2 - uniform_filter(p, 15) * 15**2) / (
        41**2 - 15**2
    )
    ratio = p / bg
    ratio /= ratio.mean()
    shape = 1 / ratio.var()
    maxima = (ratio == maximum_filter(ratio, 3)) & (
        gammaincc(shape, ratio * shape) < 1e-6
    )
    contrast = 10 * np.log10(uniform_filter(p, 3) / bg)
    return (
        int(maxima.sum()),
        int(maxima[30:-30, 30:-30].sum()),
        float(contrast[30:-30, 30:-30].max()),
    )


def compare_all(row: Row, objects: list[Row], mode: str) -> Counter[str]:
    """One assignment across all supported classes, never counting an edge object."""
    supported = [o for o in objects if o["in_support"]]
    peaks = row[mode]
    pairs, _ = metrics._assignment(peaks, [o["center_xy"] for o in supported])
    counts = Counter(candidates=len(peaks), without_annotation=len(peaks) - len(pairs))
    for i, j in pairs.items():
        obj = supported[j]
        counts[obj["classification"]] += 1
        if tuple(peaks[i]) == tuple(obj["center_xy"]):
            counts["exact_pixel"] += 1
    return counts


def audit(folder: Path) -> Row:
    returned = blind.load_review(folder, study.BLIND_SHA)
    if any(w["review_sha256"] != REVIEW for w in returned.values()):
        raise ValueError("Unexpected V4 return")
    agreement = study.pack(folder, review=True)
    if any(result["review_sha256"] != REVIEW for result in agreement.values()):
        raise ValueError("Review changed during comparison")
    private = study.phase5._checked(study.OUT / "analysis.json", ANALYSIS)
    rows = {r["file_sha256"]: r for r in private["rows"]}
    reviewed = {w["source_sha256"]: k for k, w in returned.items()}
    groups = {}
    matches: dict[str, Counter[str]] = {mode: Counter() for mode in agreement}
    bands: dict[str, Counter[str]] = {"v4": Counter(), "other": Counter()}
    cases = {}
    contexts = {}
    measurements_checked = 0
    for r, root in study.records():
        if root != study.OUT / "windows":
            continue
        h = r["file_sha256"]
        image = study.image(r, root)
        if not np.isfinite(image).all() or (image == -60).any():
            raise ValueError("Incomplete V4 context")
        row = rows[h]
        key = reviewed.get(h)
        groups[h] = row["group"]
        contexts[h] = context(image[0])
        counts = bands["v4" if key else "other"]
        counts["windows"] += 1
        for c in row["components"]:
            trigger = "+".join(c["triggered_polarizations"])
            counts[trigger] += 1
            if c["component_pixels"] == 1:
                counts[trigger + "_single_pixel"] += 1
        if not key:
            continue
        objects = returned[key]["objects"]
        for mode in matches:
            matches[mode].update(compare_all(row, objects, mode))
        for obj in objects:
            values = check_values(image, obj)
            measurements_checked += values.size
            if obj["classification"] in ("Possible vessel", "Uncertain"):
                cases[obj["object_id"]] = dict(
                    in_support=obj["in_support"],
                    contrast_3x3_db_hh_hv=values[:, 2].round(2).tolist(),
                    exact_peak={
                        mode: obj["center_xy"] in row[mode] for mode in matches
                    },
                )
    if not reviewed.keys() <= contexts.keys() or len(contexts) != 100:
        raise ValueError("Unexpected development inventory")
    focus = {}
    for h, key in reviewed.items():
        if key not in ("A08", "A11"):
            continue
        n, inside, peak = contexts[h]
        same = [v for k, v in contexts.items() if groups[k] == groups[h]]
        focus[key] = dict(
            hh_extremes=n,
            in_support=inside,
            peak_3x3_db=round(peak, 2),
            same_pass_windows=len(same),
            same_pass_higher_count=sum(v[0] > n for v in same),
            same_pass_higher_peak=sum(v[2] > peak for v in same),
            all_higher_count=sum(v[0] > n for v in contexts.values()),
            all_higher_peak=sum(v[2] > peak for v in contexts.values()),
        )
    return dict(
        schema="tritoneye.phase7_blind_v4.v1",
        manifest_sha256=study.BLIND_SHA,
        review_sha256=REVIEW,
        analysis_sha256=ANALYSIS,
        measurements_checked=measurements_checked,
        classes=agreement["raw"]["classes"],
        coverage=Counter(w["coverage"] for w in returned.values()),
        confidence=Counter(
            o["confidence"] for w in returned.values() for o in w["objects"]
        ),
        supported_pairs_by_class=matches,
        trigger_counts=bands,
        context=focus,
        cases=cases,
        vessel_only_pairs={
            m: a["agreement_only"]["paired_centres"] for m, a in agreement.items()
        },
        independent_review=False,
        accuracy_truth_admitted=False,
        verified_empty=None,
        metrics=None,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument(
        "--publish",
        action="store_true",
        help="Create the aggregate receipt once. Default verifies.",
    )
    args = parser.parse_args()
    report = audit(args.folder)
    study.hh._save(
        study.phase5.EVIDENCE / "phase7_blind_v4.json", _json(report), not args.publish
    )
    print(_json(report).decode())
