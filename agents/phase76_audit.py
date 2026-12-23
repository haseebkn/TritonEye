"""Audit the exposed V5 review and test the Phase 7.6 ranking for overfitting.

Development diagnostics only. The V4 and V5 annotations are provisional,
were exposed before the Phase 7.5 and 7.6 rules were written, and admit no
labels. Nothing here changes the frozen ranking in agents/phase76.py.
"""

import argparse
import hashlib
import itertools
import json
import math
import re
from collections import Counter
from pathlib import Path
from typing import Any

import numpy as np
from scipy.ndimage import uniform_filter

from agents import phase76 as model

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

old = model.old
FOCUS = ("A08-01", "A08-02", "A02-04", "A04-05", "A04-07", "A05-03", "A06-06")
CLASSES = ("Possible vessel", "Uncertain", "Speckle or imaging artifact")
BASE: Row = dict(floor=0.25, w=0.25, pen=0.5, half=3, sizes=(1, 3, 5), stat="mad")
GRID: Row = dict(
    floor=(0.1, 0.25, 0.5),
    w=(0.0, 0.25, 0.5),
    pen=(0.25, 0.5, 1.0),
    half=(1, 2, 3),
    sizes=((1, 3, 5), (1, 3), (3, 5, 7)),
)
_QUOTE = re.compile(
    r"(HH|HV): local background \(ring 11x11-41x41 mean\) (-?[\d.]+) dB; "
    r"peak pixel within 3 px (-?[\d.]+) dB \([+-][\d.]+ dB\); "
    r"max 3x3 mean (-?[\d.]+) dB \([+-][\d.]+ dB\) at \((\d+),(\d+)\); "
    r"5x5 mean at centre (-?[\d.]+) dB"
)


def score(
    patch: Array,
    floor: float,
    w: float,
    pen: float,
    half: int,
    sizes: tuple[int, ...],
    stat: str,
) -> float:
    """Parametrized copy of phase76.evidence. BASE reproduces it exactly."""
    power = 10 ** (patch.astype(float) / 10)
    mask = np.pad(np.zeros((15, 15), bool), 21, constant_values=True)
    y, x = np.indices((2 * half + 1,) * 2) - half
    values = []
    for size in sizes:
        db = 10 * np.log10(uniform_filter(power, (1, size, size)))
        bg = db[:, 2:-2, 2:-2][:, mask]
        med = np.median(bg, axis=1)
        if stat == "mad":
            spread = 1.4826 * np.median(abs(bg - med[:, None]), axis=1)
        else:
            spread = bg.std(axis=1)
        core = db[:, 30 - half : 31 + half, 30 - half : 31 + half]
        z = (core - med[:, None, None]) / np.maximum(floor, spread[:, None, None])
        joint = min((z[0] - pen * np.hypot(x, y)).max(), z[1, half, half])
        values.append(joint + w * z[1, half, half])
    return float(np.mean(values))


def allocate(rows: list[Row], scores: list[float]) -> list[bool]:
    budget = sum(r["reason"] == "supported_hv" for r in rows)
    chosen = [r["reason"] not in ("supported_hv", "defer") for r in rows]
    pool = sorted(
        (i for i, c in enumerate(chosen) if not c),
        key=lambda i: (-scores[i], rows[i]["xy"]),
    )
    for i in pool[:budget]:
        chosen[i] = True
    return chosen


def load(
    root: Path, version: int
) -> dict[str, tuple[Row, list[Row], list[Array], Array]]:
    folder = root / f"SAR-Blind-V{version}"
    receipt = json.loads((model.EVIDENCE / "phase75_blind.json").read_bytes())
    manifest, digest = (
        (receipt["manifest"], model.V5)
        if version == 5
        else (old.p.BLIND_SHA, old.v4.REVIEW)
    )
    review = old.v4.blind.load_review(folder, manifest)
    data = {}
    for key, window in review.items():
        if window["review_sha256"] != digest:
            raise ValueError("Unexpected review")
        a = np.load(folder / (key + ".npy"), allow_pickle=False)
        rows = old.rank(a)["rows"]
        patches = [
            a[:, r["xy"][1] - 30 : r["xy"][1] + 31, r["xy"][0] - 30 : r["xy"][0] + 31]
            for r in rows
        ]
        data[key] = (window, rows, patches, a)
    return data


def count(
    data: dict[str, tuple[Row, list[Row], list[Array], Array]],
    chosen: dict[str, list[bool]],
) -> Counter[str]:
    total: Counter[str] = Counter()
    for key, (window, rows, _, _) in data.items():
        pts = [r["xy"] for r, c in zip(rows, chosen[key], strict=True) if c]
        total.update(old.v4.compare_all({"m": pts}, window["objects"], "m"))
    return total


def _db(x: Any) -> Any:
    return 10 * np.log10(x)


def quoted(a: Array, x: int, y: int) -> dict[str, tuple[Any, ...]]:
    """Reviewer's stated method: 41x41 box minus 11x11 guard, clipped at edges."""
    result = {}
    for b, name in enumerate(("HH", "HV")):
        power = 10 ** (a[b].astype(float) / 10)
        y0, x0 = max(0, y - 20), max(0, x - 20)
        box = power[y0 : y + 21, x0 : x + 21]
        keep = np.ones(box.shape, bool)
        keep[max(0, y - 5) - y0 : y + 6 - y0, max(0, x - 5) - x0 : x + 6 - x0] = False
        means = uniform_filter(power, 3, mode="reflect")
        near = means[max(0, y - 3) : y + 4, max(0, x - 3) : x + 4]
        j, i = np.unravel_index(near.argmax(), near.shape)
        result[name] = (
            float(_db(box[keep].mean())),
            float(a[b, max(0, y - 3) : y + 4, max(0, x - 3) : x + 4].max()),
            float(_db(near.max())),
            (int(max(0, x - 3) + i), int(max(0, y - 3) + j)),
            float(_db(power[max(0, y - 2) : y + 3, max(0, x - 2) : x + 3].mean())),
        )
    return result


def reproduce(data: dict[str, tuple[Row, list[Row], list[Array], Array]]) -> Row:
    """Compare every quoted HH and HV value with an independent recomputation."""
    checked: Counter[str] = Counter()
    worst = 0.0
    for _, (window, _, _, a) in data.items():
        for o in window["objects"]:
            mine = quoted(a, *o["center_xy"])
            for band, bg, peak, m3, mx, my, c5 in _QUOTE.findall(o["evidence"]):
                ref = mine[band]
                diffs = [
                    abs(float(v) - r)
                    for v, r in zip(
                        (bg, peak, m3, c5), (ref[0], ref[1], ref[2], ref[4])
                    )
                ]
                worst = max(worst, *diffs)
                checked["values"] += 4
                checked["within_0.05_db"] += sum(d <= 0.051 for d in diffs)
                checked["locations"] += 1
                checked["location_exact"] += (int(mx), int(my)) == ref[3]
    return dict(checked, max_abs_difference_db=round(worst, 3))


def cases(data: dict[str, tuple[Row, list[Row], list[Array], Array]]) -> Row:
    out = {}
    objects = {
        o["object_id"]: (k, o) for k, (w, *_) in data.items() for o in w["objects"]
    }
    ranked = {k: model.rerank(a) for k, (_, _, _, a) in data.items()}
    for oid in FOCUS:
        key, o = objects[oid]
        a = data[key][3]
        rows = ranked[key]
        r = min(rows, key=lambda q: (math.dist(q["xy"], o["center_xy"]), q["xy"]))
        x, y = r["xy"]
        power = 10 ** (a.astype(float) / 10)
        ring = power[:, y - 30 : y + 31, x - 30 : x + 31][:, old.RING]
        bg = _db(ring.mean(axis=1))
        pool = sorted(
            (q for q in rows if q["reason"] in ("supported_hv", "defer")),
            key=lambda q: (-q["score"], q["xy"]),
        )
        out[oid] = dict(
            window=key,
            classification=o["classification"],
            review_center=o["center_xy"],
            peak=r["xy"],
            offset_px=round(math.dist(r["xy"], o["center_xy"]), 2),
            reason=r["reason"],
            hv_margin_db=round(r["hv_margin_db"], 2),
            core_support=r["support"],
            contrast_3x3_unclipped_db={
                b: round(
                    float(_db(power[i, y - 1 : y + 2, x - 1 : x + 2].mean()) - bg[i]), 2
                )
                for i, b in enumerate(("HH", "HV"))
            },
            score=round(r["score"], 3),
            hh_offsets=[s["hh_offset"] for s in r["scales"]],
            experimental_priority=r["priority"],
            pool_rank=next(i for i, q in enumerate(pool, 1) if q is r),
            window_budget=sum(q["reason"] == "supported_hv" for q in rows),
        )
    return out


def null(
    data: dict[str, tuple[Row, list[Row], list[Array], Array]], draws: int, seed: int
) -> Row:
    rng = np.random.default_rng(seed)
    samples: Any = []
    for _ in range(draws):
        chosen = {
            k: allocate(rows, list(rng.random(len(rows))))
            for k, (_, rows, _, _) in data.items()
        }
        c = count(data, chosen)
        samples.append([c[k] for k in CLASSES])
    samples = np.array(samples)
    prev = count(
        data, {k: [r["reason"] != "defer" for r in v[1]] for k, v in data.items()}
    )
    exp = count(
        data,
        {k: allocate(v[1], [score(q, **BASE) for q in v[2]]) for k, v in data.items()},
    )
    return {
        k: dict(
            previous=prev[k],
            experimental=exp[k],
            random_mean=round(float(samples[:, i].mean()), 3),
            p_random_at_least=round(float((samples[:, i] >= exp[k]).mean()), 4),
            p_random_at_most=round(float((samples[:, i] <= exp[k]).mean()), 4),
        )
        for i, k in enumerate(CLASSES)
    }


def sensitivity(
    sets: dict[str, dict[str, tuple[Row, list[Row], list[Array], Array]]],
) -> Row:
    rows = []
    for combo in itertools.product(*GRID.values()):
        prm = dict(BASE, **dict(zip(GRID, combo, strict=True)))
        row = {}
        for v, data in sets.items():
            chosen = {
                k: allocate(d[1], [score(q, **prm) for q in d[2]])
                for k, d in data.items()
            }
            c = count(data, chosen)
            row[v] = tuple(c[k] for k in CLASSES)
        rows.append(row)
    claimed = dict(v4=(2, 1, 2), v5=(0, 3, 4))
    return dict(
        configurations=len(rows),
        grid={
            k: [list(v) if isinstance(v, tuple) else v for v in vs]
            for k, vs in GRID.items()
        },
        reproduce_all_claimed=sum(r == claimed for r in rows),
        v4_possible_vessel=dict(Counter(r["v4"][0] for r in rows)),
        v4_artifact=dict(Counter(r["v4"][2] for r in rows)),
        v5_uncertain=dict(Counter(r["v5"][1] for r in rows)),
        v5_artifact=dict(Counter(r["v5"][2] for r in rows)),
    )


def run(root: Path, verify: bool = False) -> Row:
    sets = {f"v{v}": load(root, v) for v in (4, 5)}
    for data in sets.values():
        for _, rows, patches, a in data.values():
            ref = model.rerank(a)
            if any(
                abs(score(q, **BASE) - r["score"]) > 1e-9
                for q, r in zip(patches, ref, strict=True)
            ):
                raise ValueError("Parametrized score differs from phase76")
    v5 = json.loads((root / "SAR-Blind-V5/review.json").read_bytes())
    report = dict(
        schema="tritoneye.phase76.audit.v1",
        v5_review_sha256=hashlib.sha256(
            (root / "SAR-Blind-V5/review.json").read_bytes()
        ).hexdigest(),
        v5_classes=dict(
            Counter(o["classification"] for w in v5["windows"] for o in w["objects"])
        ),
        v5_verified_empty=[w["verified_empty"] for w in v5["windows"]],
        v5_reproduction=reproduce(sets["v5"]),
        v5_cases=cases(sets["v5"]),
        random_allocation={v: null(d, 4000, 20261213) for v, d in sets.items()},
        sensitivity=sensitivity(sets),
        ranking_sha256=hashlib.sha256(
            Path(model.__file__).read_text().encode()
        ).hexdigest(),
        labels_admitted=0,
        precision=None,
        recall=None,
    )
    old.hh._save(model.EVIDENCE / "phase76_audit.json", old.p._json(report), verify)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    result = run(args.root, args.verify)
    print(json.dumps({k: result[k] for k in ("v5_reproduction", "sensitivity")}))
    print(json.dumps(result["random_allocation"]))
