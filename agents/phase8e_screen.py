"""Offline Phase 8E discovery across the legacy NL public navigation cache.

Rescreen all retained HH/HV slices against every available high-rate track,
including tracks from other catalogue queries. No pixel or reviewer access.
This is a search for leads, never an authorization to open a new scene.
"""

import argparse
import hashlib
import json
from collections import Counter
from datetime import UTC, datetime
from itertools import combinations, pairwise
from pathlib import Path
from typing import Any
from zipfile import ZipFile

from agents import expansion_tracks, mastertrack_source
from agents import navigation_amundsen as am
from agents import phase5_observations as obs
from agents import public_navigation as nav
from agents.acquisition import unique_acquisitions
from agents.artifacts import digest
from agents.navigation_expansion import _group
from agents.navigation_exposure import _inventory
from agents.public_cache import publish_once, read_metadata
from agents.public_tracks import Fix
from agents.track_geometry import covers, distance_m
from agents.voyage_overlap import MAX_SPEED_M_S, screen

Row = dict[str, Any]
Positions = dict[datetime, Fix]
OUTPUT = obs.EVIDENCE / "phase8e_screen.json"
PINS = {
    "phase8a_preflight": (
        "756f8d9878dd1b8aaa54a65762d465aa7d214c2a3e1123d750aac9e4e6bf58b1"
    ),
    "phase8a_collection": (
        "bfc66c5c972170cdccce82854166d0b0d6b77a87bab5ab839d22ad8cb1000350"
    ),
    "phase8d_preregistration": (
        "e9d56b66c3bfb8d01f5f6d33d6f75c14fdda2a56c579bb8e6bd65ce33421ca26"
    ),
    "phase8e_prior": (
        "cb9097f9b840b13d33dda1ff55e8d3bb40aed75f2d21591397aacc3c4f3ec714"
    ),
    "navigation_amundsen_20261212": (
        "1204ae25a89d48a699f56ee6203cab54e9deecc539f09f04accfd0a910b81d65"
    ),
    "phase5_observations_complete": (
        "47ced176cbff02adc4d86284bd636b35ad3eb5e2ea3aba9c4627a550293e2ef7"
    ),
}


def _receipt(name: str) -> Row:
    data: Row = json.loads(read_metadata(obs.EVIDENCE / f"{name}.json"))
    if digest(data) != PINS[name]:
        raise ValueError("Changed discovery inputs")
    return data


def _orbit(group: str) -> str:
    return group.rsplit("_", 1)[0]


def _excluded() -> tuple[dict[str, str], set[str]]:
    preflight = _receipt("phase8a_preflight")
    history = preflight["excluded"]
    v7 = _receipt("phase8a_collection")["acquisitions"]
    v8 = _receipt("phase8d_preregistration")
    # Prior staging is a conservative exclusion, not proof of an amplitude read.
    blocked = {_orbit(g): "prior_staging" for g in _receipt("phase8e_prior")["groups"]}
    if any(_orbit(r["group"]) not in blocked for r in preflight["leads"]):
        raise ValueError("Unreconciled historical lead")
    blocked.update({_orbit(r["group"]): r["status"] for r in history})
    blocked.update({_orbit(g): "reserved_or_exposed" for g in _inventory(set())[2]})
    blocked.update({_orbit(r["acquisition_group"]): "v7_pass" for r in v7})
    blocked.update({_orbit(g): "v8_pass" for g in v8["groups"]})
    voyages = {r["voyage"] for r in history if r["status"] == "prior_pass"}
    voyages.update(r["voyage"] for r in v7)
    voyages.add(v8["voyage"])
    return blocked, voyages


def _span(product: Row) -> list[datetime]:
    first, last = am._interval(product)
    return [first + i * am.SECOND for i in range(-10, (last - first).seconds + 11)]


def _track(name: str, wanted: set[bytes]) -> Positions:
    """Only save primary fixes at requested UTC seconds. Never upsample gaps."""
    if name in mastertrack_source.ARCHIVES:
        path = mastertrack_source.ensure_archive(
            name, nav.ROOT / "high_rate", offline=True
        )
    else:
        path = expansion_tracks.ensure_track(name, offline=True)
    fixes: Positions = {}
    with ZipFile(path) as archive:
        with archive.open(expansion_tracks._member(archive, name)) as stream:
            if stream.readline().rstrip() != expansion_tracks._HEADER:
                raise ValueError("Bad navigation header")
            for line in stream:
                if line[:19] not in wanted:
                    continue
                stamp, lat, lon, flag = line.rstrip().split(b"\t")
                if flag != b"1":
                    continue
                at = datetime.fromisoformat(stamp.decode("ascii")).replace(tzinfo=UTC)
                if at in fixes:
                    raise ValueError("Repeated primary fix")
                fixes[at] = Fix(at, float(lon), float(lat))
    return fixes


def _snippets(
    folder: Path, queries: Row, groups: dict[str, list[Row]]
) -> dict[str, Positions]:
    """Keep unknown GPS sources out of the eligible set."""
    result: dict[str, Positions] = {}
    if queries.keys() != groups.keys():
        raise ValueError("Amundsen query mismatch")
    for day, rows in groups.items():
        start, end, url = am._query(rows)
        meta = queries[day]
        if "no_rows_sha256" in meta:
            marker = read_metadata(folder / f"{day}.no_rows.json")
            if hashlib.sha256(marker).hexdigest() != meta["no_rows_sha256"]:
                raise ValueError("Unverified empty query")
            continue
        data = read_metadata(folder / f"{day}.csv")
        if meta["url"] != url or hashlib.sha256(data).hexdigest() != meta["csv_sha256"]:
            raise ValueError("Changed Amundsen source")
        fixes, _ = am._navigation(data, start, end)
        primary = result.setdefault(f"Amundsen-{day[:4]}", {})
        primary.update({t: f for t, (f, gps) in fixes.items() if gps == 1})
    return result


def _inputs() -> tuple[Row, list[Row], dict[str, Positions], Row]:
    area, groups, urls, archive, _ = obs._inputs()
    snapshot = "phase5_observations_complete"
    _receipt(snapshot)
    _, data = obs._snapshot(obs.EVIDENCE / f"{snapshot}.json")
    coarse = {}
    for name, leg in obs.LEGS.items():
        _, coarse[name] = obs._merian(read_metadata(obs.OUTPUT / f"{name}.tsv"), leg)
        page = read_metadata(obs.OUTPUT / f"{name}.json")
        if digest(json.loads(page)) != data["merian"][name]["page_sha256"]:
            raise ValueError("Unverified Phase 5 catalogue page")
        archive.extend(obs._page(urls[f"{name}.json"], page))
    receipt = _receipt("navigation_amundsen_20261212")
    folder = am.OUTPUT / "runs" / digest(receipt)
    details = json.loads(read_metadata(folder / "private.json"))
    if digest(details) != receipt["private_evidence_sha256"]:
        raise ValueError("Unverified Amundsen observations")
    tracks = _snippets(am.OUTPUT, details["queries"], am._catalogue()[1])
    for name, fixes in _snippets(obs.OUTPUT, data["amundsen"], groups).items():
        tracks.setdefault(name, {}).update(fixes)
    unique = unique_acquisitions(archive, footprint_validator=nav._footprint)
    products = [r for r in unique if r["Name"].split("_")[3] == "1SDH"]
    coarse_hits = {
        _orbit(hit["acquisition_group"])
        for fixes in coarse.values()
        for hit in screen(fixes, products, area)[1]
    }
    stats = dict(
        catalogue_records=len(archive),
        catalogue_sha256=digest(archive),
        unique_catalogue_variants=len(unique),
        hh_hv_variants=len(products),
        hh_hv_physical_passes=len({_orbit(_group(p)) for p in products}),
        coarse_voyages_requiring_primary_navigation=len(coarse),
        coarse_fixes=sum(map(len, coarse.values())),
        coarse_overlap_passes=len(coarse_hits),
        amundsen_intervals=len(groups) + len(details["queries"]),
        amundsen_primary_fixes=sum(map(len, tracks.values())),
    )
    return area, products, tracks, stats


def _hull(voyage: str) -> str:
    if voyage.startswith("Amundsen-"):
        return "Amundsen"
    if (
        voyage not in mastertrack_source.ARCHIVES
        and voyage not in expansion_tracks.TRACKS
    ):
        raise ValueError("Unknown hull")
    return "Merian" if voyage.startswith("MSM") else "Meteor"


def _inside(span: list[datetime], fixes: Positions, area: Row, footprint: Row) -> bool:
    if not all(t in fixes for t in span):
        return False
    points = [(fixes[t].lon, fixes[t].lat) for t in span]
    return all(
        distance_m(*a, *b) <= MAX_SPEED_M_S for a, b in pairwise(points)
    ) and all(covers(area, *p) and covers(footprint, *p) for p in points[10:-10])


def _scan(
    products: list[Row],
    tracks: dict[str, Positions],
    area: Row,
    blocked: dict[str, str],
    prior_voyages: set[str],
) -> Row:
    """Pass, not slice, is the counting unit. Rejected tracks cannot form pairs."""
    outcomes: dict[tuple[str, str], str] = {}
    simultaneous: set[str] = set()
    close: set[str] = set()
    for product in products:
        if not product["Online"] or "_COG." in product["Name"]:
            continue
        orbit = _orbit(_group(product))
        span = _span(product)
        eligible = []
        for voyage, fixes in tracks.items():
            if not _inside(span, fixes, area, product["GeoFootprint"]):
                continue
            reason = blocked.get(orbit)
            if reason is None and voyage in prior_voyages:
                reason = "previous_voyage"
            outcomes[orbit, voyage] = reason or "pending_full_exposure_check"
            if reason is None:
                eligible.append(voyage)
        for a, b in combinations(eligible, 2):
            if _hull(a) == _hull(b):
                continue
            simultaneous.add(orbit)
            for t in span[10:-10]:
                p, q = tracks[a][t], tracks[b][t]
                if distance_m(p.lon, p.lat, q.lon, q.lat) <= 200:
                    close.add(orbit)
                    break
    return dict(
        direct_pass_voyage_intersections=len(outcomes),
        direct_physical_passes=len({p for p, _ in outcomes}),
        outcomes=dict(Counter(outcomes.values())),
        new_track_passes=len(
            {
                p
                for (p, _), reason in outcomes.items()
                if reason == "pending_full_exposure_check"
            }
        ),
        new_simultaneous_distinct_hull_passes=len(simultaneous),
        new_close_pair_lead_passes=len(close),
    )


def report() -> Row:
    area, products, tracks, stats = _inputs()
    blocked, previous = _excluded()
    wanted = {
        t.replace(tzinfo=None).isoformat().encode() for p in products for t in _span(p)
    }
    releases = {**mastertrack_source.ARCHIVES, **expansion_tracks.TRACKS}
    for name in releases:
        tracks[name] = _track(name, wanted)
    return dict(
        schema="tritoneye.phase8e.cached_navigation.v1",
        scope=(
            "Legacy NL cache plus Phase 8A Drive directory exclusions. "
            "Prior staging does not establish an amplitude read. No online queries."
        ),
        prior_staged_groups=len(_receipt("phase8e_prior")["groups"]),
        method=(
            "Original online HH/HV, full one-second primary coverage with 10 s "
            "padding, 15 m/s cap, both polygons. Same orbit and prior voyages "
            "excluded. Pairs require distinct hulls within 200 m at a common "
            "second in one slice. Leads still require clearance, geometry, "
            "selection and independent evidence. No weak or empty inference."
        ),
        receipts=PINS,
        catalogue=stats,
        pangaea_1hz_voyages=len(releases),
        pangaea_primary_fixes_in_padded_intervals=sum(len(tracks[v]) for v in releases),
        pangaea_releases={r.doi: r.sha256 for r in releases.values()},
        attribution="PANGAEA, Amundsen Science (10.5884/12447), Copernicus Sentinel-1",
        results=_scan(products, tracks, area, blocked, previous),
        windows_admitted=0,
        imagery_opened=False,
        labels_admitted=0,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--verify", action="store_true")
    mode.add_argument("--publish", action="store_true")
    args = parser.parse_args()
    aggregate = nav._json(report())
    if args.publish:
        publish_once(OUTPUT, aggregate)
    if args.verify and read_metadata(OUTPUT).replace(b"\r\n", b"\n") != aggregate:
        raise ValueError("Phase 8E navigation receipt changed")
    print(aggregate.decode())


if __name__ == "__main__":
    main()
