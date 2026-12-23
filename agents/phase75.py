"""Non-operational HH/HV review ranking and frozen Phase 7 replay."""

import argparse
import hashlib
from collections import Counter
from pathlib import Path

import numpy as np

from agents import hh_hv_return_context as ctx
from agents import m184_validation as check
from agents import phase7 as p
from agents import phase7_v4 as v4

hh = p.hh
OUT = hh.ROOT / "phase75"
RING = np.ones((61, 61), bool)
RING[25:36, 25:36] = False


def rank(image):
    """Estimate the combined noise plus clutter background. Never discard a peak."""
    if (
        image.shape != (2, 512, 512)
        or not np.isfinite(image).all()
        or (image <= -60).any()
    ):
        raise ValueError("Full calibrated HH/HV support required")
    peaks, stats = p.generator.generate(
        image, polarizations=("HH", "HV"), settings=p.generator.frozen_settings()[0]
    )
    if stats["evaluated_pixels"] != 452**2:
        raise ValueError("Incomplete support")
    power = 10 ** (image.astype(float) / 10)
    blocks = power[1].reshape(16, 32, 16, 32).mean((1, 3))
    floor = float(10 * np.log10(np.quantile(blocks, 0.1)))
    rows = []
    for c in peaks:
        x, y = c["peak_pixel_xy"]
        ring = power[1, y - 30 : y + 31, x - 30 : x + 31]
        sample = ring[RING]
        # Winsorize bright outliers. Penalize heterogeneous sectors up to 2 dB.
        tail = np.quantile(sample, 0.99)
        bg = 10 * np.log10(np.minimum(sample, tail).mean())
        sectors = [
            np.median(s)
            for s in (ring[:25], ring[-25:], ring[25:36, :25], ring[25:36, -25:])
        ]
        spread = 10 * np.log10(max(sectors) / min(sectors))
        threshold = max(floor + 6, bg + 6, 10 * np.log10(tail) + 2) + min(2, spread / 2)
        margin = float(image[1, y, x] - threshold)
        core = power[1, y - 2 : y + 3, x - 2 : x + 3]
        inner = core[1:4, 1:4]
        support = int((inner > 10 ** ((bg + 3) / 10)).sum())
        small, large = [float(10 * np.log10(a.mean()) - bg) for a in (inner, core)]
        if "HH" in c["triggered_polarizations"]:
            reason = "dual" if "HV" in c["triggered_polarizations"] else "hh_only"
        elif margin >= 4:
            reason = "strong_hv"
        elif margin >= 0 and support >= 3 and (small >= 3 or large >= 2):
            reason = "supported_hv"
        else:
            reason = "defer"
        rows.append(
            dict(
                xy=[x, y],
                reason=reason,
                hv_margin_db=margin,
                hv_threshold_db=float(threshold),
                hv_background_db=float(bg),
                sector_spread_db=float(spread),
                support=support,
                contrast_3_db=small,
                contrast_5_db=large,
            )
        )
    rows.sort(
        key=lambda r: (
            ("dual", "strong_hv", "supported_hv", "hh_only", "defer").index(
                r["reason"]
            ),
            -r["hv_margin_db"],
            r["xy"],
        )
    )
    return dict(hv_floor_proxy_db=floor, rows=rows)


def points(result, primary):
    return [
        tuple(r["xy"]) for r in result["rows"] if not primary or r["reason"] != "defer"
    ]


def summary(results):
    counts = Counter(r["reason"] for result in results for r in result["rows"])
    return dict(
        windows=len(results),
        baseline=counts.total(),
        priority=counts.total() - counts["defer"],
        by_reason=dict(counts),
    )


def association(a, protocol, window, xml):
    result = rank(a)
    xy = points(result, False)
    water = hh.shore.screen_points(
        [hh.shore.locate(xml, window[1] + y, window[0] + x) for x, y in xy]
    )
    peaks = [
        dict(peak_pixel_xy=list(pt), shoreline=s)
        for pt, s in zip(xy, water, strict=True)
    ]
    return {
        mode: check.evaluate(
            protocol,
            window,
            [r for r in peaks if tuple(r["peak_pixel_xy"]) in points(result, primary)],
        )
        for mode, primary in (("baseline", False), ("priority", True))
    }


def controls():
    _, evidence = check.assess(verify=True)
    root = check.INTAKE / "runs" / check.SOURCE
    private = p.phase5._checked(
        root / "private.json",
        "6123f08eb6c5851066b592ea1c0160fe1d44e8b320c269696cbcb84ab7e0806a",
    )
    a = np.load(root / "sigma0.npy", allow_pickle=False)
    if (
        hashlib.sha256(a.tobytes()).hexdigest()
        != "bbdea8175fa9f2ef37e09e29c6870468d3440a92c16a526b002c0592601308f4"
    ):
        raise ValueError("Changed control")
    first = association(
        a,
        evidence["protocol"],
        private["window"],
        (check.INTAKE / "annotation/iw-hh.xml").read_bytes(),
    )
    meta, a = hh.fresh.prepare("ocean")
    choice = hh.fresh._selection("ocean")
    hashes = {
        f"annotation/iw-{b}.xml": meta["source_sha256"][f"annotation/iw-{b}.xml"]
        for b in ("hh", "hv")
    }
    roots, docs = zip(
        *(
            ctx.motion._document(ctx._annotation(meta, k), b, choice["candidate"])
            for k, b in zip(hashes, hh._BANDS, strict=True)
        ),
        strict=True,
    )
    doc, _, _ = hh.intake._locate(*docs, choice["candidate"])
    timing, prediction = ctx.motion.forecast(choice, roots, doc, hashes)
    protocol = dict(
        timing=timing,
        prediction=prediction,
        primary_radius_m=100,
        sensitivity_radii_m=[50, 150, 250],
    )
    second = association(
        a, protocol, meta["window"], ctx._annotation(meta, "annotation/iw-hh.xml")
    )
    return [first, second]


def replay(folder, verify=False):
    baseline = p.phase5._checked(p.OUT / "analysis.json", v4.ANALYSIS)
    old = {r["file_sha256"]: r for r in baseline["rows"]}
    results = {}
    for row, root in p.records():
        key = row["file_sha256"]
        result = rank(p.image(row, root))
        if key in results or sorted(points(result, False)) != sorted(
            map(tuple, old[key]["raw"])
        ):
            raise ValueError("Baseline drift")
        results[key] = result
    if results.keys() != old.keys():
        raise ValueError("Missing windows")
    review = v4.blind.load_review(folder, p.BLIND_SHA)
    if any(w["review_sha256"] != v4.REVIEW for w in review.values()):
        raise ValueError("Changed V4")
    subset = {k: results[w["source_sha256"]] for k, w in review.items()}
    report = dict(
        schema="tritoneye.phase75.v1",
        baseline_sha256=v4.ANALYSIS,
        results_sha256=p.digest(results),
        by_setting={
            s: summary([results[k] for k, r in old.items() if r["setting"] == s])
            for s in sorted({r["setting"] for r in old.values()})
        },
        v4=summary(list(subset.values())),
        provisional_agreement={
            mode: p.phase6.compare(
                review, {k: points(r, primary) for k, r in subset.items()}
            )
            for mode, primary in (("baseline", False), ("priority", True))
        },
        m184_controls=controls(),
        labels_admitted=0,
        precision=None,
        recall=None,
        operational_alerts=0,
    )
    hh._save(OUT / "ranking.json", p._json(results), verify)
    hh._save(p.phase5.EVIDENCE / "phase75.json", p._json(report), verify)
    print(report["by_setting"], report["v4"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("v4", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    replay(args.v4, args.verify)
