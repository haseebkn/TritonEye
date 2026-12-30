"""Rebuild the proposed cohort and native plan offline before registration."""

from __future__ import annotations

from agents import phase9c_cohort, phase9c_exposure, phase9c_native
from agents.artifacts import digest
from agents.phase9c_sources import ROOT
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json


def prepare() -> None:
    if (ROOT / "run").exists():
        raise ValueError("Already opened")
    rows, audit = phase9c_cohort.cohort()
    proposal = dict(rows=rows, audit=audit)
    if _json(proposal) != read_metadata(ROOT / "candidates.json", 64 * 1024**2):
        raise ValueError("Selection changed")
    entries = phase9c_native.layout(rows)
    inventory = phase9c_exposure.check(rows)
    record = dict(
        proposal_sha256=digest(proposal),
        layout_sha256=digest(entries),
        inventory=inventory,
    )
    publish_once(ROOT / "preflight.json", _json(record))
    print("Selection replay matched", audit["selected"])
    print("Prior-use matches", inventory["external_matches"])
    print("Native layout digest", record["layout_sha256"])


if __name__ == "__main__":
    prepare()
