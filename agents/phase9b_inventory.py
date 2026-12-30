"""Phase 9B prior-use checks. Read indexes and directory names, never images."""

from __future__ import annotations

import json
import os
import re
from collections import Counter
from pathlib import Path
from typing import Any

from shapely import STRtree
from shapely.geometry.base import BaseGeometry

from agents import phase7, phase8a_sources, phase8ga, phase8gb, phase8gc_archive
from agents import phase8gb_screen as screen
from agents.acquisition import product_id
from agents.artifacts import REPO_ROOT, digest
from agents.hh_hv_shoreline import locate
from agents.phase8e_screen import _orbit
from agents.phase8gc_halo import SCREEN
from agents.phase8gd_exposure import SNAPSHOT, UUID
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase9b"
# Read-only Windows directory listing for the 82 prior gaps and 9 scratch trees.
INVENTORY = "4c14347a8546a08d28e075074e1a5ea7b7a53b8b55f84809bb4499236446bf51"


def check_staging() -> None:
    """Do not exempt unplanned measurements alongside the new metadata."""
    allowed = re.compile(
        r"listing\.json|annotation/(?:iw-h[hv]|calibration/calibration-iw-h[hv])\.xml"
        r"|directory/iw-h[hv]/\d+-\d+\.bin"
    )
    if ROOT.resolve() != ROOT:
        raise ValueError("Indirect study path")
    for p in ROOT.iterdir():
        if p.resolve() != p or p.name not in {
            "inventory.json",
            "denied.json",
            "staging.json",
            "staging2.json",
            "catalogue",
            "archive",
            "context",
            "roster.json",
        }:
            raise ValueError("Unexpected file in metadata-only study")
    archive = ROOT / "archive"
    for p in archive.rglob("*"):
        path = p.relative_to(archive)
        if p.resolve() != p or (
            p.is_file()
            and (len(path.parts) < 3 or not allowed.fullmatch("/".join(path.parts[2:])))
        ):
            raise ValueError("Unplanned file in native metadata archive")


def _supplement() -> Row:
    body: Row = json.loads(read_metadata(ROOT / "inventory.json", 16 * 1024**2))
    if (
        digest(body) != INVENTORY
        or body["unreadable"]
        or body["roots"] != json.loads(read_metadata(ROOT / "denied.json"))
    ):
        raise ValueError("Missing or changed Windows inventory")
    return body


def _scan(aliases: dict[str, str]) -> tuple[set[str], Row]:
    """A named match excludes the entire orbit, including sibling slices."""
    supplement = _supplement()
    orbits: set[str] = set()
    matched_ids: set[str] = set()
    denied: set[str] = set()

    def visit(name: str) -> None:
        if len(name) >= 10 and "S1" in name.upper():
            for m in phase8a_sources._NAME.finditer(name.upper()):
                orbits.add(f"{m[1] or m[3]}_{m[2] or m[4]}")
        if len(name) >= 32:
            for m in UUID.finditer(name):
                key = m[0].replace("-", "").lower()
                if key in aliases:
                    matched_ids.add(key)
                    orbits.add(aliases[key])

    def failed(error: OSError) -> None:
        if not isinstance(error, PermissionError) or not error.filename:
            raise error
        denied.add(Path(error.filename).relative_to(REPO_ROOT).as_posix())

    # Watch creates one record for every catalogue discovery. Check the whole
    # attempt history, including failures later reset to "discovered".
    watch = REPO_ROOT / "data/watch/records"
    records = {}
    attempted = 0
    roots = [
        *(REPO_ROOT / n for n in ("data", "scratch", "missions", "reports", "mlruns")),
        Path("D:/workspace"),
        phase8a_sources.ROOT.parent,
    ]
    for root in roots:
        if not root.is_dir() or root.resolve() != root:
            raise ValueError("Missing or redirected prior-use root")
        for folder, dirs, files in os.walk(root, onerror=failed):
            here = Path(folder)
            if here == ROOT.parent and ROOT.name in dirs:
                dirs.remove(ROOT.name)  # This study's metadata is checked separately.
            watch_folder = here.parent == watch
            for name in dirs + files:
                if watch_folder and name.endswith(".json"):
                    path = here / name
                    row = phase8ga._read(path)
                    if (
                        product_id(row["product_id"]) != path.stem
                        or product_id(row["catalogue"]["Id"]) != path.stem
                        or not isinstance(row["attempts"], list)
                        or not row["history"]
                    ):
                        raise ValueError("Inconsistent watcher record")
                    records[path.relative_to(watch).as_posix()] = digest(row)
                    if (
                        not row["attempts"]
                        and row["state"] in ("discovered", "eligible")
                        and all(
                            h["state"] in ("discovered", "eligible")
                            for h in row["history"]
                        )
                    ):
                        continue
                    attempted += 1
                    visit(row["catalogue"]["Name"])
                visit(name)
    if not records or sorted(denied) != supplement["roots"]:
        raise ValueError("Access gaps changed. Reconcile the directory inventory.")
    snapshot = []
    for name in denied:
        if name.startswith("data/"):
            stat = (REPO_ROOT / name).stat()
            snapshot.append(
                (name[5:], getattr(stat, "st_birthtime_ns"), stat.st_mtime_ns)
            )
    if digest(sorted(snapshot)) != SNAPSHOT:
        raise ValueError("Directory history changed since Phase 8G-D")
    for item in supplement["entries"]:
        visit(item["path"])
    overlap = orbits.intersection(aliases.values())
    return overlap, dict(
        directory_roots=len(roots),
        supplemented_directories=len(denied),
        supplemented_entries=len(supplement["entries"]),
        directory_inventory_sha256=INVENTORY,
        watch_records=len(records),
        watch_attempted_records=attempted,
        watch_sha256=digest(records),
        remaining_access_gaps=0,
        matching_orbits=len(overlap),
        matching_aliases=len(matched_ids),
        matches_sha256=digest([sorted(overlap), sorted(matched_ids)]),
    )


def _development() -> list[tuple[float, float]]:
    """Include the adjacent Phase 7/9A centres as well as their parent sites."""
    sources = phase7.collect.plan()["sources"]
    annotations = {}
    for key, data in sources.items():
        hh = phase7.hh
        base = hh.repeats.OUTPUT if key in hh.repeats.SITES else hh.fresh.OUTPUT
        name = "annotation/iw-hh.xml"
        annotations[key] = phase7.load(base / key / name, data["source_sha256"][name])
    centres = []
    for r, _ in sorted(phase7.records(), key=lambda pair: pair[0]["source"]):
        x, y = r["window"][:2]
        centres.append(locate(annotations[r["source"]], y + 256, x + 256))
    if len(centres) != 120:
        raise ValueError("Incomplete development history")
    return centres


def refresh() -> tuple[BaseGeometry, list[Row], screen._Guards, Row]:
    check_staging()
    region, products, catalogue = screen._catalogue(phase8gb.ROOT)
    prior = phase8ga._read(phase8gb.RECEIPT)
    guards, protection = screen._guards(region)
    saved = prior["local"]["search"]
    if (
        digest(prior) != SCREEN
        or digest(catalogue) != digest(saved["catalogue"])
        or digest(protection) != digest(saved["protection"])
    ):
        raise ValueError("Changed geography, catalogue or prior-use commitments")
    aliases: dict[str, str] = {}
    for p in products:
        orbit = _orbit(phase8ga._group(p["Name"]))
        for alias in p.get("catalogue_aliases", [p]):
            key = alias["Id"].lower().replace("-", "")
            if key in aliases or _orbit(phase8ga._group(alias["Name"])) != orbit:
                raise ValueError("Duplicate or inconsistent alias")
            aliases[key] = orbit
    hits, inventory = _scan(aliases)
    prior_winter = phase8gc_archive._selection()
    guards.orbits.update(_orbit(e["group"]) for e in prior_winter)
    inventory["additional_named_orbits"] = len(hits - guards.orbits)
    guards.orbits.update(hits)
    # The original guard also checks each slice's entire alias list against
    # the frozen discovery metadata. Named staging above blocks whole passes.
    extra = _development() + [tuple(e["center_lon_lat"]) for e in prior_winter]
    guards.anchors = STRtree(
        [*guards.anchors.geometries, *(screen._point(*xy) for xy in extra)]
    )
    audit = dict(
        screen_sha256=SCREEN,
        catalogue=catalogue,
        prior=protection,
        inventory=inventory,
        catalogue_ids_checked=len(aliases),
        blocked_orbits=len(guards.orbits),
        blocked_orbits_sha256=digest(sorted(guards.orbits)),
        additional_anchors=len(extra),
        additional_anchors_sha256=digest(extra),
        ice_map_hashes=saved["ice"]["masie_daily_sha256"],
        scene_outcomes=Counter(
            guards.scene(p) or "eligible" for p in products if "_1SDH_" in p["Name"]
        ),
    )
    return region, products, guards, audit
