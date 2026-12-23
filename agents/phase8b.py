"""Freeze or verify Phase 8B offline. Score only after all four independent handoffs."""

import argparse
import hashlib
import json
import re
from collections import Counter

import numpy
import scipy

from agents import hh_hv_blind_return as blind
from agents import phase8a as collection
from agents import phase8b_score as score
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

DOCS = REPO_ROOT / "docs"
EVIDENCE = DOCS / "evidence"
LOCK = EVIDENCE / "phase8b_preregistration.json"
BASE = "1cf756652f7596067b31ec867472033772910b7b"
SCORING_VERSIONS = {"numpy": "2.5.4", "scipy": "1.18.1"}
PACKS = tuple(f"V7-{n:02d}" for n in range(1, 5))
MODULES = (
    "phase8b",
    "phase8b_score",
    "phase8a",
    "phase8a_sources",
    "phase76_collect",
    "hh_hv_metrics",
    "hh_hv_blind_return",
    "hh_hv_blind_pack",
    "m184_validation",
    "azimuth_motion",
    "hh_hv_shoreline",
    "coastal_policy",
    "navigation_water",
    "navigation_timing",
    "infrastructure",
    "track_geometry",
    "public_navigation",
    "hh_hv_native",
    "artifacts",
    "public_cache",
)
HEX = re.compile("[0-9a-f]{64}")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def read(path):
    require(path.resolve() == path.absolute(), "Redirected metadata")
    return json.loads(
        read_metadata(path, limit=64 * 1024**2), object_pairs_hook=blind._unique
    )


def protocol():
    """Only committed public evidence and source text. Never touch the data mount."""
    receipt = read(EVIDENCE / "phase8a_collection.json")
    audit = read(EVIDENCE / "phase8a_pack_verification.json")
    hashes = receipt["pack_manifest_sha256"]
    require(
        receipt["status"] == "collected_sealed_unreviewed"
        and receipt["counts"]
        == dict(
            passes=20,
            vessels=7,
            voyages=13,
            windows=160,
            track=20,
            offshore_backgrounds=80,
            challenge=60,
            verified_empty=0,
            labels_admitted=0,
        ),
        "Unexpected sealed cohort",
    )
    require(
        collection.fingerprint() == receipt["ranking_fingerprint"], "Changed ranking"
    )
    require(
        audit["roster_sha256"] == receipt["roster_sha256"]
        and audit["images"] == 160
        and not audit["leak_findings"]
        and set(audit["packs"]) == set(PACKS)
        and len(set(hashes)) == 4,
        "Unverified pack cohort",
    )
    for name, h in zip(PACKS, hashes, strict=True):
        row = audit["packs"][name]
        require(
            row["manifest_sha256"] == h
            and HEX.fullmatch(h)
            and row["sha256_entries_verified"] == 81
            and not row["findings"],
            "Pack mismatch",
        )
    sources = ["docs/PHASE8B.md", *(f"agents/{module}.py" for module in MODULES)]
    return dict(
        schema="tritoneye.phase8b.preregistration.v1",
        numeric_versions=SCORING_VERSIONS,
        base_commit=BASE,
        phase8a_receipt_digest=digest(receipt),
        pack_audit_digest=digest(audit),
        roster=receipt["roster_sha256"],
        inventory=receipt["inventory_sha256"],
        private_index=receipt["private_index_sha256"],
        manifests=dict(zip(PACKS, hashes, strict=True)),
        ranking=receipt["ranking_fingerprint"],
        counts=receipt["counts"],
        source_sha256_lf={
            s: sha((REPO_ROOT / s).read_bytes().replace(b"\r\n", b"\n"))
            for s in sources
        },
        primary_classes=list(score.PRIMARY),
        match_pixels=score.RADIUS,
        track_metres=100,
        support_inclusive=[30, 481],
        min_discordant=score.MIN_DISCORDANT,
        min_nonzero_vessels=score.MIN_CLUSTERS,
        alpha=str(score.ALPHA),
        review_count=4,
        automatic_promotion=False,
        results_seen=False,
    )


def lock(create=False):
    expected = collection.p._json(protocol())
    if create:
        with LOCK.open("xb") as stream:
            stream.write(expected)
    require(
        read_metadata(LOCK).replace(b"\r\n", b"\n") == expected,
        "Protocol or frozen dependency changed",
    )
    return json.loads(expected), sha(expected)


def checked_reviews(run, returns, manifests, pins):
    """Require all four external returns, leaving the sealed packs read-only."""
    require(
        len(pins) == 4 and len(set(pins)) == 4 and all(HEX.fullmatch(x) for x in pins),
        "Expected four distinct external review hashes",
    )
    paths = [returns / name / "review.json" for name in PACKS]
    for path, pin in zip(paths, pins, strict=True):
        require(
            path.resolve() == path and sha(read_metadata(path)) == pin,
            "Unpinned return",
        )
    reviews = []
    for name, path, pin in zip(PACKS, paths, pins, strict=True):
        rows = blind.load_review(
            run / "packs" / name, manifests[name], review_path=path
        )
        ids = [f"A{i:02d}" for i in range(1, 41)]
        require(
            sorted(rows) == ids
            and all(
                r["review_sha256"] == pin and r["coverage"] == "full"
                for r in rows.values()
            ),
            "Incomplete review",
        )
        reviews.extend((name, key, rows[key]) for key in ids)
    return reviews


def inputs(root, plan):
    study = read(root / "validation" / "current.json")
    require(
        digest(study) == plan["roster"]
        and study["inventory"] == plan["inventory"]
        and study["ranking"] == plan["ranking"],
        "Changed roster",
    )
    run = root / "validation" / study["inventory"]
    mapping = read(run / "private.json")
    require(
        digest(mapping) == plan["private_index"] and len(mapping) == 160,
        "Changed private index",
    )
    entries = study["entries"]
    collection.verify_roster(entries)
    require(
        collection.counts(entries)
        == {k: plan["counts"][k] for k in ("passes", "vessels", "voyages")},
        "Cohort mismatch",
    )
    index = {
        f"{i:02d}-{j}": (g, w)
        for i, g in enumerate(entries, 1)
        for j, w in enumerate(g["windows"])
    }
    require(
        {m["token"] for m in mapping} == index.keys()
        and len({m["sha256"] for m in mapping}) == 160,
        "Missing or duplicate crop",
    )
    return run, mapping, index


def frozen_rows(run, m, group, window, review):
    require(
        m["group"] == group["acquisition_group"]
        and m["sha256"] == review["source_sha256"],
        "Cross-pack mapping mismatch",
    )
    saved = read(run / "predictions" / (m["token"] + ".json"))
    row = saved["row"]
    require(
        row["file_sha256"] == m["sha256"]
        and row["window"] == window["window"]
        and row["role"] == window["role"]
        and digest(saved["peaks"]) == m["predictions"],
        "Changed prediction or crop",
    )
    return saved["peaks"]


def annotation(root, g):
    key = "annotation/iw-hh.xml"
    archive = root / "archive"
    path = archive / g["acquisition_group"] / g["candidate"]["product_id"] / key
    require(
        path.resolve() == path and path.is_relative_to(archive), "Redirected annotation"
    )
    xml = read_metadata(path, limit=64 * 1024**2)
    require(sha(xml) == g["source_sha256"][key], "Changed track annotation")
    return xml


def evaluate(root, plan, seal, pins):
    run, mapping, index = inputs(root, plan)
    output = root.parent / "phase8b"
    reviews = checked_reviews(run, output / "returns", plan["manifests"], pins)
    windows = []
    for m, (name, key, review) in zip(mapping, reviews, strict=True):
        g, w = index[m["token"]]
        rows = frozen_rows(run, m, g, w, review)
        counts, objects = score.compare_window(rows, review)
        row = dict(
            pack=name,
            manifest=plan["manifests"][name],
            window=key,
            group=m["group"],
            vessel=g["vessel_group"].casefold(),
            voyage=g["voyage"].casefold(),
            role=w["role"],
            stratum=w["stratum"],
            counts=counts,
            objects=objects,
        )
        if w["role"] == "track":
            row["track"] = score.track_gate(g, w["window"], rows, annotation(root, g))
        windows.append(row)
    require(
        Counter(w["role"] for w in windows)
        == dict(track=20, background=80, challenge=60),
        "Missing cohort roles",
    )
    return dict(
        schema="tritoneye.phase8b.private.v1",
        protocol_sha256=seal,
        reviews=dict(zip(PACKS, pins, strict=True)),
        windows=windows,
        summary=score.summarize(windows),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("freeze", "verify", "score"))
    parser.add_argument(
        "--seal", help="Externally recorded LF-normalized protocol hash"
    )
    parser.add_argument(
        "--reviews", nargs=4, help="External return hashes in V7-01 to 04 order"
    )
    args = parser.parse_args()
    if args.action == "score" and not (args.seal and args.reviews):
        parser.error("Scoring requires the external seal and all four return hashes")
    plan, seal = lock(create=args.action == "freeze")
    if args.seal:
        require(args.seal == seal, "Wrong external protocol digest")
    if args.action == "score":
        require(
            dict(numpy=numpy.__version__, scipy=scipy.__version__)
            == plan["numeric_versions"],
            "Use the frozen Phase 8A numerical environment for scoring",
        )
        root = collection.src.storage()
        result = evaluate(root, plan, seal, args.reviews)
        require(lock()[1] == seal, "Protocol changed during scoring")
        path = root.parent / "phase8b" / seal / "agreement.json"
        collection.save(path, result)
        print("Private result SHA-256", sha(read_metadata(path, limit=128 * 1024**2)))
    else:
        print("Protocol SHA-256", seal)


if __name__ == "__main__":
    main()
