"""Offline two-mode review of the frozen Phase 9D.1 spatial groups."""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
from collections import Counter
from itertools import combinations, groupby
from pathlib import Path
from typing import Any

from agents import hh_hv_blind_pack as display
from agents import phase9b, phase9b_windows, phase9d
from agents import phase9d1_clusters as clusters
from agents import phase9d1_clusters_run as prior
from agents import phase9d1_extra as roster
from agents import phase9d1_extra_run as source
from agents.artifacts import digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Rows = list[Row]
SOURCE = "a63a86da665353be4340fb35ebfb485a40a12fe9e697ed22ce6efc4bcd1dd7c4"
TEMPLATE = Path(__file__).with_suffix(".html")
PROTOCOL = phase9b.EVIDENCE.parent / "PHASE9D1_REVIEW_PLAN.md"
PUBLIC = phase9b.EVIDENCE / "phase9d1_review.json"
PRIVATE = roster.ROOT.parent / "phase9d1_review" / "review.html"


def binding() -> Row:
    report = prior.verify()
    if digest(report) != SOURCE:
        raise ValueError("Cluster evidence differs")
    return dict(
        schema="phase9d1.review.v1",
        clusters_sha256=SOURCE,
        annotations_sha256=report["annotations_sha256"],
        rule50_sha256=report["binding"]["rule50_sha256"],
        reference="phase75",
        development_only=True,
        thresholds_changed=False,
        independent_testing=False,
        new_acquisitions=0,
        labels_admitted=0,
        protocol_sha256_lf=phase9b._hash(PROTOCOL),
        code_sha256_lf=phase9b._hash(Path(__file__)),
        template_sha256_lf=phase9b._hash(TEMPLATE),
        display_sha256_lf=phase9b._hash(Path(display.__file__)),
        display_db=list(display.DISPLAY),
    )


def frame(points: list[list[int]]) -> list[int]:
    """One native square containing all 61-pixel footprints, even at the image edge."""
    if not points or any(
        len(p) != 2 or any(not 30 <= v <= 481 for v in p) for p in points
    ):
        raise ValueError("Missing native support")
    axes = list(zip(*points, strict=True))
    size = max(max(a) - min(a) for a in axes) + 61
    origin = [max(0, min(512 - size, (max(a) + min(a) + 1 - size) // 2)) for a in axes]
    if any(
        not origin[j] + 30 <= p[j] < origin[j] + size - 30
        for p in points
        for j in (0, 1)
    ):
        raise ValueError("Clipped inspection footprint")
    return [*origin, size]


def make_window(entries: Rows, index: int, contexts: Rows) -> Rows:
    """Only annotate a copy. Component numbers are local to each source window."""
    peaks = [r for r in entries if r["baseline"]]
    labels, _ = clusters.graph([tuple(p["xy"]) for p in peaks])
    sizes = Counter(labels)
    groups: dict[int, Row] = {}
    for p, label in zip(peaks, labels, strict=True):
        if p["component"] != label or p["size"] != sizes[label]:
            raise ValueError("Different component membership")
        if label not in groups:
            c = dict(id=len(contexts) + 1, window=index, ranks=[])
            contexts.append(c)
            groups[label] = c
        groups[label]["ranks"].append(p["rank"])
    for group in groups.values():
        group["box"] = frame([entries[i]["xy"] for i in group["ranks"]])
    result = []
    for i, r in enumerate(entries):
        if (
            r["rank"] != i
            or (r["added"] and r["baseline"])
            or ((r["added"] or r["baseline"]) and not r["water_priority"])
        ):
            raise ValueError("Rank or list membership changed")
        frame([r["xy"]])
        result.append(
            dict(r, context=groups[r["component"]]["id"] if r["baseline"] else 0)
        )
    return result


def workload(windows: Rows) -> Row:
    """Count each return to an interrupted context as a new visit."""
    path = [r["context"] for w in windows for r in w["entries"] if r["baseline"]]
    visits = [k for k, _ in groupby(path)]
    runs = Counter(visits)
    size = Counter(path)
    positions: dict[int, list[int]] = {}
    for i, key in enumerate(path):
        positions.setdefault(key, []).append(i)
    hypothetical = [i for ids in positions.values() for i in ids]
    return dict(
        windows=len(windows),
        responses=len(path),
        groups=sum(v > 1 for v in size.values()),
        singletons=sum(v == 1 for v in size.values()),
        distinct=len(size),
        interleaved=sum(n > 1 for n in runs.values()),
        individual_visits=len(path),
        grouped_visits=len(visits),
        individual_switches=max(0, len(path) - 1),
        grouped_switches=max(0, len(visits) - 1),
        revisits=len(visits) - len(size),
        adjacent_stays=len(path) - len(visits),
        most_visits=max(runs.values(), default=0),
        hypothetical_positions_changed=sum(i != j for j, i in enumerate(hypothetical)),
        hypothetical_inversions=sum(i > j for i, j in combinations(hypothetical, 2)),
    )


def framing(windows: Rows, contexts: Rows) -> Row:
    overlaps = set()
    close = wide = 0
    distances = []
    for group in contexts:
        w = group["window"]
        ids = group["ranks"]
        xy = [windows[w]["entries"][i]["xy"] for i in ids]
        if group["box"] != frame(xy):
            raise ValueError("Different review frame")
        span = 0.0
        for i, j in combinations(range(len(ids)), 2):
            d = math.dist(xy[i], xy[j])
            distances.append(d)
            span = max(span, d)
            if max(abs(a - b) for a, b in zip(xy[i], xy[j], strict=True)) <= 10:
                overlaps.update([(w, ids[i]), (w, ids[j])])
                close += 1
        wide += span > clusters.DISTANCE
    return dict(
        largest_group=max(len(g["ranks"]) for g in contexts),
        largest_box=max(g["box"][2] for g in contexts),
        diameter_over_radius=wide,
        minimum_separation_px=min(distances),
        overlapping_pairs=close,
        markers_with_overlap=len(overlaps),
    )


def audit(data: Row, archive: Row) -> Row:
    windows = data["windows"]
    contexts = data["contexts"]
    expected: Rows = []
    for i, (w, original) in enumerate(zip(windows, archive["windows"], strict=True)):
        if w["entries"] != make_window(original["entries"], i, expected):
            raise ValueError("Changed ordered detection")
    if contexts != expected:
        raise ValueError("Context index differs")
    blocks = [w["block"] for w in archive["windows"]]
    totals: Counter[int] = Counter()
    for b, w in zip(blocks, windows, strict=True):
        totals[b] += sum(r["baseline"] for r in w["entries"])
    busiest = totals.most_common(1)[0][0]
    parts = {
        name: workload(
            [
                w
                for w, b in zip(windows, blocks, strict=True)
                if (b == busiest) == select
            ]
        )
        for name, select in [("busiest", True), ("rest", False)]
    }
    return dict(all=workload(windows), **parts, frames=framing(windows, contexts))


def build() -> tuple[bytes, Row]:
    info = binding()
    archive = phase9d._load(clusters.PRIVATE)
    if digest(archive) != info["annotations_sha256"]:
        raise ValueError("Different source annotations")
    pool = roster.parents()
    windows: Rows = []
    contexts: Rows = []
    inputs = zip(clusters.inputs(), archive["windows"], strict=True)
    for i, ((row, old, observed), w) in enumerate(inputs):
        image = source.decode(pool[row["parent"]], row)
        ranked = phase9b_windows.rank(image)
        if (
            row["group"] != roster.WINTER
            or row["block"] != w["block"]
            or hashlib.sha256(image.tobytes()).hexdigest() != old["sigma_sha256"]
            or not digest(ranked) == w["ranking_sha256"] == old["ranking_sha256"]
        ):
            raise ValueError("Different image or reference ranking")
        entries, _ = clusters.annotate(ranked, observed, old)
        actual = make_window(w["entries"], i, contexts)
        if len(entries) != len(actual) or any(
            any(a[k] != v for k, v in r.items())
            for r, a in zip(entries, actual, strict=True)
        ):
            raise ValueError("Marker or priority mismatch")
        windows.append(
            dict(
                entries=actual,
                png=base64.b64encode(display._preview(image)).decode("ascii"),
            )
        )
        if len(windows) % 5 == 0:
            print("Verified and rendered", len(windows), "windows", flush=True)
    data = dict(windows=windows, contexts=contexts, source=SOURCE)
    stats = audit(data, archive)
    template = TEMPLATE.read_text(encoding="utf-8")
    if template.count("__PACKET__") != 1:
        raise ValueError("Missing packet slot")
    packet = json.dumps(data, separators=(",", ":"), sort_keys=True, allow_nan=False)
    html = template.replace("__PACKET__", packet.replace("<", "\\u003c")).encode()
    report = dict(
        binding=info,
        preserved=prior.verify()["preserved"],
        workload=stats,
        review_sha256=hashlib.sha256(html).hexdigest(),
        human_runs=0,
        active_seconds=None,
        missed_markers=None,
    )
    validate(report)
    return html, report


def validate(r: Row) -> None:
    if (
        r["binding"] != binding()
        or r["preserved"] != prior.verify()["preserved"]
        or (r["human_runs"], r["active_seconds"], r["missed_markers"])
        != (0, None, None)
    ):
        raise ValueError("Reference, protocol or human outcomes differ")
    w = r["workload"]
    for k in ("all", "busiest", "rest"):
        p = w[k]
        if (
            p["distinct"] != p["groups"] + p["singletons"]
            or p["responses"] != p["individual_visits"]
            or p["grouped_visits"] != p["distinct"] + p["revisits"]
            or p["adjacent_stays"] != p["individual_visits"] - p["grouped_visits"]
            or not p["distinct"] <= p["grouped_visits"] <= p["responses"]
            or p["grouped_switches"] != p["grouped_visits"] - 1
            or p["individual_switches"] != p["responses"] - 1
        ):
            raise ValueError("Invalid visit counts")
    full = w["all"]
    if (full["windows"], full["responses"], full["groups"], full["singletons"]) != (
        26,
        115,
        13,
        33,
    ):
        raise ValueError("Different review cohort")
    for key in ("windows", "responses", "groups", "singletons", "grouped_visits"):
        if full[key] != w["busiest"][key] + w["rest"][key]:
            raise ValueError("Different pass totals")


def verify(*, local: bool = False) -> Row:
    saved = phase9d._load(PUBLIC)
    report: Row = saved["report"]
    if digest(report) != saved["report_sha256"]:
        raise ValueError("Changed public evidence")
    validate(report)
    if local:
        html, replay = build()
        if (
            digest(report) != digest(replay)
            or read_metadata(PRIVATE, 64 * 1024**2) != html
        ):
            raise ValueError("Offline review replay differs")
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--record", action="store_true")
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.record:
        html, r = build()
        publish_once(PRIVATE, html)
        publish_once(PUBLIC, _json(dict(report=r, report_sha256=digest(r))))
    else:
        r = verify(local=args.local)
    print("Review evidence SHA-256", digest(r))
    print(
        "Original ranks",
        r["preserved"]["raw"],
        "Water priority",
        r["preserved"]["water_priority"],
    )
    for key in ("all", "busiest", "rest"):
        s = r["workload"][key]
        print(
            key,
            s["responses"],
            "responses",
            s["distinct"],
            "contexts",
            s["grouped_visits"],
            "visits",
            s["revisits"],
            "revisits",
        )
    print("No human results or timings recorded.")


if __name__ == "__main__":
    main()
