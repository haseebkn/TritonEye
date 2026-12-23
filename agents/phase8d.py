"""V8 preregistration and paired descriptive evaluation, independent of V7 returns."""

import math
from collections import Counter
from pathlib import Path

from agents import phase8b as b, phase8c as c, phase76
from agents.phase8b import score as s

LOCK = b.EVIDENCE / "phase8d_preregistration.json"
GROUPS = ("S1A_017803_01DD65", "S1B_006702_00BC9F")
GUARD = "5800c37002413c12caa90537742837ac76ddf1132dad680ec4c4eabb44e5d4d3"


def lock(create=False):
    _, old = b.lock()
    b.require(old == c.SEAL, "V7 dependencies changed")
    b.require(
        b.SCORING_VERSIONS
        == dict(numpy=b.numpy.__version__, scipy=b.scipy.__version__),
        "Numeric environment changed",
    )
    hashes = {}
    for name in (
        "phase8c",
        "phase8d",
        "phase8d_sources",
        "phase8a_context",
        "phase8a_amundsen",
        "phase8a_sources",
        "phase8a",
        "phase8b_score",
        "phase76",
        "phase75",
        "phase75_track",
    ):
        hashes[name] = b.sha(
            Path(__file__).with_name(name + ".py").read_bytes().replace(b"\r\n", b"\n")
        )
    b.require(hashes["phase8c"] == GUARD, "8C changed")
    plan = dict(
        schema="phase8d.arctic.pilot.v1",
        inherited=old,
        source_sha256_lf=hashes,
        groups=GROUPS,
        voyage="Amundsen-2017",
        windows_per_pass=20,
        sampling="One offset track and 19 disjoint grid controls per pass. No intensity selection. No replacement or reuse.",
        comparison="baseline detector, previous 7.5, priority 8C at equal budget",
        matching="All classes jointly one-to-one within 10 px, support 30..481, provisional probable + possible primary",
        tracks="Unique raw queue peak within 100 m of compensated forecast, no NL shore mask. No identity claims.",
        pairs="Both distinct matches required for reviewer vessel pairs within 20 px. Report separately from independently documented pairs.",
        safeguards="Report unique losses, missed second objects, probable losses and extra artifact matches.",
        review="One isolated first attempt, audit then explicit acceptance before scoring. No verified negatives.",
        decision="Descriptive only. One hull and one voyage. No promotion or significance test.",
        simulation="Separate seeded stress diagnostics only. Never pool synthetic targets with V8.",
    )
    raw = b.collection.p._json(plan)
    if create:
        with LOCK.open("xb") as f:
            f.write(raw)
    b.require(LOCK.read_bytes().replace(b"\r\n", b"\n") == raw, "V8 protocol drift")
    return b.sha(raw)


def diagnostic(rows, centers, target=None):
    """Count pair misses with one-to-one assignment, even for overlapping gates."""
    out = Counter()
    pairs = [
        (i, j)
        for j, pt in enumerate(centers)
        for i in range(j)
        if 0 < math.dist(centers[i], pt) <= 20
    ]
    out["close_pairs"] = len(pairs)
    for mode, peaks in s.queues(rows).items():
        links, _ = s.metrics._assignment(peaks, centers, radius=10)
        hits = set(links.values())
        out[mode + "/targets"] = len(hits)
        for i, j in pairs:
            n = int(i in hits) + int(j in hits)
            out[mode + ("/neither", "/one", "/both")[n]] += 1
        if target is not None:
            n = sum(math.dist(pt, target) <= 10 for pt in peaks)
            out[
                mode + ("/absent" if not n else "/unique" if n == 1 else "/ambiguous")
            ] = 1
    if target is not None:
        out["track_losses"] = int(out["previous/unique"] and not out["priority/unique"])
    return out


def compare(image, review, target):
    rows = c.guarded(phase76.rerank(image))
    counts, objects = s.compare_window(rows, review)
    centers = {
        o["object_id"]: o["center_xy"]
        for o in review["objects"]
        if o["in_support"] and o["classification"] in s.PRIMARY
    }
    stats = diagnostic(rows, [], target)
    members = [o for o in objects if o["id"] in centers]
    for j, obj in enumerate(members):
        for other in members[:j]:
            if 0 < math.dist(centers[obj["id"]], centers[other["id"]]) <= 20:
                stats["close_pairs"] += 1
                for m in s.MODES:
                    n = int(m in obj["matched"]) + int(m in other["matched"])
                    stats[m + ("/neither", "/one", "/both")[n]] += 1
    counts.update({k: v for k, v in stats.items() if not k.endswith("/targets")})
    return dict(counts=counts, objects=objects)


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser()
    parser.add_argument("--freeze", action="store_true")
    print(lock(parser.parse_args().freeze))
