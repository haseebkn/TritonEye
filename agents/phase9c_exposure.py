"""Pre-read inventory of private study roots, with exact metadata exceptions."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any

from agents import phase8a_sources, phase9b_inventory
from agents import phase8f_sources as src
from agents.artifacts import REPO_ROOT, digest
from agents.phase8gd_exposure import UUID
from agents.phase9c_sources import ROOT
from agents.public_cache import read_metadata

Row = dict[str, Any]


def _metadata(base: Path, row: Row) -> Path:
    path, info = src.annotations(base, row["candidate"], True)
    if row["source_kind"] == "reserve" and row["archive"] != info:
        raise ValueError("Changed reserve metadata")
    expected = {path / k for k in info["annotation_sha256"]} | {path / "listing.json"}
    if base == ROOT:
        expected.update(
            p
            for p in path.rglob("*.bin")
            if re.fullmatch(
                r"directory/iw-h[hv]/[0-9]+-[0-9]+\.bin", p.relative_to(path).as_posix()
            )
        )
    if (
        any(p.resolve() != p for p in path.rglob("*"))
        or set(p for p in path.rglob("*") if p.is_file()) != expected
    ):
        raise ValueError("Unexpected file in metadata exception")
    return path


def check(rows: list[Row]) -> Row:
    supplement = phase9b_inventory._supplement()
    expected = set()
    aliases: set[str] = set()
    orbits = set()
    for row in rows:
        hit = row["candidate"]
        record = hit["catalogue_record"]
        orbits.add(row["orbit"])
        aliases.update(
            q["Id"].lower().replace("-", "")
            for q in record.get("catalogue_aliases", [record])
        )
        expected.add(_metadata(ROOT, row))
        if row["source_kind"] == "reserve":
            expected.add(_metadata(src.ROOT, row))
    parents = {p.parent for p in expected}
    seen = set()
    denied = set()
    watch = {}

    def fail(error: OSError) -> None:
        if not isinstance(error, PermissionError) or not error.filename:
            raise error
        denied.add(Path(error.filename).relative_to(REPO_ROOT).as_posix())

    def visit(name: str) -> None:
        if any(
            f"{m[1] or m[3]}_{m[2] or m[4]}" in orbits
            for m in phase8a_sources._NAME.finditer(name.upper())
        ):
            raise ValueError("Proposed pass already named outside verified metadata")
        if len(name) >= 32 and any(
            m[0].lower().replace("-", "") in aliases for m in UUID.finditer(name)
        ):
            raise ValueError("External alias conflict")

    roots = [
        *(REPO_ROOT / k for k in ("data", "missions", "reports", "scratch", "mlruns")),
        Path("D:/workspace"),
        src.ROOT.parent,
    ]
    for base in roots:
        if not base.is_dir() or base.resolve() != base:
            raise ValueError("Missing or redirected prior-use root")
        for folder, dirs, files in os.walk(base, onerror=fail):
            here = Path(folder)
            if here in parents:
                for d in dirs.copy():
                    if here / d in expected:
                        seen.add(here / d)
                        dirs.remove(d)
            for name in dirs + files:
                if here / name in parents:
                    continue
                if here.parent == REPO_ROOT / "data/watch/records" and name.endswith(
                    ".json"
                ):
                    record = json.loads(read_metadata(here / name))
                    watch[name] = digest(record)
                    if (
                        not record["attempts"]
                        and record["history"]
                        and all(
                            h["state"] in ("discovered", "eligible")
                            for h in record["history"]
                        )
                        and record["state"] in ("discovered", "eligible")
                    ):
                        continue
                    visit(record["catalogue"]["Name"])
                visit(name)
    for item in supplement["entries"]:
        visit(item["path"])
    if not watch or sorted(denied) != supplement["roots"] or expected != seen:
        raise ValueError("Missing metadata or changed access gaps")
    return dict(
        directory_roots=len(roots),
        watch_sha256=digest(watch),
        watch_records=len(watch),
        directory_inventory_sha256=phase9b_inventory.INVENTORY,
        metadata_only_folders=len(seen),
        external_matches=0,
    )
