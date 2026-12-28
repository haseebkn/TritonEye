"""Private, paired Phase 8E analysis. Call only after both reviews are accepted."""

import math
from collections import Counter, defaultdict
from fractions import Fraction
from typing import Any

import numpy as np

from agents import hh_hv_metrics as metrics
from agents import phase8b_score as scoring
from agents import phase8c, phase76

Row = dict[str, Any]
Point = tuple[int, int]
Counts = Counter[str]
LOW, HIGH = 30, 481
AREA = (HIGH - LOW + 1) ** 2
RADIUS = scoring.RADIUS
READERS = ("reader_1", "reader_2")
ENV = ("ice", "coast", "rough")
RULES: Row = {
    "queues": {"baseline": "detector", "previous": "7.5", "priority": "8C"},
    "matching": (
        "Closed 10 pixel gate, support 30..481. Maximize one-to-one cardinality "
        "then minimize distance. Match documented centers separately from each "
        "reader's all-class objects. Compare readers by position before class."
    ),
    "primary": (
        "Documented targets gained or lost by 8C against 7.5. Sum within pass, "
        "average target-bearing passes per primary hull. Count a pair's two "
        "members separately in the same cluster. Never pool reader observations."
    ),
    "minimum_discordant": 10,
    "minimum_nonzero_hulls": 5,
    "companion": (
        "Always report the second member. Only label a member weaker when "
        "separate pre-existing evidence specifies which one before inspection."
    ),
    "test": (
        "One-sided exact binomial sign test of nonzero hull means, null p=1/2. "
        "Sensitivity analysis assumes independent symmetric hull signs."
    ),
    "alpha": 0.05,
    "guards": (
        "Positive pooled net and mean after every hull omission. Preserve each "
        "7.5 pair-member match and unique first-target track peak within 10 px "
        "(no shoreline mask). Include pairs, weak targets and documented "
        "controls, with equal control workload. For each reader, no probable "
        "vessel loss or net extra artifact match. Replication only, no promotion."
    ),
    "chance": (
        "Per window and queue, count support lattice sites covered by the union "
        "of radius 10 discs. Multiply fraction by each in-support reference "
        "count and sum over windows, including ice separately. Uniform-location "
        "exposure before assignment competition. Also report each reader's "
        "objects separately. No false alarm inference."
    ),
}


def _covered(peaks: list[Point]) -> int:
    """Clip at support edges and count overlapping gate pixels only once."""
    radius = RADIUS
    y, x = np.ogrid[-radius : radius + 1, -radius : radius + 1]
    disc = x * x + y * y <= radius**2
    mask = np.zeros((512, 512), dtype=bool)
    for px, py in peaks:
        mask[py - radius : py + radius + 1, px - radius : px + radius + 1] |= disc
    return int(mask[LOW : HIGH + 1, LOW : HIGH + 1].sum())


def _interreader(objects: list[list[Row]]) -> Counts:
    a, b = objects
    links, contested = metrics._assignment(
        [o["center_xy"] for o in a], [o["center_xy"] for o in b], RADIUS
    )
    counts = Counts(
        pairs=len(links),
        contested=contested,
        reader_1_only=len(a) - len(links),
        reader_2_only=len(b) - len(links),
        exact_class=0,
        both_vessel=0,
    )
    for i, j in links.items():
        left, right = a[i]["classification"], b[j]["classification"]
        counts[f"classes/{left}/{right}"] += 1
        counts["exact_class"] += int(left == right)
        counts["both_vessel"] += int(
            left in scoring.PRIMARY and right in scoring.PRIMARY
        )
    return counts


def _agreement(counts: Counts) -> Row:
    n = counts["pairs"]
    total = 2 * n + counts["reader_1_only"] + counts["reader_2_only"]
    return dict(
        counts=dict(counts),
        spatial_dice=2 * n / total if total else None,
        class_agreement=counts["exact_class"] / n if n else None,
    )


def _check(case: Row) -> None:
    kind = case["kind"]
    points = case["targets"]
    if (
        len(points) != {"pair": 2, "weak": 1, "control": 0, "background": 0}.get(kind)
        or any(
            len(p) != 2
            or any(type(v) not in (float, int) or not LOW <= v <= HIGH for v in p)
            for p in points
        )
        or (kind == "pair" and not 0 < math.dist(*points) <= 2 * RADIUS)
        or any(type(case[key]) is not bool for key in ENV)
    ):
        raise ValueError("Invalid target geometry, kind or environmental context")
    if len(case["reviews"]) != 2 or any(r["id"] != case["id"] for r in case["reviews"]):
        raise ValueError("Two matching review windows required")
    image = case["image"]
    if image.shape != (2, 512, 512) or not np.isfinite(image).all():
        raise ValueError("Invalid radar image")


def _window(case: Row) -> Row:
    _check(case)
    rows = phase8c.guarded(phase76.rerank(case["image"]))
    queues = scoring.queues(rows)
    changed = set(queues["previous"]) ^ set(queues["priority"])
    targets = case["targets"]
    counts = Counts(
        windows=1,
        targets=len(targets),
        pairs=int(len(targets) == 2),
        swaps=len(changed) // 2,
        changed_windows=int(bool(changed)),
        near_changed=sum(
            any(math.dist(t, p) <= RADIUS for p in changed) for t in targets
        ),
    )
    hits: dict[str, set[int]] = {}
    track: dict[str, Point | None] = {}
    matches: dict[str, list[list[int] | None]] = {}
    readers: dict[str, Row] = {}
    reviewed: list[list[Row]] = []
    for name, review in zip(READERS, case["reviews"], strict=True):
        stats, objects = scoring.compare_window(rows, review)
        for obj in objects:
            obj["matched"] = {k: list(v) for k, v in obj["matched"].items()}
        readers[name] = dict(counts=dict(stats), objects=objects)
        obs = [o for o in review["objects"] if o["in_support"]]
        reviewed.append(obs)
        centers = [
            o["center_xy"] for o in obs if o["classification"] in scoring.PRIMARY
        ]
        links, _ = metrics._assignment(centers, targets, RADIUS)
        hits[name] = set(links.values())
        counts[name + "/documented"] = len(hits[name])
    for mode, peaks in queues.items():
        links, contested = metrics._assignment(peaks, targets, RADIUS)
        mapping = {j: list(peaks[i]) for i, j in links.items()}
        matches[mode] = [mapping.get(j) for j in range(len(targets))]
        hits[mode] = set(mapping)
        counts[mode] = len(peaks)
        counts[mode + "/contested"] = contested
        counts[mode + "/matched"] = len(mapping)
        counts[mode + "/missed"] = len(targets) - len(mapping)
        counts[mode + "/assigned_changed"] = sum(peaks[i] in changed for i in links)
        if len(targets) == 2:
            counts[mode + "/pair_" + ("neither", "one", "both")[len(mapping)]] += 1
            counts[mode + "/second_missed"] = int(1 not in mapping)
            if case.get("weaker_index") is not None:
                counts[mode + "/weaker_assessed"] = 1
                counts[mode + "/weaker_missed"] = int(
                    case["weaker_index"] not in mapping
                )
        if targets:
            near = [p for p in peaks if math.dist(p, targets[0]) <= RADIUS]
            track[mode] = near[0] if len(near) == 1 else None
            state = "unique" if len(near) == 1 else "ambiguous" if near else "absent"
            counts[f"{mode}/track_{state}"] += 1
        covered = _covered(peaks)
        counts[mode + "/covered"] = covered
        counts[mode + "/chance_targets"] = covered * len(targets)
        for name, observed in zip(READERS, reviewed, strict=True):
            counts[f"{mode}/chance_{name}"] = covered * len(observed)
    counts["missed_by_both_readers"] = len(targets) - len(
        hits[READERS[0]] | hits[READERS[1]]
    )
    counts["missed_by_all"] = len(targets) - len(set[int]().union(*hits.values()))
    counts["track_losses"] = int(
        track.get("previous") is not None and track["priority"] != track["previous"]
    )
    counts["gains"] = len(hits["priority"] - hits["previous"])
    counts["losses"] = len(hits["previous"] - hits["priority"])
    counts["pair_losses"] = counts["losses"] if len(targets) == 2 else 0
    return dict(
        id=case["id"],
        group=case["group"],
        kind=case["kind"],
        context={attr: case[attr] for attr in ENV},
        counts=dict(counts),
        matches=matches,
        readers=readers,
        interreader=_agreement(_interreader(reviewed)),
    )


def _summary(counts: Counts) -> Row:
    result: Row = dict(counts)
    for mode in scoring.MODES:
        for source in ("targets", *READERS):
            key = f"{mode}/chance_{source}"
            result[key] = counts[key] / AREA
        result[f"{mode}/mean_gate_fraction"] = counts[f"{mode}/covered"] / (
            counts["windows"] * AREA
        )
        result[f"{mode}/reduction"] = (
            1 - counts[mode] / counts["baseline"] if counts["baseline"] else None
        )
    return result


def _paired(
    passes: dict[str, Counts],
    membership: dict[str, tuple[str, str]],
    total: Counts,
    readers: dict[str, Counts],
    kinds: dict[str, Counts],
) -> Row:
    """Exact sign test over primary hulls, including ties in descriptive means."""
    nets: dict[str, list[int]] = defaultdict(list)
    for key, counts in passes.items():
        if counts["targets"]:
            hull, _ = membership[key]
            nets[hull].append(counts["gains"] - counts["losses"])
    effects = {hull: Fraction(sum(v), len(v)) for hull, v in nets.items()}
    n = sum(v != 0 for v in effects.values())
    positive = sum(v > 0 for v in effects.values())
    tail = Fraction(sum(math.comb(n, k) for k in range(positive, n + 1)), 2**n)
    discordant = total["gains"] + total["losses"]
    adequate = (
        discordant >= RULES["minimum_discordant"]
        and n >= RULES["minimum_nonzero_hulls"]
    )
    guards = dict(
        required_cases={"pair", "weak", "control"} <= kinds.keys(),
        equal_control_workload="control" in kinds
        and kinds["control"]["previous"] == kinds["control"]["priority"],
        positive_pooled=total["gains"] > total["losses"],
        stable_after_omission=bool(effects)
        and sum(effects.values()) > max(effects.values()),
        sign_test=tail <= Fraction(str(RULES["alpha"])),
        retain_pair_members=total["pair_losses"] == 0,
        preserve_tracks=total["track_losses"] == 0,
        retain_probable=all(c["probable_losses"] == 0 for c in readers.values()),
        no_extra_artifacts=all(c["artifact_delta"] <= 0 for c in readers.values()),
    )
    return dict(
        decision=(
            "inconclusive"
            if not adequate
            else (
                "eligible_for_independent_replication"
                if all(guards.values())
                else "retain_reference"
            )
        ),
        adequate=adequate,
        discordant=discordant,
        hull_means={key: float(v) for key, v in effects.items()},
        informative_hulls=n,
        positive_hulls=positive,
        one_sided_sign_p=float(tail) if n else None,
        guards=guards,
    )


def analyze(cases: list[Row]) -> Row:
    """Produce a private report from one sealed cohort and two validated returns."""
    if not cases or len({c["id"] for c in cases}) != len(cases):
        raise ValueError("Expected nonempty unique windows")
    total = Counts()
    agreement = Counts()
    readers = {key: Counts() for key in READERS}
    kinds: dict[str, Counts] = defaultdict(Counts)
    strata: dict[str, Counts] = defaultdict(Counts)
    passes: dict[str, Counts] = defaultdict(Counts)
    joint: dict[str, dict[str, Counts]] = defaultdict(lambda: defaultdict(Counts))
    membership: dict[str, tuple[str, str]] = {}
    windows = []
    for case in cases:
        key = case["group"]
        unit = case["vessel"], case["voyage"]
        if membership.setdefault(key, unit) != unit:
            raise ValueError("Inconsistent hull or voyage in acquisition")
        item = _window(case)
        windows.append(item)
        counts = item["counts"]
        total.update(counts)
        passes[key].update(counts)
        cell = "/".join(a if case[a] else "no_" + a for a in ENV)
        joint[key][cell].update(counts)
        kinds[case["kind"]].update(counts)
        for attr in ENV:
            strata[attr if case[attr] else "no_" + attr].update(counts)
        for name in READERS:
            readers[name].update(item["readers"][name]["counts"])
        agreement.update(item["interreader"]["counts"])
        item["counts"] = _summary(Counts(counts))
    return dict(
        schema="phase8e.paired.v1",
        total=_summary(total),
        by_kind={k: _summary(c) for k, c in kinds.items()},
        by_stratum={k: _summary(c) for k, c in strata.items()},
        by_pass={k: _summary(c) for k, c in passes.items()},
        context_by_pass={
            k: {cell: _summary(c) for cell, c in cells.items()}
            for k, cells in joint.items()
        },
        readers={k: dict(c) for k, c in readers.items()},
        interreader=_agreement(agreement),
        comparison=_paired(passes, membership, total, readers, kinds),
        windows=windows,
        labels_admitted=0,
        promoted=False,
    )
