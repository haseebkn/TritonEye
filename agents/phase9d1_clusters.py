"""Read-only geometry and radar connectivity on frozen winter detections."""

from __future__ import annotations

import hashlib
import heapq
import json
import math
from collections import Counter
from itertools import combinations
from pathlib import Path
from typing import Any

import numpy as np
from numpy.lib.stride_tricks import sliding_window_view

from agents import phase9b, phase9b_windows, phase9d
from agents import phase9d1_extra as plan
from agents import phase9d1_extra_run as source
from agents import phase9d1_rule50 as rule
from agents import phase9d1_structure as structure
from agents import phase9d1_winter as winter
from agents import phase9d1_winter_run as previous
from agents.artifacts import digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
Point = tuple[int, int]
SOURCE = "f36c4fc60b057e891217af2bc280f94f59a9672577f0e9969d06310636baea4d"
PROTOCOL = phase9b.EVIDENCE.parent / "PHASE9D1_CLUSTERS_PLAN.md"
PRIVATE = plan.ROOT.parent / "phase9d1_clusters" / "annotations.json"
PUBLIC = phase9b.EVIDENCE / "phase9d1_clusters.json"
BANDS = ("hh", "hv")
DISTANCE = 60
PAD = 10


def binding() -> Row:
    report = previous.verify()
    if digest(report) != SOURCE:
        raise ValueError("Changed winter evidence")
    return dict(
        schema="phase9d1.clusters.v1",
        winter_sha256=SOURCE,
        rule50_sha256=digest(rule.verify()),
        reference="phase75",
        protocol_sha256_lf=phase9b._hash(PROTOCOL),
        code_sha256_lf=phase9b._hash(Path(__file__)),
        development_only=True,
        independent_testing=False,
        thresholds_changed=False,
        new_acquisitions=0,
        membership_radius_px=DISTANCE,
        pad_px=PAD,
    )


def graph(points: list[Point]) -> tuple[list[int], list[Row]]:
    """Stable component labels and minimum spanning forest in priority order."""
    if len(set(points)) != len(points):
        raise ValueError("Duplicate centre")
    labels = list(range(len(points)))
    edges = []
    for i, j in combinations(labels, 2):
        x, y = points[i]
        u, v = points[j]
        d = (x - u) ** 2 + (y - v) ** 2
        if d <= DISTANCE**2:
            edges.append((d, i, j))
    result = []
    for d, i, j in sorted(edges):
        a, b = sorted((labels[i], labels[j]))
        tree = a != b
        if tree:
            labels = [a if k == b else k for k in labels]
        result.append(dict(indices=[i, j], distance_squared=d, tree=tree))
    return labels, result


def joining_level(db: Array, start: Point, end: Point) -> float:
    """Descending flood from one endpoint until the other can be reached."""
    if db.ndim != 2 or not np.isfinite(db).all():
        raise ValueError("Invalid radar levels")
    h, w = db.shape
    if not all(0 <= x < w and 0 <= y < h for x, y in (start, end)):
        raise ValueError("Endpoint outside rectangle")
    x, y = start
    todo = [(-float(db[y, x]), x, y)]
    seen = {start}
    while todo:
        cost, x, y = heapq.heappop(todo)
        if (x, y) == end:
            return -cost
        for v in range(max(0, y - 1), min(h, y + 2)):
            for u in range(max(0, x - 1), min(w, x + 2)):
                if (u, v) not in seen:
                    # The first predecessor popped has the best available
                    # path. Entry into this cell always pays the same level.
                    seen.add((u, v))
                    heapq.heappush(todo, (max(cost, -float(db[v, u])), u, v))
    raise ValueError("Unreachable endpoint")


def levels(db: Array, a: Row, b: Row, band: str) -> Row:
    """db is indexed in original pixel coordinates with a one-cell border."""
    x, y = a["xy"]
    u, v = b["xy"]
    x0, y0 = min(x, u) - PAD, min(y, v) - PAD
    x1, y1 = max(x, u) + PAD + 1, max(y, v) + PAD + 1
    if x0 < 1 or y0 < 1 or x1 >= db.shape[1] or y1 >= db.shape[0]:
        raise ValueError("Incomplete path support")
    join = joining_level(db[y0:y1, x0:x1], (x - x0, y - y0), (u - x0, v - y0))
    weaker = float(min(db[y, x], db[v, u]))
    background = max(p["background_" + band] for p in (a, b))
    tail = max(p["tail_" + band] for p in (a, b))
    return dict(
        drop=weaker - join,
        above_background=join > background,
        above_tail=join > tail,
        eligible=weaker > tail,
    )


def measure_paths(image: Array, peaks: list[Row]) -> list[Row]:
    labels, edges = graph([tuple(p["xy"]) for p in peaks])
    sizes = Counter(labels)
    for p, label in zip(peaks, labels, strict=True):
        p.update(component=label, size=sizes[label])
    for band, channel in zip(BANDS, image, strict=True):
        power = 10 ** (channel.astype(float) / 10)
        boxes = sliding_window_view(power, (3, 3)).mean(axis=(-2, -1))
        db = np.pad(10 * np.log10(boxes), 1, constant_values=np.nan)
        for p in peaks:
            x, y = p["xy"]
            sample = boxes[y - 30 : y + 29, x - 30 : x + 29][structure.BOXES]
            tail = float(10 * np.log10(np.quantile(sample, 0.99)))
            p["tail_" + band] = tail
            if not math.isclose(
                float(db[y, x]) - tail, p["prominence_" + band], abs_tol=1e-10
            ):
                raise ValueError("Different endpoint prominence")
        for e in edges:
            a, b = (peaks[i] for i in e["indices"])
            e[band] = levels(db, a, b, band)
    return edges


def annotate(ranked: Row, measured: Row, old: Row) -> tuple[list[Row], list[Row]]:
    """The sidecar has one entry per rank, including land and deferred rows."""
    entries = []
    selected = []
    water = iter(measured["peaks"])
    priority = iter(old["peaks"])
    for i, r in enumerate(ranked["reference"]["rows"]):
        item: Row = dict(
            rank=i,
            xy=r["xy"],
            reason=r["reason"],
            water_priority=False,
            baseline=False,
            added=False,
        )
        entries.append(item)
        if r["reason"] == "defer":
            continue
        prev = next(priority)
        if prev["reason"] != r["reason"]:
            raise ValueError("Trigger mismatch")
        if prev["surface"] == "land":
            continue
        p = next(water)
        if (
            p["xy"] != r["xy"]
            or p["reason"] != r["reason"]
            or p["near"] != (prev["surface"] == "near")
            or (p["baseline"], p["added"]) != (prev["baseline"], prev["added"])
            or (p["baseline"] and p["added"])
        ):
            raise ValueError("Priority order or membership differs")
        item.update(water_priority=True, baseline=p["baseline"], added=p["added"])
        if p["baseline"]:
            selected.append(dict(p, rank=i))
    if next(water, None) is not None or next(priority, None) is not None:
        raise ValueError("Unmatched detections")
    return entries, selected


def window(parent: plan.Parent, row: Row, old: Row, measured: Row) -> Row:
    if row["group"] != plan.WINTER or row["block"] != measured["block"]:
        raise ValueError("Wrong development cohort")
    image = source.decode(parent, row)
    ranked = phase9b_windows.rank(image)
    if (
        hashlib.sha256(image.tobytes()).hexdigest() != old["sigma_sha256"]
        or digest(ranked) != old["ranking_sha256"]
    ):
        raise ValueError("Changed radar or ranking")
    entries, peaks = annotate(ranked, measured, old)
    edges = measure_paths(image, peaks)
    for p in peaks:
        item = entries[p["rank"]]
        item.update(component=p["component"], size=p["size"])
        nearby = [
            r
            for r in entries
            if r["rank"] != p["rank"] and math.dist(r["xy"], p["xy"]) <= DISTANCE
        ]
        p.update(
            any_neighbour=bool(nearby),
            water_neighbour=any(r["water_priority"] for r in nearby),
        )
    if digest(ranked) != old["ranking_sha256"]:
        raise ValueError("Ranking modified")
    return dict(
        block=row["block"],
        ranking_sha256=old["ranking_sha256"],
        entries=entries,
        peaks=peaks,
        edges=edges,
    )


def inputs() -> list[tuple[Row, Row, Row]]:
    winter_data = phase9d._load(winter.PRIVATE)
    roster = phase9d._load(plan.PRIVATE)
    trace: list[Row] = json.loads(read_metadata(source.TRACE, 64 * 1024**2))
    if (
        digest(winter_data) != previous.verify()["measurements_sha256"]
        or digest(roster) != source.frozen()["roster_sha256"]
        or digest(trace) != source.verify()["measurements_sha256"]
    ):
        raise ValueError("Different private archive")
    rows = [
        (r, t)
        for r, t in zip(roster["rows"], trace, strict=True)
        if r["group"] == plan.WINTER
    ]
    return [(r, t, m) for (r, t), m in zip(rows, winter_data["windows"], strict=True)]


def measure() -> Row:
    info = binding()
    fixed = inputs()
    pool = plan.parents()
    windows = []
    for row, old, measured in fixed:
        windows.append(window(pool[row["parent"]], row, old, measured))
        if len(windows) % 5 == 0:
            print("Checked", len(windows), "winter windows", flush=True)
    if len(windows) != 26:
        raise ValueError("Missing winter windows")
    return dict(binding=info, windows=windows)


def main() -> None:
    if PRIVATE.exists():
        raise ValueError("Annotations already recorded")
    data = measure()
    publish_once(PRIVATE, _json(data))
    print(
        "All 26 full rankings reproduced, with",
        sum(len(w["entries"]) for w in data["windows"]),
        "ordered entries",
    )
    print("Annotation SHA-256", digest(data))


if __name__ == "__main__":
    main()
