"""Replay the October NOAA publication check without querying individual vessels."""

from __future__ import annotations

import re
from datetime import date, timedelta
from hashlib import sha256
from pathlib import Path
from typing import Any
from xml.etree import ElementTree

from agents import phase8gf_ais as ais
from agents.artifacts import REPO_ROOT
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gg/october"
CONTAINER = "https://noaaocm.blob.core.windows.net/ais/"
PREFIX = "csv2/csv2026/ais-2026-10-"
LISTING = "eab6cc0527efeda72c6d27e2f2474e62064df2f9960068c8f749f2ac2bf3eedd"


def public() -> Row:
    return dict(
        index_url=ais.BASE + "index.html",
        index_sha256=ais.INDEX,
        listing_url=CONTAINER + "?restype=container&comp=list&prefix=" + PREFIX,
        listing_sha256=LISTING,
    )


def _archive(index: bytes, listing: bytes) -> set[date]:
    """Require an unbroken index and a complete, genuinely empty October listing."""
    days = [
        date.fromisoformat(s)
        for s in re.findall(r'href="ais-(2026-\d\d-\d\d)\.csv\.zst"', index.decode())
    ]
    if days != [date(2026, 1, 1) + timedelta(days=i) for i in range(273)]:
        raise ValueError("Changed NOAA daily calendar")
    page = ElementTree.fromstring(listing)
    if (
        page.tag != "EnumerationResults"
        or page.get("ContainerName") != CONTAINER
        or [item.tag for item in page] != ["Prefix", "Blobs", "NextMarker"]
        or page.findtext("Prefix") != PREFIX
        or any(len(child) for child in page)
        or page.findtext("Blobs") != ""
        or page.findtext("NextMarker") != ""
    ):
        raise ValueError("Incomplete or changed NOAA October listing")
    return set(days)


def screen(root: Path = ROOT) -> Row:
    if root.resolve() != root:
        raise ValueError("Indirect NOAA snapshot directory")
    index = read_metadata(root / "index.html")
    listing = read_metadata(root / "listing.xml")
    if sha256(index).hexdigest() != ais.INDEX or sha256(listing).hexdigest() != LISTING:
        raise ValueError("Changed NOAA publication snapshot")
    available = _archive(index, listing)

    _, leads = ais._targets()
    dates = [r["start"].date() for r in leads]
    pending = [d for d in dates if d not in available]
    if (
        len(dates) != 6
        or len(pending) != 3
        or any((d.year, d.month) != (2026, 10) for d in pending)
        or any(
            r["start"] > r["end"] or r["start"].date() != r["end"].date() for r in leads
        )
        or any(d.isoformat() not in ais.DAYS for d in dates if d in available)
    ):
        raise ValueError("Reassess motion bracket dates")
    return dict(
        daily_files_listed=len(available),
        last_listed_day=max(available).isoformat(),
        october_files_listed=0,
        motion_brackets=len(leads),
        previously_screened=len(dates) - len(pending),
        pending_october_days=len(set(pending)),
        pending_october_brackets=len(pending),
        october_brackets_evaluated=0,
        october_matching_brackets=None,
        status="awaiting_october_files",
    )
