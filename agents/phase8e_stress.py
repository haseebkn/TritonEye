"""Paired synthetic sensitivity. Never create reviews or feed the real cohort."""

import argparse
from collections import Counter
from typing import Any

import numpy as np

from agents import (
    phase8b_score,
    phase8c,
    phase8d_stress,
    phase8e,
    phase8e_score,
    phase76,
)
from agents.hh_hv_metrics import _assignment
from agents.phase8e_cohort import require
from agents.public_cache import publish_once, read_metadata

Row = dict[str, Any]
OUTPUT = phase8e.EVIDENCE / "phase8e_synthetic.json"


def trial(kind: str, seed: int) -> Counter[str]:
    image, positions = phase8d_stress.scene(seed, kind)
    # Rotate response and noise together. Keep within-seed comparisons paired.
    points = positions.copy()
    for _ in range(seed % 4):
        points = [(y, 511 - x) for x, y in points]
    image = np.ascontiguousarray(np.rot90(image, seed % 4, axes=(1, 2)))
    queues = phase8b_score.queues(phase8c.guarded(phase76.rerank(image)))
    counts = Counter(windows=1, targets=len(points), discordant_members=0)
    hits = {}
    for mode, peaks in queues.items():
        links, _ = _assignment(peaks, points)
        hits[mode] = set(links.values())
        counts[mode + "/matched"] = len(links)
        counts[mode + "/peaks"] = len(peaks)
        counts[mode + "/covered_pixels"] = phase8e_score._covered(peaks)
        if len(points) == 2:
            counts[mode + "/both"] = int(len(links) == 2)
            counts[mode + "/weak_companion_missed"] = int(1 not in hits[mode])
    counts["discordant_members"] = len(hits["priority"] ^ hits["previous"])
    counts["gains"] = len(hits["priority"] - hits["previous"])
    counts["losses"] = len(hits["previous"] - hits["priority"])
    return counts


def report() -> Row:
    protocol = phase8e.freeze()
    cases: Row = {}
    total: Counter[str] = Counter()
    for kind in ("6", "10", "15", "20", "weak", "blank"):
        counts: Counter[str] = Counter()
        for n in range(12, 24):
            counts.update(trial(kind, n))
        cases[kind] = dict(counts)
        total.update(counts)
    return dict(
        schema="phase8e.synthetic.v1",
        protocol=protocol,
        cases=cases,
        total=dict(total),
        synthetic_only=True,
        seeds=[12, 23],
        rotations="counterclockwise quarter turns, seed modulo four",
        real_reviews=0,
        labels_admitted=0,
        promoted=False,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true")
    body = phase8e.encode(report())
    if parser.parse_args().publish:
        publish_once(OUTPUT, body)
    require(read_metadata(OUTPUT).replace(b"\r\n", b"\n") == body, "Synthetic drift")
    print(body.decode())


if __name__ == "__main__":
    main()
