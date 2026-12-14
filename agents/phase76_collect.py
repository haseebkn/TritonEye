"""Pre-register separate MSM123 passes and generate a prediction-free V6 pack.

Pack design v2 was fixed before any V6 amplitude was decoded:

- forecasts for every pass are frozen before either crop is read;
- each crop origin moves by a private whole-pixel offset so that the
  track-selected position is not at the image centre;
- the anonymous arrays must differ from every earlier review input.

The two passes share one research vessel and voyage. They are not
independent samples. A proximity match cannot establish vessel identity.
"""

import argparse
import hashlib
import io
import json
import math
import secrets
from collections import Counter
from pathlib import Path

import numpy as np

from agents import m184_validation as association
from agents import phase75_track as track
from agents import phase76 as ranking

hh = track.hh
p = track.p
ROOT = hh.ROOT / "phase76"
GROUPS = ("S1A_051430_0634F0", "S1A_051576_0639F9")
DESIGN = "tritoneye.phase76.v6_pack.v2"
OFFSET_PX = (60, 150)
MODES = ("baseline", "previous", "priority")
_PRIOR_FIELDS = ("prior_input_hashes", "prior_inputs_sha256")


def center(choice):
    hit = choice["candidate"]
    return hh._xy(hit["lon"], hit["lat"])


def plan():
    priors = [hh._xy(*r["center_lon_lat"]) for r in p.collect.plan()["windows"]]
    priors.append(center(track.selection()))
    choices = {k: track.selection(k) for k in GROUPS}
    rows = {}
    for key, choice in choices.items():
        fixes = track.fixes(choice)
        other = [center(v) for k, v in choices.items() if k != key]
        distance = min(math.dist(center(choice), q) for q in priors + other)
        if distance <= 40000 + hh._GUARD_M:
            raise ValueError("Insufficient geographic separation")
        rows[key] = dict(
            prefix=hh.archive._prefix(choice["candidate"]["product_name"], "DH"),
            primary_fixes=len(fixes),
            fixes_sha256=p.digest(fixes),
            nearest_center_m_floor=math.floor(distance),
        )
    return dict(
        groups=rows,
        doi=track.mastertrack_source.ARCHIVES[track.SITE].doi,
        rank_sha256=_source_sha256(ranking),
        labels_admitted=0,
    )


def _source_sha256(module):
    return hashlib.sha256(Path(module.__file__).read_text().encode()).hexdigest()


def _npy(image):
    buffer = io.BytesIO()
    np.save(buffer, np.ascontiguousarray(image, dtype="<f4"), allow_pickle=False)
    return hashlib.sha256(buffer.getvalue()).hexdigest()


def prior_inputs(folder, records=None):
    """Hashes of every earlier anonymous array and development crop."""
    seen = set()
    for manifest in sorted(folder.parent.glob("SAR-Blind-V*/manifest.json")):
        if manifest.parent.resolve() == folder.resolve():
            continue
        body = json.loads(hh.read_metadata(manifest))
        seen.update(v for k, v in body["sha256"].items() if k.endswith(".npy"))
    for row, _ in p.records() if records is None else records:
        seen.update((row["file_sha256"], row["sigma0_sha256"]))
    return seen


def _offset():
    low, high = OFFSET_PX
    while True:
        dx, dy = (secrets.randbelow(2 * high + 1) - high for _ in range(2))
        if max(abs(dx), abs(dy)) >= low:
            return [dx, dy]


def valid_offsets(offsets, groups):
    low, high = OFFSET_PX
    return offsets.keys() == set(groups) and all(
        isinstance(v, list)
        and len(v) == 2
        and all(type(c) is int and abs(c) <= high for c in v)
        and max(map(abs, v)) >= low
        for v in offsets.values()
    )


def design(study, folder):
    """Commit to private crop offsets and frozen ranking code before decoding."""
    path = ROOT / "offsets.json"
    if not path.exists():
        hh._save(path, p._json({k: _offset() for k in study["groups"]}), False)
    offsets = json.loads(hh.read_metadata(path))
    if not valid_offsets(offsets, study["groups"]):
        raise ValueError("Invalid private crop offsets")
    priors = sorted(prior_inputs(folder))
    record = dict(
        schema=DESIGN,
        plan_sha256=p.digest(study),
        offsets_sha256=p.digest(offsets),
        offset_policy=dict(
            units="native pixels",
            per_axis_max=OFFSET_PX[1],
            chebyshev_min=OFFSET_PX[0],
            source="secrets.randbelow, drawn before any V6 amplitude was decoded",
        ),
        ranking_sha256={
            "agents/phase75.py": _source_sha256(ranking.old),
            "agents/phase76.py": _source_sha256(ranking),
        },
        prior_input_hashes=len(priors),
        prior_inputs_sha256=p.digest(priors),
        shared_vessel_and_voyage=True,
        labels_admitted=0,
    )
    public = ranking.EVIDENCE / "phase76_pack_plan.json"
    if public.exists():
        stored = json.loads(hh.read_metadata(public))
        fixed = {k: v for k, v in record.items() if k not in _PRIOR_FIELDS}
        if {k: v for k, v in stored.items() if k not in _PRIOR_FIELDS} != fixed:
            raise ValueError("Pack design changed")
    else:
        hh._save(public, p._json(record), False)
    if record["ranking_sha256"]["agents/phase76.py"] != study["rank_sha256"]:
        raise ValueError("Ranking changed after the plan")
    return offsets, set(priors)


def fetch(key, row, live):
    """Verify listing, sizes, MD5 and track, then freeze the forecast."""
    root = ROOT / key
    prefix = row["prefix"]
    cache = root / "listing.json"
    if live and not cache.exists():
        hh._save(cache, p._json(hh.archive._live(prefix)), False)
    listing = json.loads(hh.read_metadata(cache))
    hh.archive._validate(prefix, listing)
    hashes = {}
    for name, (size, etag) in sorted(listing.items()):
        if len(etag) != 32:
            raise ValueError("Single-part object integrity required")
        item = hh.intake.Measurement(name, size, etag)
        if live and not (root / name).exists():
            hh.intake._stage(root, prefix, item, None)
        hashes[name] = hh.intake._local(root / name, item)
    choice = track.selection(key)
    fixes = track.fixes(choice)
    if p.digest(fixes) != row["fixes_sha256"]:
        raise ValueError("Changed track")
    protocol = track.forecast(
        choice,
        fixes,
        {k: hashes[k] for k in ("annotation/iw-hh.xml", "annotation/iw-hv.xml")},
        root,
    )
    hh._save(root / "forecast.json", p._json(protocol), False)
    receipt = dict(
        source_sha256=hashes,
        source_url=f"https://{hh.archive.HOST}/{prefix}",
        source_bytes=sum(s for s, _ in listing.values()),
    )
    return choice, receipt, protocol


def crop(key, fetched, offset):
    choice, receipt, protocol = fetched
    meta, image = hh.fresh._calibrated_crop(
        "ocean", ROOT / key, choice, receipt, hh.archive.HH, offset=tuple(offset)
    )
    meta["center_source"] = "MSM123 navigation midpoint"
    return dict(
        group=key, meta=meta, forecast=protocol, rows=ranking.rerank(image)
    ), image


def build(folder, study, live):
    offsets, priors = design(study, folder)
    # Every forecast is on disk before the first amplitude is decoded.
    fetched = {k: fetch(k, row, live) for k, row in study["groups"].items()}
    pairs = [crop(k, fetched[k], offsets[k]) for k in study["groups"]]
    pairs.sort(key=lambda pair: pair[0]["meta"]["sigma0_sha256"])
    if len({r["meta"]["sigma0_sha256"] for r, _ in pairs}) != len(GROUPS):
        raise ValueError("Repeated imagery")
    for r, image in pairs:
        if {_npy(image), r["meta"]["sigma0_sha256"]} & priors:
            raise ValueError("Previously exposed imagery")
    private = {f"A{i:02d}": r for i, (r, _) in enumerate(pairs, 1)}
    hh._save(ROOT / "private.json", p._json(private), False)
    seal = p.phase6.pack.build(
        {k: image for k, (_, image) in zip(private, pairs, strict=True)}, folder
    )
    receipt = dict(
        manifest=seal,
        private_sha256=p.digest(private),
        plan_sha256=p.digest(study),
        pack_plan_sha256=hashlib.sha256(
            hh.read_metadata(ranking.EVIDENCE / "phase76_pack_plan.json")
        ).hexdigest(),
        windows=len(private),
        shared_vessel_and_voyage=True,
        labels_admitted=0,
    )
    hh._save(ranking.EVIDENCE / "phase76_blind.json", p._json(receipt), False)
    print(receipt)


def check(folder, returned=False):
    seal = json.loads(hh.read_metadata(ranking.EVIDENCE / "phase76_blind.json"))
    p.phase5._checked(ranking.EVIDENCE / "phase76_plan.json", seal["plan_sha256"])
    if "pack_plan_sha256" in seal and (
        hashlib.sha256(
            hh.read_metadata(ranking.EVIDENCE / "phase76_pack_plan.json")
        ).hexdigest()
        != seal["pack_plan_sha256"]
    ):
        raise ValueError("Changed pack design")
    private = p.phase5._checked(ROOT / "private.json", seal["private_sha256"])
    if not returned and (folder / "review.json").exists():
        raise ValueError("Review already exists")
    output = folder / "review.json" if returned else ROOT / "unused"
    sources = ranking.old.v4.blind._inputs(folder, seal["manifest"], output)
    if sources.keys() != private.keys() or len(sources) != len(GROUPS):
        raise ValueError("Unexpected V6 inventory")
    if hh.read_metadata(folder / "REVIEW.md") != p.phase6.pack.REVIEW.encode():
        raise ValueError("Changed review instructions")
    return seal, private


def queue(rows, mode):
    if mode not in MODES:
        raise ValueError("Unknown review queue")
    return [
        tuple(r["xy"])
        for r in rows
        if mode == "baseline"
        or (r["reason"] != "defer" if mode == "previous" else r["priority"])
    ]


def proximity(record, mode):
    """Original 100 m association rule with public shoreline screening."""
    window = record["meta"]["window"]
    xml = hh.read_metadata(ROOT / record["group"] / "annotation/iw-hh.xml")
    points = queue(record["rows"], mode)
    water = hh.shore.screen_points(
        [hh.shore.locate(xml, window[1] + y, window[0] + x) for x, y in points]
    )
    peaks = [
        dict(peak_pixel_xy=list(pt), shoreline=s)
        for pt, s in zip(points, water, strict=True)
    ]
    return association.evaluate(record["forecast"], window, peaks)


def target(record):
    """Motion-compensated predicted position in crop pixels."""
    timing = record["forecast"]["timing"]
    pred = record["forecast"]["prediction"]
    (model,) = [
        m
        for m in pred["models"]
        if m["velocity_half_window_s"] == pred["primary_half_window_s"]
    ]
    x, y, _, _ = record["meta"]["window"]
    return timing["pixel"] - x, timing["line"] - y + model["shift_rows"]


def agreement(review, private, digest, manifest, track_fn=None):
    """One-to-one 10-pixel matching across all provisional classes and queues."""
    track_fn = track_fn or proximity
    points = {m: {k: queue(r["rows"], m) for k, r in private.items()} for m in MODES}
    totals = {m: Counter() for m in MODES}
    status = {}
    classes = {}
    tracks = {}
    for key, w in review.items():
        objects = [o for o in w["objects"] if o["in_support"]]
        for o in objects:
            classes[o["object_id"]] = o["classification"]
        for m in MODES:
            totals[m].update(
                ranking.old.v4.compare_all({m: points[m][key]}, w["objects"], m)
            )
            pairs, _ = ranking.old.v4.metrics._assignment(
                points[m][key], [o["center_xy"] for o in objects]
            )
            for i, j in pairs.items():
                status.setdefault(objects[j]["object_id"], {})[m] = list(
                    points[m][key][i]
                )
        tx, ty = target(private[key])
        near = sorted(
            (math.dist(o["center_xy"], (tx, ty)) * 10, o["object_id"])
            for o in w["objects"]
        )
        tracks[key] = dict(
            {m: track_fn(private[key], m) for m in MODES},
            nearest_review_objects=[
                dict(
                    object_id=i,
                    classification=next(
                        o["classification"] for o in w["objects"] if o["object_id"] == i
                    ),
                    distance_m=round(d, 1),
                )
                for d, i in near[:3]
            ],
        )
    baseline = sum(map(len, points["baseline"].values()))
    sizes = {m: sum(map(len, points[m].values())) for m in MODES}
    return dict(
        review_sha256=digest,
        manifest_sha256=manifest,
        shared_vessel_and_voyage=True,
        vessel_pairing={m: p.phase6.compare(review, points[m]) for m in MODES},
        all_classes={m: dict(totals[m]) for m in MODES},
        workload={
            m: dict(
                candidates=sizes[m],
                deferred=baseline - sizes[m],
                reduction=round(1 - sizes[m] / baseline, 4) if baseline else None,
            )
            for m in MODES
        },
        objects={
            k: dict(classification=classes[k], matched_peak=status.get(k, {}))
            for k in sorted(classes)
        },
        changes={
            f"{a}_not_{b}": sorted(
                k for k, v in status.items() if a in v and b not in v
            )
            for a, b in (
                ("baseline", "previous"),
                ("baseline", "priority"),
                ("previous", "priority"),
                ("priority", "previous"),
            )
        },
        track=tracks,
        labels_admitted=0,
        precision=None,
        recall=None,
    )


def compare(folder, digest):
    seal, private = check(folder, returned=True)
    review = ranking.old.v4.blind.load_review(folder, seal["manifest"])
    if any(w["review_sha256"] != digest for w in review.values()):
        raise ValueError("Unexpected V6 review")
    result = agreement(review, private, digest, seal["manifest"])
    hh._save(ranking.EVIDENCE / "phase76_agreement.json", p._json(result), False)
    print(json.dumps({k: result[k] for k in ("all_classes", "workload", "changes")}))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action",
        choices=("plan", "design", "download", "offline", "compare", "check"),
    )
    parser.add_argument(
        "--folder", type=Path, default=Path("D:/workspace/SAR-Blind-V6")
    )
    parser.add_argument("--sha256")
    args = parser.parse_args()
    if args.action == "check":
        check(args.folder)
        print("pack verified")
    elif args.action == "compare":
        if not args.sha256:
            parser.error("--sha256 is required for compare")
        compare(args.folder, args.sha256)
    else:
        study = plan()
        hh._save(ranking.EVIDENCE / "phase76_plan.json", p._json(study), False)
        print(study)
        if args.action == "design":
            design(study, args.folder)
        elif args.action != "plan":
            build(args.folder, study, args.action == "download")
