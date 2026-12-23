"""Amplitude-blind MSM123 navigation preflight and guarded single-pass comparison."""

import argparse
import hashlib
import math
from datetime import timedelta
from itertools import pairwise

from agents import m184_motion as motion
from agents import mastertrack, mastertrack_source
from agents import phase75 as study
from agents import phase75_collect as collect
from agents.phase75 import hh, p

SITE = "MSM123"
GROUP = "S1A_051474_063678"


def selection(group=GROUP):
    archive = hh.archive
    inventory = archive._source("hh_inventory", "hh_inventory", archive.HH)
    (g,) = [
        r
        for r in inventory["groups"]
        if r["acquisition_group"] == group
        and r["voyage"] == SITE
        and not r["hold_reasons"]
    ]
    if group == GROUP and not collect.PREFIX.endswith(
        g["candidate"]["product_name"].removesuffix(".SAFE") + "/"
    ):
        raise ValueError("Unexpected product")
    return dict(
        candidate=g["candidate"],
        refined=g["refined"],
        ids=g["retained_variant_ids"],
        bands=list(hh._BANDS),
        radius_m=g["exposure"]["proposed_roi_radius_m"],
    )


def fixes(choice):
    path = mastertrack_source.ensure_archive(SITE, hh.ROOT / "high_rate")
    span = mastertrack.bracket(choice["candidate"])
    times = [span[0] + timedelta(seconds=i) for i in range(-10, len(span) + 10)]
    values = mastertrack.read_seconds(path, SITE, [times])
    if any(values[t]["flag"] != "1" for t in times):
        raise ValueError("Primary track incomplete")
    rows = [dict(time=motion.utc_string(t), **values[t]) for t in times]
    if any(
        motion.distance_m(a["lon"], a["lat"], b["lon"], b["lat"]) > 15
        for a, b in pairwise(rows)
    ):
        raise ValueError("Track discontinuity")
    return rows


def forecast(choice, rows, hashes, source=collect.SOURCE, *, track_sha256=None):
    roots, docs = zip(
        *(
            motion._document(
                (source / key).read_bytes(), band, choice["candidate"]
            )
            for key, band in zip(hashes, hh._BANDS, strict=True)
        ),
        strict=True,
    )
    doc, _, _ = hh.intake._locate(*docs, choice["candidate"])
    timing = motion._solve(choice["refined"], doc, rows)
    timing["track_sha256"] = track_sha256 or mastertrack_source.ARCHIVES[SITE].sha256
    cell = tuple(
        (int(doc["points"][i][0]), int(doc["points"][i][1])) for i in (5, 6, 9, 10)
    )
    first, second = (
        motion._orbit(root, motion._time(timing["estimated_utc"]), cell)
        for root in roots
    )
    if first != second:
        raise ValueError("Orbit disagreement")
    timing.update(orbit_sha256=p.digest(first), annotation_sha256=hashes)
    pred = motion.predict_cell(
        first, timing, doc, rows, cell=cell, direction="Descending"
    )
    return dict(
        timing=timing,
        prediction=pred,
        primary_radius_m=100,
        sensitivity_radii_m=[50, 150, 250],
    )


def run(verify=False):
    choice = selection()
    rows = fixes(choice)
    hashes = collect.stage()
    hit = choice["candidate"]
    center = hh._xy(hit["lon"], hit["lat"])
    distance = min(
        math.dist(center, hh._xy(*r["center_lon_lat"]))
        for r in p.collect.plan()["windows"]
    )
    if distance <= 40000 + hh._GUARD_M:
        raise ValueError("Near development storage")
    release = mastertrack_source.ARCHIVES[SITE]
    plan = dict(
        group=GROUP,
        doi=release.doi,
        track_sha256=release.sha256,
        fixes_sha256=p.digest(rows),
        primary_fixes=len(rows),
        development_distance_m_floor=math.floor(distance),
        ranking_sha256=hashlib.sha256(
            study.Path(study.__file__).read_text().encode()
        ).hexdigest(),
        prefix=collect.PREFIX,
        objects=collect.OBJECTS.splitlines(),
        primary_radius_m=100,
        labels_admitted=0,
    )
    hh._save(p.phase5.EVIDENCE / "phase75_track_plan.json", p._json(plan), verify)
    missing = [s.split()[0] for s in plan["objects"] if s.split()[0] not in hashes]
    if missing:
        print(dict(verified=hashes, missing=missing, decoded=0))
        return False
    protocol = forecast(
        choice,
        rows,
        {k: hashes[k] for k in ("annotation/iw-hh.xml", "annotation/iw-hv.xml")},
    )
    hh._save(study.OUT / "forecast.json", p._json(protocol), verify)
    receipt = dict(
        source_sha256=hashes,
        source_url=f"https://{hh.archive.HOST}/{collect.PREFIX}",
        source_bytes=sum(int(s.split()[1]) for s in plan["objects"]),
    )
    meta, image = hh.fresh._calibrated_crop(
        "ocean", collect.SOURCE, choice, receipt, hh.archive.HH
    )
    comparison = study.association(
        image,
        protocol,
        meta["window"],
        (collect.SOURCE / "annotation/iw-hh.xml").read_bytes(),
    )
    report = dict(
        group=GROUP,
        source_sha256=hashes,
        forecast_sha256=p.digest(protocol),
        sigma0_sha256=meta["sigma0_sha256"],
        calibration=meta["calibration"],
        comparison=comparison,
        labels_admitted=0,
        precision=None,
        recall=None,
    )
    hh._save(p.phase5.EVIDENCE / "phase75_track_result.json", p._json(report), verify)
    print(comparison)
    return True


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    raise SystemExit(0 if run(args.verify) else 2)
