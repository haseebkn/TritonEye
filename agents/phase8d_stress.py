"""Synthetic sensitivity checks. Never admitted to the blind pack."""

import json
from collections import Counter
from typing import Any

import numpy as np

from agents import phase8d as d

Array = np.ndarray[Any, Any]


def scene(seed: int, kind: str) -> tuple[Array, list[tuple[int, int]]]:
    rng = np.random.default_rng(seed)
    y, x = np.ogrid[-256:256, -256:256]
    power = rng.gamma(4, 0.25, (2, 512, 512))
    centers = [(256, 256)]

    def add(offset: int, hh: float, hv: float, width: float = 1.2) -> None:
        profile = np.exp(-0.5 * (((x - offset) / width) ** 2 + (y / 1.1) ** 2))
        power[:] += profile * (10 ** (np.array([hh, hv])[:, None, None] / 10) - 1)

    # Isolated reference, extended response, and weak companion near a strong peak.
    db = 6 + seed % 6
    if kind == "weak":
        add(0, db - 3, db)
    elif kind == "elongated":
        add(0, 14, 12, 8)
    elif kind == "blank":
        centers = []
    else:
        offset = int(kind)
        add(0, 24, 20)
        add(offset, db - 3, db)
        centers.append((256 + offset, 256))
    return (10 * np.log10(power) - np.array([16, 24])[:, None, None]).astype(
        "<f4"
    ), centers


def run() -> None:
    seal = d.lock()
    report = {}
    for kind in ("blank", "weak", "elongated", "6", "10", "15", "20", "25"):
        counts: Counter[str] = Counter()
        for seed in range(12):
            image, centers = scene(seed, kind)
            rows = d.c.guarded(d.phase76.rerank(image))
            counts.update(d.diagnostic(rows, centers, centers[0] if centers else None))
            for m, peaks in d.s.queues(rows).items():
                counts[m + "/peaks"] += len(peaks)
            counts["windows"] += 1
        report[kind] = dict(counts)
    result = dict(protocol=seal, synthetic_only=True, seed_range=[0, 11], cases=report)
    dest = d.b.EVIDENCE / "phase8d_synthetic.json"
    data = json.dumps(result, sort_keys=True, indent=2) + "\n"
    if dest.exists():
        d.b.require(dest.read_text() == data, "Synthetic replay drift")
    else:
        with dest.open("x") as f:
            f.write(data)
    print("Synthetic diagnostics reproduced", seal)


if __name__ == "__main__":
    run()
