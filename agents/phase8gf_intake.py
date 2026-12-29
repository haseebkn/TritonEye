"""Screen a separately committed private reference bundle. Never change the study."""

from __future__ import annotations

import hashlib
import re
from datetime import timedelta
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8gc_review as review
from agents import phase8ge_timing as timing
from agents import phase8gf_identity as identity
from agents import phase8gf_survey as survey
from agents.artifacts import sha256_file
from agents.public_cache import read_metadata

Row = dict[str, Any]
SCHEMA = "tritoneye.phase8gf.references.v1"
TABLES = ("surveys", "observations", "assignments", "lengths")


def load(path: Path, checksum: str) -> Row:
    """Bind each file to a separate source register. No paths from JSON are used."""
    path = path.absolute()
    if path.resolve() != path or path.suffix != ".json":
        raise ValueError("Expected a direct JSON manifest")
    raw = read_metadata(path)
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError("Wrong reference bundle digest")
    doc = review._load(raw)
    if (
        set(doc) != {"schema", "sources", *TABLES}
        or doc["schema"] != SCHEMA
        or not isinstance(doc["sources"], dict)
        or any(
            not isinstance(doc[t], list) or not all(isinstance(r, dict) for r in doc[t])
            for t in TABLES
        )
    ):
        raise ValueError("Unexpected reference manifest")
    for sha, meta in doc["sources"].items():
        if not re.fullmatch("[a-f0-9]{64}", sha) or not isinstance(meta, dict):
            raise ValueError("Invalid source key")
        source = path.parent / "files" / sha
        if (
            source.resolve() != source
            or not source.is_file()
            or sha256_file(source) != sha
            or not identity._trusted({"source_sha256": sha}, doc["sources"])
        ):
            raise ValueError("Unverified licence, provenance or source bytes")
    for table in TABLES:
        for row in doc[table]:
            key = row.get("source_sha256")
            if not isinstance(key, str) or key not in doc["sources"]:
                raise ValueError("Missing source commitment")
            if table == "surveys" and any(
                row.get(k) != doc["sources"][key][k] for k in ("source", "licence")
            ):
                raise ValueError("Inconsistent survey documentation")
    return doc


def screen(rows: list[Row], land: STRtree, doc: Row) -> Row:
    """Report candidate counts. Never print hulls, identifiers or coordinates."""
    windows = {(w["cohort"], w["id"]): w for w in rows}
    if len(windows) != len(rows):
        raise ValueError("Ambiguous window ID")
    seen = set()
    candidates = 0
    for obs in doc["observations"]:
        key = obs.get("cohort"), obs.get("window")
        index = obs.get("row")
        epsilon = obs.get("uncertainty_us")
        token = obs.get("mmsi")
        if (
            not all(isinstance(v, str) for v in key)
            or key not in windows
            or type(index) is not int
            or type(epsilon) is not int
            or epsilon < 0
            or not isinstance(token, str)
            or (key, token, index) in seen
        ):
            raise ValueError("Unknown or repeated observation, row or clock error")
        seen.add((key, token, index))
        result = identity.screen(
            mmsi=token,
            line_time=timing.row_time(windows[key], index),
            uncertainty=timedelta(microseconds=epsilon),
            assignments=doc["assignments"],
            lengths=doc["lengths"],
            sources=doc["sources"],
        )
        candidates += int(result["status"] == "candidate_for_human_review")
    return dict(
        survey=survey.screen(rows, doc["surveys"], land),
        observations=len(seen),
        candidate_length_observations=candidates,
        verified_lengths=0,
        labels_admitted=0,
        regional_scoring=False,
    )
