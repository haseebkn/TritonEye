"""Independent navigation and supplemental AIS cohorts, selected without radar."""

from __future__ import annotations

import json
from collections import Counter
from typing import Any

from shapely.geometry import shape

from agents import (
    phase8e_cohort,
    phase8f,
    phase8f_shore,
    phase8gc_archive,
    phase9b_acquire,
    phase9b_inventory,
    phase9b_test,
)
from agents import phase8f_sources as src
from agents import phase8gb_screen as screen
from agents import phase9c_ais as ais
from agents import phase9c_sources as inputs
from agents.artifacts import digest
from agents.phase8e_screen import _orbit
from agents.public_navigation import AREA
from agents.track_geometry import boundary_distance_m, distance_m

Row = dict[str, Any]


def pool() -> tuple[list[Row], Row]:
    survey = phase8f.load(src.ROOT / "survey.json")
    original = phase8f.load(phase8f.SEAL)["cohort"]
    if phase8f.commitment(survey) != original:
        raise ValueError("Changed earlier survey")
    rows = [
        dict(r, source_kind="reserve")
        for r in survey
        if r["status"] == "eligible" and not r["selected"]
    ]
    arctic = {}
    for year in inputs.YEARS:
        group, audit = inputs.canadian(year, online=False)
        arctic[str(year)] = audit
        rows.extend(
            dict(r, source_kind="canada", ship="Amundsen", voyage=str(year))
            for r in group
        )
    tracks, us = ais.leads()
    rows.extend(dict(r, source_kind="ais") for r in tracks)
    for r in rows:
        hit = r["candidate"]
        r["orbit"] = _orbit(hit["acquisition_group"])
        r["token"] = digest(["phase9c.v1", hit["product_id"], r["ship"]])
    return rows, dict(survey_sha256=original["survey_sha256"], canada=arctic, ais=us)


def cohort() -> tuple[list[Row], Row]:
    rows, sources = pool()
    old = phase9b_acquire.roster()
    prior = phase9b_test.verify()
    if (
        digest(prior)
        != "c274058a70806758b7ac68bb0771540995d30c62441c84e04d70b33ffff336f2"
    ):
        raise ValueError("Changed Phase 9B exposure")
    guards, protection = screen._guards(
        shape(json.loads(AREA.read_bytes())["features"][0]["geometry"])
    )
    guards.orbits.update(r["orbit"] for r in old["entries"])
    winter = phase8gc_archive._selection()
    guards.orbits.update(_orbit(r["group"]) for r in winter)
    anchors = phase8e_cohort._prior(src.ROOT)
    anchors.extend(r["centre_lon_lat"] for r in old["entries"])
    anchors.extend(r["center_lon_lat"] for r in winter)
    anchors.extend(list(point) for point in phase9b_inventory._development())
    _, examined = phase8f.frozen(src.ROOT)
    sites = [(t["lon"], t["lat"]) for t in (r["forecast"]["timing"] for r in examined)]
    rejects: dict[str, str] = {}
    available = []
    for r in rows:
        hit = r["candidate"]
        rec = hit["catalogue_record"]
        xy = (r["lon"], r["lat"])
        reason = guards.scene(rec)
        if not reason and min(distance_m(*xy, *p) for p in anchors) <= 50000:
            reason = "prior_window"
        if not reason and boundary_distance_m(rec["GeoFootprint"], *xy) <= 20000:
            reason = "edge"
        if not reason and r["source_kind"] == "ais":
            centre = screen._point(*xy)
            if (
                screen._distance(guards.areas, centre) <= 40000
                or screen._distance(guards.anchors, centre) <= 50000
            ):
                reason = "protected"
        elif not reason:
            try:
                phase8e_cohort._geometry(hit, list(xy))
            except ValueError:
                reason = "arctic_guard"
        if reason:
            rejects[r["token"]] = reason
            continue
        gap = min(distance_m(*xy, *p) for p in sites)
        if gap <= 10000:
            rejects[r["token"]] = "previous_8f_site"
            continue
        r["group"] = (
            "ais"
            if r["source_kind"] == "ais"
            else ("gps" if gap > 50000 else "near_prior")
        )
        available.append(r)
    points = [(r["lon"], r["lat"]) for r in available]
    choices = []
    for r, (on_land, shore) in zip(
        available, phase8f_shore.clearance(points, cap=1200), strict=True
    ):
        if on_land or shore < 1000:
            rejects[r["token"]] = "shore"
        else:
            choices.append(r)
    selected: list[Row] = []
    for key in ("gps", "near_prior", "ais"):
        for row in sorted(
            (r for r in choices if r["group"] == key), key=lambda r: r["token"]
        ):
            if key != "ais" and any(s["orbit"] == row["orbit"] for s in selected):
                rejects[row["token"]] = "same_pass"
            elif key == "ais" and any(s["ship"] == row["ship"] for s in selected):
                rejects[row["token"]] = "same_transmitter"
            elif any(
                distance_m(row["lon"], row["lat"], s["lon"], s["lat"])
                <= {"gps": 50000, "near_prior": 10000, "ais": 8000}[key]
                for s in selected
            ):
                rejects[row["token"]] = "spacing"
            else:
                selected.append(row)
    if len(rejects) + len(selected) != len(rows):
        raise ValueError("Selection log mismatch")
    return selected, dict(
        sources=sources,
        protection=protection,
        blocked_sha256=digest(sorted(guards.orbits)),
        prior_centres_sha256=digest([anchors, sites]),
        previous_report_sha256=digest(prior),
        candidates=dict(Counter(r["source_kind"] for r in rows)),
        exclusions=dict(Counter(rejects.values())),
        exclusions_sha256=digest(rejects),
        selected=dict(Counter(r["group"] for r in selected)),
        selected_sha256=digest(selected),
    )
