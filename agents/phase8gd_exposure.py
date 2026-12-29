"""Reconcile visible metadata for the 8G-C access gaps, without opening imagery.

The snapshot commits to directory names, creation and modification times on
the acquisition host. A directory's dates cannot prove its children's history.
Unknown prior use prevents any claim that these four passes are unseen.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents import navigation_exposure, phase8gb, phase8gb_screen, phase8gc_archive
from agents.acquisition import native_acquisition_group
from agents.artifacts import REPO_ROOT, digest, sha256_file
from agents.phase8a_sources import _NAME
from agents.public_cache import read_metadata

Row = dict[str, Any]
DATA = REPO_ROOT / "data"
PRIOR = DATA / "research/phase8gc"
# First metadata-only 8G-D inventory. 8G-C recorded only the counts.
SNAPSHOT = "523b20e9954fec9a58341e50a2fe97edaa384e6304fe517b1ab4b1e1c8cf3437"
PREPARATION = "a560a1b2c39b747677b6b7d73945e8ce8c6a8aafa2444bd1dd7c8045fa5c22bb"
CAPTURE = "46903c10c51663518d64f9d73dd77d49f5e84372be2a384b5edcaaae54aedbff"
SOURCES = {
    "export": "native_training_exports/cd_rehearsal_v010",
    "capture": "presentation/walkthrough/test-tmp-capture",
}
UUID = re.compile(r"[a-f0-9]{8}-?(?:[a-f0-9]{4}-?){3}[a-f0-9]{12}", re.I)


def _metadata(folder: Path, row: Row) -> None:
    """The sole matched staging tree must contain the exact old metadata only."""
    root = folder / row["id"]
    contents: dict[str, str] = dict(row["archive"]["annotation_sha256"])
    for band, plan in row["plan"].items():
        for offset, span in plan["directory"].items():
            length = span["end"] - int(offset)
            contents[f"directory/iw-{band.lower()}/{offset}-{length}.bin"] = span[
                "sha256"
            ]
    paths = {root / name for name in contents} | {root / "listing.json"}
    expected = paths | {p.parent for p in paths} | {root, root / "directory"}
    if (
        folder.resolve() != folder
        or set(folder.rglob("*")) != expected
        or any(p.resolve() != p or p.is_symlink() for p in expected)
    ):
        raise ValueError("Unexpected file in planned metadata tree")
    listing = json.loads(read_metadata(root / "listing.json"))
    if listing != row["archive"]["listing"] or any(
        sha256_file(root / key) != sha for key, sha in contents.items()
    ):
        raise ValueError("Changed 8G-C metadata")


def _scan(
    roots: tuple[Path, ...], planned: set[Path], orbits: set[str], aliases: set[str]
) -> list[Path]:
    """Check files and folders, including names of unreadable directories."""
    denied = []

    def failed(error: OSError) -> None:
        if not isinstance(error, PermissionError) or not error.filename:
            raise error
        denied.append(Path(error.filename))

    seen = set()
    parents = {p.parent for p in planned}
    for base in roots:
        for current, dirs, files in os.walk(base, onerror=failed):
            path = Path(current)
            if path in parents:
                for name in dirs.copy():
                    child = path / name
                    if child in planned:
                        dirs.remove(name)
                        seen.add(child)
            for name in dirs + files:
                if len(name) < 10:
                    continue
                key = name.upper()
                if "S1" in key and (
                    key in orbits
                    or any(
                        f"{m[1] or m[3]}_{m[2] or m[4]}" in orbits
                        for m in _NAME.finditer(key)
                    )
                ):
                    raise ValueError(
                        "Shortlisted orbit named outside the planned cache"
                    )
                if len(name) >= 32 and any(
                    m[0].lower().replace("-", "") in aliases
                    for m in UUID.finditer(name)
                ):
                    raise ValueError("Shortlisted product UUID named outside the plan")
    if not planned <= seen:
        raise ValueError("Missing planned metadata staging tree")
    return denied


def _kind(name: str) -> str:
    if name.startswith("validation/"):
        return "validation"
    if name.startswith("statoil_"):
        return "statoil_tests_and_guards"
    if name.startswith("hh_hv_tests_"):
        return "hh_hv_tests"
    if name.startswith(("presentation", "pytest_presentation_")):
        return "presentation"
    if name.startswith("native_training_exports/cd_rehearsal_"):
        return "cd_rehearsal"
    if name.startswith("adoption_verify_pytest_"):
        return "adoption_pytest"
    raise ValueError("Unclassified directory")


def _reconcile(
    rows: list[tuple[str, int, int]], known: set[str], orbits: set[str]
) -> Row:
    kinds: Counter[str] = Counter()
    names = set()
    groups = set()
    dates: list[str] = []
    for name, created, modified in rows:
        if name in names or not 0 < created <= modified:
            raise ValueError("Duplicate directory or invalid dates")
        names.add(name)
        dates.extend(
            datetime.fromtimestamp(t / 1e9, UTC).date().isoformat()
            for t in (created, modified)
        )
        if name.startswith("raw/"):
            group = native_acquisition_group(Path(name).name)
            if not group or group not in known or group.rsplit("_", 1)[0] in orbits:
                raise ValueError("Unknown or conflicting denied SAFE")
            groups.add(group)
            kinds["registered_other_safe"] += 1
        else:
            kinds[_kind(name)] += 1
    if digest(sorted(rows)) != SNAPSHOT:
        raise ValueError("Directory snapshot changed. Reconcile before development.")
    documented = len(set(SOURCES.values()) & names)
    return dict(
        directory_metadata_sha256=SNAPSHOT,
        inaccessible_directories=len(rows),
        contents_inspected=0,
        by_visible_name=dict(kinds),
        other_registered_groups=len(groups),
        earliest_directory_date_utc=min(dates),
        latest_directory_date_utc=max(dates),
        paths_with_documented_role=documented,
        unnamed_contents_without_direct_documentation=len(rows)
        - kinds["registered_other_safe"]
        - documented,
    )


def _secondary() -> None:
    """Check two direct path references. Neither authenticates current contents."""
    doc = (REPO_ROOT / "docs/TRAINING_AIS_AND_CD_EXPORT.md").read_text(encoding="utf-8")
    script = read_metadata(DATA / "presentation/walkthrough/capture.mjs")
    evidence = json.loads(
        read_metadata(DATA / "presentation/walkthrough/verification.json")
    )
    if (
        SOURCES["export"] not in doc
        or "contains zero chips" not in doc
        or hashlib.sha256(script.replace(b"\r\n", b"\n")).hexdigest() != CAPTURE
        or f"'--basetemp','data/{SOURCES['capture']}'".encode() not in script
        or digest(evidence)
        != "730745175e14d024d306bcc133810d7ed15928c82ef848be5b0f50924b212f5e"
        or evidence["tests_exit_code"] != 0
    ):
        raise ValueError("Recheck historical path provenance")


def audit() -> Row:
    """Fail closed on named conflicts. All unknown contents stay unresolved."""
    receipt = json.loads(
        read_metadata(REPO_ROOT / "docs/evidence/phase8gc_preparation.json")
    )
    if digest(receipt) != PREPARATION:
        raise ValueError("Changed 8G-C preparation")
    plan = json.loads(read_metadata(PRIOR / "acquisition_plan.json"))
    if digest(plan) != receipt["local"]["archive"]["private_plan_sha256"]:
        raise ValueError("Changed 8G-C plan")
    leads = phase8gc_archive._selection()
    _, products, summary = phase8gb_screen._catalogue(phase8gb.ROOT)
    prior = json.loads(read_metadata(phase8gb.RECEIPT))
    if digest(prior) != receipt["public"]["prior_sha256"] or digest(summary) != digest(
        prior["local"]["search"]["catalogue"]
    ):
        raise ValueError("Changed 8G-B aliases")
    selected = {r["id"] for r in leads}
    orbits = {r["group"].rsplit("_", 1)[0] for r in leads}
    aliases = {
        a["Id"].lower().replace("-", "")
        for p in products
        if p["Id"] in selected
        for a in p.get("catalogue_aliases", [p])
    }
    if len(aliases) != 8 or {r["id"] for r in plan["entries"]} != selected:
        raise ValueError("Incomplete identities or aliases")
    planned = set()
    for row in plan["entries"]:
        folder = PRIOR / "archive" / row["group"]
        _metadata(folder, row)
        planned.add(folder)
    _secondary()
    denied = _scan((DATA, Path("D:/workspace")), planned, orbits, aliases)
    rows = []
    for path in denied:
        stat = path.stat()
        created = getattr(stat, "st_birthtime_ns", None)
        if type(created) is not int:
            raise ValueError("Windows creation timestamps required for local replay")
        rows.append((path.relative_to(DATA).as_posix(), created, stat.st_mtime_ns))
    _, _, known, _ = navigation_exposure._inventory(set())
    if any(g.rsplit("_", 1)[0] in orbits for g in known):
        raise ValueError("Shortlisted pass in registered inventory")
    return dict(
        _reconcile(rows, known, orbits),
        checked_orbits=len(orbits),
        catalogue_uuids_checked=len(aliases),
        verified_metadata_trees=len(planned),
        external_named_conflicts=0,
        exhaustive_clearance=False,
        fresh_test_eligible=False,
        scope="development_coverage_only",
    )
