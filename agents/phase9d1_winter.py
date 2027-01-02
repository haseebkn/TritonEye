"""Offline diagnostics for the original 115 winter companion peaks."""

from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path
from typing import Any

import numpy as np
from shapely import STRtree
from shapely.geometry import Point

from agents import phase8gb, phase9b, phase9b_windows, phase9d, phase75
from agents import phase9d1 as prior
from agents import phase9d1_extra as plan
from agents import phase9d1_extra_run as source
from agents import phase9d1_margin as margin
from agents import phase9d1_rule50 as rule
from agents import phase9d1_structure as study
from agents import phase9d1_structure_check as check
from agents.artifacts import digest
from agents.hh_hv_shoreline import locate
from agents.phase9d1_misses import Peak
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
Array = np.ndarray[Any, Any]
SOURCE = "ef9b2b81956f5e08b104b4eb51d1a491f4af92b10a19c36be2ef9a259f2b7d65"
PLAN = phase9b.EVIDENCE.parent / "PHASE9D1_WINTER_PLAN.md"
PRIVATE = plan.ROOT.parent / "phase9d1_winter" / "measurements.json"
PUBLIC = phase9b.EVIDENCE / "phase9d1_winter.json"
CONTEXT = (
    "background_hh",
    "background_hv",
    "fine_hh",
    "fine_hv",
    "coarse_hh",
    "coarse_hv",
    "spread_hh",
    "spread_hv",
    "correlation",
)
CORE = ("hh", "hv", "margin", "support", *study.NEW[:4])


def binding() -> Row:
    report = source.verify()
    if digest(report) != SOURCE:
        raise ValueError("Different source workload")
    return dict(
        source_sha256=SOURCE,
        rule50_sha256=digest(rule.verify()),
        protocol_sha256_lf=phase9b._hash(PLAN),
        measurement_sha256_lf=phase9b._hash(Path(__file__)),
        reference="phase75",
        development_only=True,
        thresholds_changed=False,
        independent_testing=False,
        new_acquisitions=0,
        labels_admitted=0,
    )


def context(patch: Array) -> dict[str, float]:
    """Measure both channels outside the guard, in linear power before conversion."""
    if patch.shape != (2, 61, 61) or not np.isfinite(patch).all() or (patch <= 0).any():
        raise ValueError("Invalid background patch")
    result = {}
    blocks = patch[:, 3:58, 3:58].reshape(2, 11, 5, 11, 5).mean((2, 4))[:, study.BLOCKS]
    for band, channel, means in zip(("hh", "hv"), patch, blocks, strict=True):
        bg, _, spread = study._background(channel)
        result["background_" + band] = float(bg)
        result["spread_" + band] = float(spread)
        result["fine_" + band] = study._halfwidth(channel[phase75.RING])
        result["coarse_" + band] = study._halfwidth(means)
    db = 10 * np.log10(blocks)
    if not (np.ptp(db, axis=1) > 0).all():
        raise ValueError("Undefined block correlation")
    result["correlation"] = float(np.corrcoef(db)[0, 1])
    return result


def water_grid(xml: bytes, row: Row, land: STRtree, power: Array, saved: Row) -> Row:
    left, top = row["window"][:2]
    mixed = land.query(phase8gb._grid_polygon(xml, row["window"], 30)).size > 0
    cells = []
    for y in check.GRID:
        for x in check.GRID:
            if (
                mixed
                and land.query(
                    Point(locate(xml, top + y, left + x)), predicate="within"
                ).size
            ):
                continue
            cells.append(context(power[:, y - 30 : y + 31, x - 30 : x + 31]))
    smooth = sum(rule.smooth(p["fine_hh"]) for p in cells)
    if not cells or (len(cells), smooth) != (
        saved["water_points"],
        saved["smooth_points"],
    ):
        raise ValueError("Different water grid")
    return dict(
        points=len(cells),
        smooth=smooth,
        median={k: float(np.median([p[k] for p in cells])) for k in CONTEXT},
    )


def window(parent: plan.Parent, row: Row, saved: Row, land: STRtree) -> Row:
    if row["group"] != plan.WINTER:
        raise ValueError("Winter development inputs only")
    image = source.decode(parent, row)
    ranked = phase9b_windows.rank(image)
    if (
        hashlib.sha256(image.tobytes()).hexdigest() != saved["sigma_sha256"]
        or digest(ranked) != saved["ranking_sha256"]
    ):
        raise ValueError("Winter radar replay differs")
    power = 10 ** (image.astype(float) / 10)
    grid = water_grid(parent.xml, row, land, power, saved)
    points = []
    for (a, b), (xy, original), old in zip(
        prior.priority(ranked), margin.ranked_peaks(ranked), saved["peaks"], strict=True
    ):
        x, y = xy
        peak = Peak(
            math.inf,
            a["reason"],
            a["hh_contrast_3_db"],
            b["contrast_3_db"],
            b["support"],
            b["sector_spread_db"],
            b["hv_margin_db"],
            b["hv_background_db"],
        )
        base = margin.GRID[2].keep(original)
        fine = rule.texture(power[0], x, y)
        added = rule.keep(peak, fine) and not base
        if (
            xy != tuple(a["xy"])
            or base != old["baseline"]
            or added != old["added"]
            or fine != old["fine"]
            or peak.trigger != old["reason"]
        ):
            raise ValueError("Changed winter peak")
        if old["surface"] == "land":
            continue
        patch = power[:, y - 30 : y + 31, x - 30 : x + 31]
        local = context(patch)
        if (
            fine != local["fine_hh"]
            or peak.background != local["background_hv"]
            or peak.spread != local["spread_hv"]
        ):
            raise ValueError("Background calculation differs")
        for band, channel in zip(("hh", "hv"), patch, strict=True):
            concentration, prominence, f, c = study.structure(channel)
            if f != local["fine_" + band] or not math.isclose(
                c, local["coarse_" + band], abs_tol=1e-12
            ):
                raise ValueError("Texture calculation differs")
            local["concentration_" + band] = concentration
            local["prominence_" + band] = prominence
        points.append(
            dict(
                xy=list(xy),
                reason=peak.trigger,
                baseline=base,
                added=added,
                near=old["surface"] == "near",
                hh=peak.hh,
                hv=peak.hv,
                support=peak.support,
                margin=peak.margin,
                **local,
            )
        )
    return dict(
        block=row["block"],
        zone=row["zone"],
        area=row["core_m2"] / 1e6,
        grid=grid,
        peaks=points,
    )


def measure() -> Row:
    identity = binding()
    report = source.verify()
    pool, land, _, private = source.prepare()
    trace: list[Row] = json.loads(read_metadata(source.TRACE, 64 * 1024**2))
    if (
        not isinstance(trace, list)
        or digest(trace) != report["measurements_sha256"]
        or private != phase9d._load(plan.PRIVATE)
        or digest(private) != source.frozen()["roster_sha256"]
    ):
        raise ValueError("Changed workload inputs")
    rows = []
    for row, saved in zip(private["rows"], trace, strict=True):
        if row["group"] == plan.WINTER:
            rows.append(window(pool[row["parent"]], row, saved, land))
            if len(rows) % 5 == 0:
                print("Reproduced", len(rows), "winter windows", flush=True)
    return dict(binding=identity, windows=rows)


def record() -> None:
    if PRIVATE.exists():
        raise ValueError("Winter measurements already recorded")
    data = measure()
    publish_once(PRIVATE, _json(data))
    print("Measured", len(data["windows"]), "winter windows")
    print("Measurement SHA-256", digest(data))


if __name__ == "__main__":
    record()
