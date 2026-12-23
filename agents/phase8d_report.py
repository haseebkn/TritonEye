"""Recompute the accepted V8 comparison offline and publish sanitized aggregates.

The frozen protocol defines the primary comparison. Everything under
`exploratory` was chosen after the review and cannot change that comparison.
No labels are admitted, and no window IDs, positions or timestamps are exported.
"""

import json
import math
import re
from collections import Counter as Counter
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import numpy as np

from agents import phase8d, phase8d_review
from agents import phase8d_sources as ds

d = phase8d
review = phase8d_review

Row = dict[str, Any]

PUBLIC = d.b.EVIDENCE / "phase8d_agreement.json"
MODES = d.s.MODES
NAMES = dict(baseline="detector", previous="phase_7_5", priority="phase_8c")
SPLIT = 20  # The reviewer ran one extra detection step on A01 to A20 only.
EXCEPTIONS = [
    "Automatic account email and anonymous directory exposure.",
    "Uneven initial CFAR coverage, applied only to A01-A20.",
    "Numerical-only second inspection pass.",
    "One denied Python command.",
    "Coordinator exposure to candidate coordinates during the post-review audit.",
    "Automatic session context could not be independently reconstructed in full.",
]
PEAK = re.compile(r"pk=\((\d+),(\d+)\)")


def gate_fraction(peaks: list[tuple[int, int]]) -> float:
    """Share of the support area within the matching radius of any queued peak."""
    y, x = np.mgrid[30:482, 30:482]
    near = np.zeros(x.shape, bool)
    for px, py in peaks:
        near |= (x - px) ** 2 + (y - py) ** 2 <= d.s.RADIUS**2
    return float(near.mean())


def strata(row: Row) -> list[str]:
    names = ["track" if row["target"] else "unverified_control"]
    if row["context"]["ice"]:
        names.append("ice_context")
    if row["shore_lower_bound_m"] < 4000:
        names.append("limited_shoreline_clearance")
    if row["context"]["ww3_hs_m"] is None:
        names.append("missing_wave_information")
    return names


def summary(items: list[Row]) -> Row:
    """Aggregate frozen counts. Rates of truth are deliberately unavailable."""
    c: Counter[str] = Counter()
    for item in items:
        c.update(item["counts"])
    total = c["baseline"]
    return dict(
        windows=len(items),
        queue={NAMES[m]: c[m] for m in MODES},
        deferred={NAMES[m]: c[m + "_deferred"] for m in MODES},
        workload_reduction={
            NAMES[m]: round(c[m + "_deferred"] / total, 4) if total else None
            for m in MODES
        },
        reviewed={k: c["reviewed/" + k] for k in sorted(d.s.blind.CLASSES)},
        matched={
            NAMES[m]: {k: c[f"{m}/{k}"] for k in sorted(d.s.blind.CLASSES)}
            for m in MODES
        },
        outside_support=c["outside_support"],
        promoted_in_8c=c["promoted"],
        changed_windows=c["changed_windows"],
        near_changed_peak=c["near_changed"],
        assigned_to_changed_peak=c["assigned_changed"],
        primary_gains=c["gains"],
        primary_losses=c["losses"],
        probable_losses=c["probable_losses"],
        artifact_delta=c["artifact_delta"],
        track={
            NAMES[m]: {k: c[f"{m}/{k}"] for k in ("unique", "ambiguous", "absent")}
            for m in MODES
        },
        track_losses=c["track_losses"],
        close_pairs=c["close_pairs"],
        close_pairs_both={NAMES[m]: c[m + "/both"] for m in MODES},
    )


def context(items: list[Row]) -> Row:
    return dict(
        by_acquisition=dict(sorted(Counter(i["group"] for i in items).items())),
        strata=dict(sorted(Counter(s for i in items for s in i["strata"]).items())),
        median_detector_candidates=float(
            np.median([i["counts"]["baseline"] for i in items])
        ),
    )


def half(items: list[Row]) -> Row:
    """Describe one half. Include every object, with support kept explicit."""
    objects = [o for i in items for o in i["all_objects"]]
    return dict(
        context=context(items),
        agreement=summary(items),
        windows_with_objects=sum(bool(i["all_objects"]) for i in items),
        objects_including_outside_support=len(objects),
        classes_including_outside_support=dict(
            sorted(Counter(o["classification"] for o in objects).items())
        ),
        confidence=dict(sorted(Counter(o["confidence"] for o in objects).items())),
        missed_primary={
            NAMES[m]: sum(
                i["counts"]["reviewed/" + k] - i["counts"][f"{m}/{k}"]
                for i in items
                for k in d.s.PRIMARY
            )
            for m in MODES
        },
        chance_matches={
            NAMES[m]: round(
                sum(
                    i["gate_fraction"][m]
                    * sum(o["in_support"] for o in i["all_objects"])
                    for i in items
                ),
                2,
            )
            for m in MODES
        },
    )


def listed(events: Iterable[Row]) -> dict[str, dict[str, Any]]:
    """Peak positions printed by the first detector step and by later screening."""
    found: dict[str, dict[Any, Any]]
    commands, found = {}, dict(cfar={}, later={})
    for event in events:
        message = event.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        for part in content if isinstance(content, list) else []:
            if part.get("type") == "tool_use" and part["name"] == "Bash":
                commands[part["id"]] = part["input"]["command"]
            code = commands.get(part.get("tool_use_id"), "")
            if part.get("type") != "tool_result" or "pk=(" not in code:
                continue
            body = part["content"]
            if not isinstance(body, str):
                body = "\n".join(p.get("text", "") for p in body)
            bucket, key = found["cfar" if "def cfar" in code else "later"], None
            for line in body.splitlines():
                if re.match(r"A\d\d ", line):
                    key = line[:3]
                for x, y in PEAK.findall(line):
                    bucket.setdefault(key, []).append((int(x), int(y)))
    return found


def cfar_trace(items: list[Row], found: dict[str, dict[str, Any]]) -> dict[str, int]:
    """Were first-half objects ones that only the extra step had listed?"""
    result: Counter[str] = Counter()
    for item in items[:SPLIT]:
        for obj in item["all_objects"]:
            near = {
                k: any(
                    math.dist(obj["center_xy"], pt) <= d.s.RADIUS
                    for pt in v.get(item["window"], [])
                )
                for k, v in found.items()
            }
            result[
                (
                    "both"
                    if all(near.values())
                    else (
                        "extra_step_only"
                        if near["cfar"]
                        else "shared_steps_only" if near["later"] else "neither"
                    )
                )
            ] += 1
    keys = ("both", "extra_step_only", "shared_steps_only", "neither")
    return {k: result[k] for k in keys}


def recompute(root: Path) -> tuple[list[Row], Row, Row]:
    """Score from frozen inputs and require exact agreement with the saved result."""
    expected = review.handoff(root)
    record = d.b.read(root / "operator" / "acceptance.json")
    review.require_acceptance(record, expected)
    saved = d.b.read(root / "agreement.json")
    d.b.require(
        saved["handoff"] == expected and saved["acceptance"] == d.b.digest(record),
        "Score does not follow the accepted handoff",
    )
    log = root / "operator" / review.NAME
    copy = root.parent.parent / d.b.read(log / "start.json")["copy"]
    returns = d.b.blind.load_review(copy, review.MANIFEST)
    totals: Counter[str]
    items, totals = [], Counter()
    for i, row in enumerate(d.b.read(root / "roster.json")["rows"], 1):
        key = f"A{i:02}"
        image = np.load(root / review.NAME / (key + ".npy"), allow_pickle=False)
        result = d.compare(image, returns[key], row["target"])
        old = saved["windows"][i - 1]
        new = json.loads(json.dumps(dict(window=key, group=row["group"], **result)))
        d.b.require(new == old, "Saved score was not reproduced")
        totals.update(result["counts"])
        queues = d.s.queues(d.c.guarded(d.phase76.rerank(image)))
        items.append(
            dict(
                window=key,
                group=row["group"],
                counts=result["counts"],
                strata=strata(row),
                all_objects=returns[key]["objects"],
                gate_fraction={m: gate_fraction(p) for m, p in queues.items()},
            )
        )
    d.b.require(len(items) == 40 and dict(totals) == saved["counts"], "Total drift")
    return items, expected, record


def publish(root: Path) -> str:
    items, pins, record = recompute(root)
    with (root / "operator" / review.NAME / "session.jsonl").open(
        encoding="utf-8"
    ) as f:
        found = listed(json.loads(line) for line in f if line.strip())
    halves = {
        f"{name}/{group}": half([i for i in part if group in ("all", i["group"])])
        for name, part in (("A01-A20", items[:SPLIT]), ("A21-A40", items[SPLIT:]))
        for group in ("all", *d.GROUPS)
    }
    sha = review.launcher.sha256_file
    report = dict(
        schema="phase8d.agreement.public.v1",
        integrity=dict(
            protocol=pins["protocol"],
            phase8c=d.GUARD,
            phase8b_protocol=d.c.SEAL,
            manifest=pins["manifest"],
            roster=pins["roster"],
            review=pins["review"],
            transcript=pins["transcript"],
            acceptance=sha(root / "operator" / "acceptance.json"),
            agreement=sha(root / "agreement.json"),
        ),
        isolation=dict(
            accepted_before_scoring=record["accepted"],
            exceptions=EXCEPTIONS,
            os_sandbox=False,
        ),
        decision="descriptive_only_retain_7.5",
        phase_8c_status="experimental",
        labels_admitted=0,
        verified_negatives=0,
        precision=None,
        recall=None,
        preregistered=dict(
            total=summary(items),
            by_acquisition={
                g: summary([i for i in items if i["group"] == g]) for g in d.GROUPS
            },
        ),
        exploratory=dict(
            label="Chosen after the review. Descriptive. No significance tests.",
            by_stratum={
                s: summary([i for i in items if s in i["strata"]])
                for s in sorted({s for i in items for s in i["strata"]})
            },
            gate_fraction={
                g: {
                    NAMES[m]: round(
                        float(
                            np.mean(
                                [
                                    i["gate_fraction"][m]
                                    for i in items
                                    if i["group"] == g
                                ]
                            )
                        ),
                        4,
                    )
                    for m in MODES
                }
                for g in d.GROUPS
            },
            halves=halves,
            first_half_objects_by_listing_step=cfar_trace(items, found),
        ),
    )
    data = json.dumps(report, sort_keys=True, indent=2) + "\n"
    if PUBLIC.exists():
        d.b.require(PUBLIC.read_text(encoding="utf-8") == data, "Public result drift")
        return "reproduced"
    with PUBLIC.open("x", encoding="utf-8", newline="\n") as f:
        f.write(data)
    return "created"


if __name__ == "__main__":
    print("Private score reproduced. Public evidence", publish(ds.storage()))
