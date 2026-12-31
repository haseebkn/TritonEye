"""Grouped winter comparisons. Annotations never alter the reference lists."""

from __future__ import annotations

import argparse
import math
from collections import Counter
from pathlib import Path
from statistics import median
from typing import Any

from agents import phase9b, phase9d
from agents import phase9d1_clusters as study
from agents import phase9d1_winter as winter
from agents.artifacts import digest
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
Rows = list[Row]


def geometry(rows: Rows) -> Row:
    points = [p for w in rows for p in w["peaks"]]
    single = [p for p in points if p["size"] == 1]
    sizes = Counter(
        count
        for w in rows
        for count in Counter(p["component"] for p in w["peaks"]).values()
        if count > 1
    )
    occupied = [w for w in rows if w["peaks"]]
    return dict(
        windows=len(rows),
        occupied=len(occupied),
        passes=len({w["block"] for w in rows}),
        peaks=len(points),
        linked=len(points) - len(single),
        isolated=len(single),
        groups=sum(sizes.values()),
        sizes={str(k): v for k, v in sizes.items()},
        isolated_with_priority=sum(p["water_neighbour"] for p in single),
        isolated_with_any=sum(p["any_neighbour"] for p in single),
        links=sum(len(w["edges"]) for w in rows),
        tree_links=sum(e["tree"] for w in rows for e in w["edges"]),
    )


def comparisons(rows: Rows) -> Row:
    pairs = [
        (
            w["block"],
            [p for p in w["peaks"] if p["size"] > 1],
            [p for p in w["peaks"] if p["size"] == 1],
        )
        for w in rows
    ]
    mixed = [(block, a, b) for block, a, b in pairs if a and b]
    linked = [p for _, a, _ in pairs for p in a]
    isolated = [p for _, _, b in pairs for p in b]
    features = {}
    for key in (*winter.CONTEXT, *winter.CORE):
        diffs = [
            median(p[key] for p in a) - median(p[key] for p in b) for _, a, b in mixed
        ]
        features[key] = dict(
            linked=median(p[key] for p in linked) if linked else None,
            isolated=median(p[key] for p in isolated) if isolated else None,
            paired=median(diffs) if diffs else None,
            positive=sum(d > 0 for d in diffs),
            ties=diffs.count(0),
        )
    return dict(
        windows=len(mixed),
        passes=len({block for block, _, _ in mixed}),
        features=features,
    )


def links(rows: Rows) -> Rows:
    result = []
    for i, w in enumerate(rows):
        for edge in w["edges"]:
            p, q = (w["peaks"][j] for j in edge["indices"])
            if p["component"] != q["component"]:
                raise ValueError("Edge crosses groups")
            overlap = all(
                abs(a - b) <= 2 for a, b in zip(p["xy"], q["xy"], strict=True)
            )
            result.append(
                dict(
                    **edge,
                    group=(i, p["component"]),
                    block=w["block"],
                    near=p["near"] or q["near"],
                    overlap=overlap,
                )
            )
    return result


def paths(edges: Rows) -> Row:
    groups = {e["group"] for e in edges}

    def typical(values: list[float]) -> float | None:
        return median(values) if values else None

    channels = {}
    for b in study.BANDS:
        values = [e[b] for e in edges]
        if any(
            not (0 <= r["drop"] < math.inf) or (r["above_tail"] and not r["eligible"])
            for r in values
        ):
            raise ValueError("Inconsistent path level")
        medians = [
            median(e[b]["drop"] for e in edges if e["group"] == g) for g in groups
        ]
        channels[b] = dict(
            median_drop=typical([v["drop"] for v in values]),
            equal_group_drop=typical(medians),
            zero_drop=sum(v["drop"] == 0 for v in values),
            **{
                k: sum(v[k] for v in values)
                for k in ("above_background", "eligible", "above_tail")
            },
        )
    return dict(
        links=len(edges),
        groups=len(groups),
        passes=len({e["block"] for e in edges}),
        median_distance=typical([math.sqrt(e["distance_squared"]) for e in edges]),
        **channels,
        both={
            k: sum(e["hh"][k] and e["hv"][k] for e in edges)
            for k in ("above_background", "eligible", "above_tail")
        },
    )


def preservation(rows: Rows) -> Row:
    for w in rows:
        entries = w["entries"]
        if [r["rank"] for r in entries] != list(range(len(entries))) or [
            (r["rank"], r["xy"], r["component"], r["size"])
            for r in entries
            if r["baseline"]
        ] != [(p["rank"], p["xy"], p["component"], p["size"]) for p in w["peaks"]]:
            raise ValueError("Changed detection order or group labels")
    all_rows = [r for w in rows for r in w["entries"]]
    return dict(
        raw=len(all_rows),
        deferred=sum(r["reason"] == "defer" for r in all_rows),
        priority=sum(r["reason"] != "defer" for r in all_rows),
        water_priority=sum(r["water_priority"] for r in all_rows),
        existing=sum(r["baseline"] for r in all_rows),
        added=sum(r["added"] for r in all_rows),
        ranking_hashes_sha256=digest([w["ranking_sha256"] for w in rows]),
    )


def validate(r: Row) -> None:
    if r["binding"] != study.binding() or r["summary_sha256_lf"] != phase9b._hash(
        Path(__file__)
    ):
        raise ValueError("Changed protocol")
    totals = r["preserved"]
    if (
        totals["raw"],
        totals["priority"],
        totals["deferred"],
        totals["water_priority"],
        totals["existing"],
        totals["added"],
    ) != (4513, 2117, 2396, 2056, 115, 1):
        raise ValueError("Incomplete ranking")
    for name, g in r["geometry"].items():
        if (
            sum(int(k) * n for k, n in g["sizes"].items()) != g["linked"]
            or sum(g["sizes"].values()) != g["groups"]
            or g["linked"] + g["isolated"] != g["peaks"]
            or g["tree_links"] != g["linked"] - g["groups"]
            or not 0
            <= g["isolated_with_priority"]
            <= g["isolated_with_any"]
            <= g["isolated"]
            or r["paths"][name]["links"] != g["tree_links"]
        ):
            raise ValueError("Invalid group counts")
    full = r["geometry"]["all"]
    if (full["windows"], full["passes"], full["peaks"], full["linked"]) != (
        26,
        7,
        115,
        82,
    ) or r["paths"]["all_edges"]["links"] != full["links"]:
        raise ValueError("Different winter cohort")
    for paths_summary in r["paths"].values():
        for b in (*study.BANDS, "both"):
            x = paths_summary[b]
            if not (
                0 <= x["above_tail"] <= x["eligible"] <= paths_summary["links"]
                and 0 <= x["above_background"] <= paths_summary["links"]
            ):
                raise ValueError("Invalid path counts")


def summarize(data: Row) -> Row:
    if data["binding"] != study.binding():
        raise ValueError("Different annotations")
    rows = data["windows"]
    counts: Counter[int] = Counter()
    for w in rows:
        counts[w["block"]] += len(w["peaks"])
    busiest = counts.most_common(1)[0][0]
    parts = {
        "all": rows,
        "busiest": [w for w in rows if w["block"] == busiest],
        "rest": [w for w in rows if w["block"] != busiest],
    }
    edges = links(rows)
    tree = [e for e in edges if e["tree"]]
    metrics = dict(
        all=paths(tree),
        all_edges=paths(edges),
        busiest=paths([e for e in tree if e["block"] == busiest]),
        rest=paths([e for e in tree if e["block"] != busiest]),
        far=paths([e for e in tree if not e["near"]]),
        disjoint=paths([e for e in tree if not e["overlap"]]),
        far_disjoint=paths([e for e in tree if not e["near"] and not e["overlap"]]),
    )
    report = dict(
        binding=data["binding"],
        annotations_sha256=digest(data),
        summary_sha256_lf=phase9b._hash(Path(__file__)),
        preserved=preservation(rows),
        geometry={k: geometry(v) for k, v in parts.items()},
        comparisons={k: comparisons(parts[k]) for k in ("all", "rest")},
        paths=metrics,
    )
    validate(report)
    return report


def verify(*, local: bool = False) -> Row:
    saved = phase9d._load(study.PUBLIC)
    r: Row = saved["report"]
    if digest(r) != saved["report_sha256"]:
        raise ValueError("Changed grouped evidence")
    validate(r)
    if local:
        data = study.measure()
        if digest(phase9d._load(study.PRIVATE)) != digest(data) or digest(
            summarize(data)
        ) != digest(r):
            raise ValueError("Different annotation replay")
    return r


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--record", metavar="ANNOTATION_SHA256")
    modes.add_argument("--verify", action="store_true")
    modes.add_argument("--local", action="store_true")
    args = parser.parse_args()
    if args.record is not None:
        data = phase9d._load(study.PRIVATE)
        if digest(data) != args.record:
            raise ValueError("Incorrect annotation digest")
        r = summarize(data)
        publish_once(study.PUBLIC, _json(dict(report=r, report_sha256=digest(r))))
    else:
        r = verify(local=args.local)
    print("Cluster evidence SHA-256", digest(r))
    print("All", r["preserved"]["raw"], "detections accounted for")
    for name in ("all", "busiest", "rest"):
        g = r["geometry"][name]
        print(
            name,
            g["groups"],
            "groups containing",
            g["linked"],
            "peaks and",
            g["isolated"],
            "isolated",
        )
    for key in ("all", "rest", "all_edges"):
        p = r["paths"][key]
        print(
            key,
            p["links"],
            "links. Joined above local 99th percentiles in HH and HV respectively",
            p["hh"]["above_tail"],
            p["hv"]["above_tail"],
        )


if __name__ == "__main__":
    main()
