"""Offline catalogue discovery. Metadata hits never establish flight occurrence."""

from __future__ import annotations

import json
import re
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import quote

from agents.artifacts import REPO_ROOT, digest
from agents.phase8ge_optical import DAYS
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gh/flights"
SNAPSHOT = "2a446461d2cb401a80e960fb9955f05c5323445262c1323ac5ca99622eedcb26"
PDC = ("iceberg", "Canadian Ice Service", "reconnaissance", "ice chart")
WIS = ("iceberg", "icebergs", "IBCN1", "IBUS1", "MANICE", "ice reconnaissance")
MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()
TERMS = re.compile(r"aircraft|reconnaissance|flight|iceberg|IBCN1|IBUS1|MANICE", re.I)


def queries() -> dict[str, str]:
    polar = "https://www.polardata.ca/api/metadata/title/"
    weather = "https://wis2-gdc.weather.gc.ca/collections/wis2-discovery-metadata/items?f=json&limit=50&q="
    return {
        **{f"pdc{i}": polar + quote(t) + "?page=0" for i, t in enumerate(PDC)},
        **{f"wis{i}": weather + quote(t) for i, t in enumerate(WIS)},
    }


def _date(stamp: str) -> date:
    year, month, day = stamp.split("-")
    return date(int(year), MONTHS.index(month) + 1, int(day))


def _polar(pages: list[Row]) -> Row:
    """Reject a full batch because it could require another page."""
    items: dict[str, Row] = {}
    for page in pages:
        rows = page["itemListElement"]
        if page["@type"] != "ItemList" or len(rows) >= 20:
            raise ValueError("Incomplete Polar Data Catalogue search")
        for index, row in enumerate(rows, 1):
            obj = row["item"]
            if (
                row["position"] != index
                or obj["@type"] != "Dataset"
                or items.setdefault(obj["@id"], obj) != obj
            ):
                raise ValueError("Conflicting polar metadata")
    targets = [date.fromisoformat(day) for day in DAYS]
    prior = overlap = unknown = 0
    for obj in items.values():
        start, end = obj["temporalCoverage"].split("/")
        first = _date(start)
        if end == "Not Defined":
            unknown += 1
            continue
        last = _date(end)
        if first > last:
            raise ValueError("Inverted catalogue dates")
        prior += int(last < min(targets))
        overlap += int(any(first <= day <= last for day in targets))
    lead = items["CCIN11838"]
    if (
        lead["name"] != "Observed Sea Ice Charts (GIF Format)"
        or "air and ship observations" not in lead["description"]
        or not lead["temporalCoverage"].endswith("/Not Defined")
        or lead.get("distribution")
    ):
        raise ValueError("Reassess observed chart availability")
    return dict(
        records=len(items),
        ended_before_search=prior,
        known_date_overlaps=overlap,
        unknown_end=unknown,
        chart_record="CCIN11838",
        chart_last_modified=lead["dateModified"],
        chart_distribution_listed=False,
    )


def _weather(page: Row, url: str) -> tuple[int, int]:
    rows = page["features"]
    if (
        page["type"] != "FeatureCollection"
        or page["numberMatched"] != len(rows)
        or page["numberReturned"] != len(rows)
        or len({r["id"] for r in rows}) != len(rows)
        or any(x["rel"] == "next" for x in page["links"])
        or [x["href"] for x in page["links"] if x["rel"] == "self"] != [url]
    ):
        raise ValueError("Changed or incomplete WIS2 result")
    matches = sum(
        bool(
            TERMS.search(
                r["properties"]["title"] + " " + r["properties"]["description"]
            )
        )
        for r in rows
    )
    return len(rows), matches


def screen(root: Path = ROOT) -> Row:
    if root.resolve() != root:
        raise ValueError("Indirect flight metadata")
    urls = queries()
    raw = {k: read_metadata(root / (k + ".json")) for k in urls}
    if digest({urls[k]: sha256(v).hexdigest() for k, v in raw.items()}) != SNAPSHOT:
        raise ValueError("Changed flight discovery sources")
    polar = _polar([json.loads(raw[f"pdc{i}"]) for i in range(len(PDC))])
    counts = {}
    matches = 0
    for i, term in enumerate(WIS):
        k = f"wis{i}"
        n, hits = _weather(json.loads(raw[k]), urls[k])
        counts[term] = n
        matches += hits
    return dict(
        polar=polar,
        wis2_query_counts=counts,
        wis2_title_or_description_hits=matches,
        flight_occurrence="unknown",
        corrected_tracks_received=0,
        visibility_masks_received=0,
    )
