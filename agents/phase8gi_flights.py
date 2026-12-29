"""Discovery metadata only. Neither a published summary nor a type proves a flight."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Any
from urllib.parse import urlencode

from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gi/flights"
RESOURCE = "19383ca2-b01a-487d-88f7-e1ffbc7d39c2"
SRRS = (
    "https://www.ncei.noaa.gov/has/HAS.StationYearSelect?applname=SRRSBTNSEL&datasetname=9957ANX"
    "&dtypesort=dtypeord&outdest=APPS&stationsort=state&subqueryby=STATION"
)
COLUMNS = "_id,year,month,summary_en,summary_fr"
TOTAL = 13658
OFFSETS = range(0, TOTAL, 1000)
SNAPSHOT = "97821ca3adb280ee1bab0479cbade3289c59afb4e01c5a706ee817b24376a976"
TERMS = {
    "agency": r"\b(?:canadian ice service|service canadien des glaces)\b",
    "icebergs": r"\bicebergs?\b",
    "ice": r"\b(?:ice|icebergs?|glaces?|banquise)\b",
    "air": (
        r"\b(?:aircraft|flights?|survols?|vols?|reconnaissance|patrol|"
        r"patrouille|a[eé]rien\w*|avion\w*)\b"
    ),
    "budget": r"\bbudget\w*",
}


def queries() -> dict[str, str]:
    return {
        f"ati-{n}.json": "https://open.canada.ca/data/api/3/action/datastore_search?"
        + urlencode(
            dict(
                resource_id=RESOURCE,
                filters='{"year":"2026"}',
                fields=COLUMNS,
                sort="_id asc",
                limit=1000,
                offset=n,
            )
        )
        for n in OFFSETS
    }


def project(raw: bytes, offset: int) -> Row:
    """Run at collection. Retain only page counts and a commitment to original bytes."""
    page = json.loads(raw)
    data = page["result"]
    rows = data["records"]
    if (
        page["success"] is not True
        or data["resource_id"] != RESOURCE
        or data["filters"] != {"year": "2026"}
        or data["sort"] != "_id asc"
        or data["total"] != TOTAL
        or data["total_was_estimated"] is not False
        or data["offset"] != offset
        or offset not in OFFSETS
        or data["limit"] != 1000
        or len(rows) != min(1000, TOTAL - offset)
    ):
        raise ValueError("Incomplete request summary page")
    ids = [r["_id"] for r in rows]
    if ids != sorted(set(ids)) or any(type(i) is not int for i in ids):
        raise ValueError("Unordered request summaries")
    counts = dict(agency=0, agency_budget=0, icebergs=0, ice=0, ice_and_air=0)
    for row in rows:
        if (
            set(row) != set(COLUMNS.split(","))
            or row["year"] != "2026"
            or not 1 <= int(row["month"]) <= 12
        ):
            raise ValueError("Wrong release fields or year")
        summary = " ".join((row["summary_en"], row["summary_fr"])).strip()
        if not summary:
            raise ValueError("Empty bilingual summary")
        hits = {
            name for name, pattern in TERMS.items() if re.search(pattern, summary, re.I)
        }
        for term in ("agency", "icebergs", "ice"):
            counts[term] += int(term in hits)
        counts["ice_and_air"] += int({"ice", "air"} <= hits)
        counts["agency_budget"] += int({"agency", "budget"} <= hits)
    return dict(
        sha256=sha256(raw).hexdigest(),
        offset=offset,
        rows=len(rows),
        first=ids[0],
        last=ids[-1],
        counts=counts,
    )


def _summaries(pages: list[Row]) -> Row:
    if (
        [p["offset"] for p in pages] != list(OFFSETS)
        or any(
            p["rows"] != min(1000, TOTAL - p["offset"]) or p["first"] > p["last"]
            for p in pages
        )
        or any(p["last"] >= q["first"] for p, q in zip(pages, pages[1:]))
    ):
        raise ValueError("Repeated or missing request page")
    return dict(
        summaries=sum(p["rows"] for p in pages),
        **{k: sum(p["counts"][k] for p in pages) for k in pages[0]["counts"]},
    )


def _types(raw: bytes) -> Row:
    text = raw.decode("latin1")
    rows = re.findall(r'<option [^>]*value="([^"]+)">([^\r\n]+)', text, re.I)
    if (
        not rows
        or len(rows) != len(re.findall(r"<option\b", text, re.I))
        or any(not title.startswith(code) for code, title in rows)
    ):
        raise ValueError("Changed historical bulletin choices")
    return dict(
        choices=len(rows),
        distinct_codes=len({code for code, _ in rows}),
        ibcn_or_ibus_choices=sum(code.startswith(("IBCN", "IBUS")) for code, _ in rows),
        iceberg_choices=sum("iceberg" in name.lower() for _, name in rows),
    )


def public() -> Row:
    return dict(
        request_queries_sha256=digest(queries()),
        keywords=TERMS.copy(),
        bulletin_url=SRRS,
        projection_sha256=SNAPSHOT,
    )


def screen(root: Path = ROOT) -> Row:
    if root.resolve() != root:
        raise ValueError("Indirect metadata directory")
    raw = read_metadata(root / "counts.json")
    types = read_metadata(root / "types.txt")
    if digest([sha256(p).hexdigest() for p in (raw, types)]) != SNAPSHOT:
        raise ValueError("Changed summary counts or bulletin choices")
    return dict(
        ati=_summaries(json.loads(raw)),
        srrs=_types(types),
        corrected_tracks_received=0,
        documented_masks_received=0,
        flight_occurrence="unknown",
    )
