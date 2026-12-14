"""Experimental dual-band ranking. No new peaks and no operational changes."""

import argparse
import json
from collections import Counter
from pathlib import Path

import numpy as np
from scipy.ndimage import uniform_filter

from agents import phase75 as old

V5 = "e7aa3ffdefdd5626a627ebe92cc8bea311ca4d9c227134888afa02dd90fe4e0d"
EVIDENCE = old.p.phase5.EVIDENCE


def evidence(patch):
    """Score co-located excess using local log-power variation at each scale."""
    if (
        patch.shape != (2, 61, 61)
        or not np.isfinite(patch).all()
        or (patch <= -60).any()
    ):
        raise ValueError("Incomplete evidence patch")
    power = 10 ** (patch.astype(float) / 10)
    scales = []
    for size in (1, 3, 5):
        db = 10 * np.log10(uniform_filter(power, (1, size, size)))
        # Keep the largest box inside the patch and away from the central guard.
        background = db[:, 2:-2, 2:-2][
            :, np.pad(np.zeros((15, 15), bool), 21, constant_values=True)
        ]
        median = np.median(background, axis=1)
        mad = np.median(abs(background - median[:, None]), axis=1)
        z = (db[:, 27:34, 27:34] - median[:, None, None]) / np.maximum(
            0.25, 1.4826 * mad[:, None, None]
        )
        # HV peak is fixed. Penalize displaced HH support in resolution pixels.
        y, x = np.indices((7, 7)) - 3
        hh = z[0] - 0.5 * np.hypot(x, y)
        j, i = np.unravel_index(hh.argmax(), hh.shape)
        joint = min(hh[j, i], z[1, 3, 3])
        scales.append(
            dict(
                size=size,
                hh_offset=[int(i) - 3, int(j) - 3],
                joint=float(joint),
                hv_z=float(z[1, 3, 3]),
            )
        )
    score = np.mean([s["joint"] + 0.25 * s["hv_z"] for s in scales])
    return dict(score=float(score), scales=scales)


def rerank(image):
    rows = old.rank(image)["rows"]
    budget = sum(r["reason"] == "supported_hv" for r in rows)
    for r in rows:
        x, y = r["xy"]
        r.update(evidence(image[:, y - 30 : y + 31, x - 30 : x + 31]))
        r["priority"] = r["reason"] not in ("supported_hv", "defer")
    pool = sorted(
        (r for r in rows if not r["priority"]), key=lambda r: (-r["score"], r["xy"])
    )
    for r in pool[:budget]:
        r["priority"] = True
    return rows


def audit(folder, version):
    receipt = json.loads((EVIDENCE / "phase75_blind.json").read_bytes())
    manifest, digest = (
        (receipt["manifest"], V5) if version == 5 else (old.p.BLIND_SHA, old.v4.REVIEW)
    )
    review = old.v4.blind.load_review(folder, manifest)
    totals = {k: Counter() for k in ("baseline", "previous", "priority")}
    matched = {}
    for key, w in review.items():
        if w["review_sha256"] != digest:
            raise ValueError("Unexpected review")
        rows = rerank(np.load(folder / (key + ".npy"), allow_pickle=False))
        modes = dict(
            baseline=[r["xy"] for r in rows],
            previous=[r["xy"] for r in rows if r["reason"] != "defer"],
            priority=[r["xy"] for r in rows if r["priority"]],
        )
        for mode in totals:
            totals[mode].update(old.v4.compare_all(modes, w["objects"], mode))
        objects = [o for o in w["objects"] if o["in_support"]]
        pairs, _ = old.v4.metrics._assignment(
            modes["baseline"], [o["center_xy"] for o in objects]
        )
        for i, j in pairs.items():
            o = objects[j]
            matched[o["object_id"]] = dict(provisional=o["classification"], **rows[i])
    return dict(review_sha256=digest, counts=totals, cases=matched, labels_admitted=0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    report = {f"v{v}": audit(args.root / f"SAR-Blind-V{v}", v) for v in (4, 5)}
    old.hh._save(EVIDENCE / "phase76.json", old.p._json(report), args.verify)
    print({k: v["counts"] for k, v in report.items()})
