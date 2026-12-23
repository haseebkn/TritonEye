"""Exploratory V7 replay only. No changes to frozen candidates or production."""

import json
import math
from collections import Counter
from pathlib import Path

from agents import phase8b as b
from agents import phase8b_score as scoring

SEAL = "3f41971a6f3c91b7a3432bffa41bca24748bc74d252986ea6416b33d366900a6"
RESULT = "c1b3d09a3c83cd4ba8bf311618befb80b6c90cafe3253868d09e6f881ca066dd"
ACCEPT = "58e0f7d2959daa09a0ec567cd11fd42794e1f1d0c77a465a7e96505f4a7e7290"
GUARD = 2 * scoring.RADIUS
MIN_JOINT = 2.0


def guarded(rows):
    """Use only frozen radar features. Start at 7.5 and limit local crowding."""
    scoring.queues(rows)
    anchors = [r["xy"] for r in rows if r["reason"] not in scoring.POOL]
    old = sorted(
        (r for r in rows if r["reason"] == "supported_hv"),
        key=lambda r: (r["score"], r["xy"]),
    )
    pool = []
    for r in rows:
        if r["reason"] not in scoring.POOL:
            continue
        if not math.isfinite(r["score"]):
            raise ValueError("Invalid score")
        if r["reason"] == "defer":
            scales = r["scales"]
            if [s["size"] for s in scales] != [1, 3, 5] or not all(
                math.isfinite(s["joint"]) for s in scales
            ):
                raise ValueError("Invalid joint evidence")
            if sum(s["joint"] >= MIN_JOINT for s in scales) >= 2:
                pool.append(r)
    keep = {tuple(r["xy"]) for r in rows if r["reason"] != "defer"}
    for r in sorted(pool, key=lambda r: (-r["score"], r["xy"])):
        if not old or r["score"] <= old[0]["score"]:
            break
        if any(math.dist(r["xy"], pt) <= GUARD for pt in anchors):
            continue
        keep.remove(tuple(old.pop(0)["xy"]))
        keep.add(tuple(r["xy"]))
        anchors.append(r["xy"])
    out = [dict(r, priority=tuple(r["xy"]) in keep) for r in rows]
    scoring.queues(out)
    return out


def diagnose(old, group, window, rows, candidate):
    """Describe promoted peaks near a previously unique forecast match."""
    track = old.get("track")
    if not track or not track["previous"]["unique"] or track["priority"]["unique"]:
        return []
    anchor = track["previous"]["unique"]
    target = scoring.previous.target(dict(meta=window, forecast=group["forecast"]))
    return [
        dict(
            xy=r["xy"],
            anchor=anchor,
            anchor_distance_px=math.dist(anchor, r["xy"]),
            forecast_distance_m=10 * math.dist(target, r["xy"]),
            score=r["score"],
            margin_db=r["hv_margin_db"],
            retained=new["priority"],
        )
        for r, new in zip(rows, candidate, strict=True)
        if r["reason"] == "defer" and r["priority"] and math.dist(target, r["xy"]) <= 10
    ]


def replay(root):
    plan, seal = b.lock()
    b.require(seal == SEAL, "Protocol drift")
    folder = root.parent / "phase8b"
    raw = b.read_metadata(folder / seal / "agreement.json", limit=128 * 1024**2)
    b.require(b.sha(raw) == RESULT, "Agreement drift")
    acceptance = folder / "operator" / "retrospective_acceptance_V7-01.json"
    b.require(b.sha(b.read_metadata(acceptance)) == ACCEPT, "Acceptance drift")
    original = json.loads(raw)
    run, mapping, index = b.inputs(root, plan)
    reviews = b.checked_reviews(
        run,
        folder / "returns",
        plan["manifests"],
        [original["reviews"][k] for k in b.PACKS],
    )
    result = []
    for old, m, (name, key, review) in zip(
        original["windows"], mapping, reviews, strict=True
    ):
        g, w = index[m["token"]]
        b.require(
            (name, key, m["group"]) == (old["pack"], old["window"], old["group"]),
            "Mismatched window",
        )
        rows = b.frozen_rows(run, m, g, w, review)
        candidate = guarded(rows)
        counts, objects = scoring.compare_window(candidate, review)
        row = dict(
            old,
            counts=counts,
            objects=objects,
            investigated=diagnose(old, g, w, rows, candidate),
            selected=scoring.queues(candidate)["priority"],
        )
        if w["role"] == "track":
            row["track"] = scoring.track_gate(
                g, w["window"], candidate, b.annotation(root, g)
            )
            for k in ("baseline", "previous"):
                b.require(
                    b.digest(row["track"][k]) == b.digest(old["track"][k]),
                    "Track reference drift",
                )
        for k in ("baseline", "previous"):
            b.require(
                counts[k] == old["counts"][k]
                and [(o["id"], list(o["matched"].get(k, []))) for o in objects]
                == [(o["id"], o["matched"].get(k, [])) for o in old["objects"]],
                "Match reference drift",
            )
        result.append(row)
    summary = scoring.summarize(result)
    return dict(
        schema="tritoneye.phase8c.development.v1",
        source=RESULT,
        seal=seal,
        acceptance=ACCEPT,
        code=b.sha(Path(__file__).read_bytes().replace(b"\r\n", b"\n")),
        development_only=True,
        priority="8C experimental",
        summary=summary,
        windows=result,
    )


def main():
    root = b.collection.src.storage()
    data = replay(root)
    dest = root.parent / "phase8c" / data["code"] / "development.json"
    b.collection.save(dest, data)
    print("Result", dest, b.sha(b.read_metadata(dest, limit=128 * 1024**2)))
    t = data["summary"]["total"]
    print(
        {
            k: v
            for k, v in t.items()
            if "/" not in k or k.startswith(("priority/", "track/priority/"))
        }
    )
    print(
        "Changed by role",
        {k: v["promoted"] for k, v in data["summary"]["by_role"].items()},
    )
    print(
        "Changed passes",
        sum(bool(x["counts"]["promoted"]) for x in data["summary"]["by_pass"].values()),
    )
    print(
        "Original ambiguities",
        [w["investigated"] for w in data["windows"] if w["investigated"]],
    )
    print(
        "Transitions",
        Counter(
            (w["track"]["previous"]["decision"], w["track"]["priority"]["decision"])
            for w in data["windows"]
            if "track" in w
        ),
    )
    print(
        "Changed matches",
        [
            (w["pack"], w["window"], o["classification"])
            for w in data["windows"]
            for o in w["objects"]
            if ("priority" in o["matched"]) != ("previous" in o["matched"])
        ],
    )


if __name__ == "__main__":
    main()
