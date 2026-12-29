"""Offline flight-log discovery. Product names and sightings cannot prove coverage."""

from __future__ import annotations

import hashlib
import io
import json
import re
import xml.etree.ElementTree as ET
import zipfile
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote, unquote

from shapely.geometry import box

from agents import phase8ge_ice as ice
from agents import phase8ge_optical as optical
from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gg/flights"
DAYS = optical.DAYS
SNAPSHOT = "53c9c3a5d58dee78d34da8ce05b5f4d0e600ac8d8c2b718cf1ce3d1d75ebe4fb"
TERMS = {
    "service": '"Canadian Ice Service"',
    "icebergs": "iceberg",
    "recon": '"ice reconnaissance"',
    "aerial": '"aircraft ice charts"',
    "tracks": '"iceberg reconnaissance"',
    "frservice": '"Service canadien des glaces"',
    "frrecon": '"reconnaissance des glaces"',
    "frberg": '"icebergs"',
    "flight": '"ice patrol"',
}
KEYWORDS = re.compile(
    r"flight|reconnaissance|aircraft|a[eé]rien|aerial|airborne|a[eé]roport[eé]|"
    r"survol|\bvols?\b|track|trajectoire",
    re.I,
)


def queries() -> dict[str, str]:
    """URL per .raw file. East stores public cells only. No chart images were read."""
    base = "https://open.canada.ca/data/api/3/action/package_search?rows=100&q="
    eccc = "https://www.canada.ca/en/environment-climate-change/services/"
    cis = eccc + "ice-forecasts-observations/latest-conditions/"
    products = "https://data-donnees.ec.gc.ca/data/ice/products/"
    return {
        **{key: base + quote(term) for key, term in TERMS.items()},
        "archive": cis + "archive-overview.html",
        "charts": cis + "products-guides/chart-descriptions.html",
        "manual": eccc
        + "weather-manuals-documentation/manice-manual-of-ice/chapter-4.html",
        "products": products,
        "chartfiles": products + "ice-charts/",
        "index": "https://ftp.geogratis.gc.ca/pub/nrcan_rncan/vector/index/"
        "index_kmz/CV-580.kmz",
        "east": "https://iceweb1.cis.ec.gc.ca/Prod/page2.xhtml?CanID=11091&lang=en",
    }


def _read(path: Path) -> bytes:
    if path.resolve() != path:
        raise ValueError("Indirect flight metadata")
    return read_metadata(path)


def _catalogue(pages: dict[str, bytes]) -> Row:
    counts = {}
    titles: dict[str, str] = {}
    resources: dict[str, tuple[str, str]] = {}
    for key in TERMS:
        page = json.loads(pages[key])
        result = page["result"]
        records = result["results"]
        ids = {row["id"] for row in records}
        if (
            page["success"] is not True
            or len(ids) != len(records)
            or result["count"] != len(ids)
        ):
            raise ValueError("Incomplete Canadian catalogue page")
        counts[key] = len(ids)
        for row in records:
            if titles.setdefault(row["id"], row["title"]) != row["title"]:
                raise ValueError("Conflicting dataset title")
            for item in row["resources"]:
                names = [item["name"], *item["name_translated"].values()]
                label = " ".join(n for n in names if n)
                resource = (label, item["url"])
                if resources.setdefault(item["id"], resource) != resource:
                    raise ValueError("Conflicting resource metadata")
    urls = {url for _, url in resources.values()}
    if queries()["index"] not in urls:
        raise ValueError("Missing airborne index link")
    return dict(
        counts=counts,
        datasets=len(titles),
        resources=len(resources),
        distinct_urls=len(urls),
        titles_matching_keywords=sum(bool(KEYWORDS.search(t)) for t in titles.values()),
        resource_names_or_urls_matching_keywords=sum(
            bool(KEYWORDS.search(label + " " + unquote(url)))
            for label, url in resources.values()
        ),
    )


def _bounds(raw: bytes) -> Row:
    # This metadata archive is authenticated against SNAPSHOT before decompression.
    with zipfile.ZipFile(io.BytesIO(raw)) as archive:
        (member,) = archive.infolist()
        if member.filename != "CV-580.kml" or member.file_size > 1024 * 1024:
            raise ValueError("Unexpected airborne index")
        document = ET.fromstring(archive.read(member))
    places = document.findall(".//{*}Placemark")
    if not places:
        raise ValueError("Missing airborne footprints")
    matches = 0
    for place in places:
        vertices = [
            tuple(map(float, vertex.split(",")[:2]))
            for node in place.findall(".//{*}coordinates")
            for vertex in (node.text or "").split()
        ]
        if len(vertices) < 4 or not all(
            -180 <= x <= 180 and -90 <= y <= 90 for x, y in vertices
        ):
            raise ValueError("Invalid index coordinates")
        lon, lat = zip(*vertices, strict=True)
        envelope = box(min(lon), min(lat), max(lon), max(lat))
        matches += int(envelope.intersects(box(*optical.BOUNDS)))
    return dict(footprints=len(places), broad_box_intersections=matches)


def _east(raw: bytes) -> Row:
    """Latest products only. Keep the three public metadata cells per numbered row."""
    # The result said Items 1 to 44 of 44. Discard links and all form state.
    cells = raw.decode().splitlines()
    if len(cells) != 44 * 3:
        raise ValueError("Incomplete East Coast product page")
    matches = []
    for i in range(44):
        row = "".join(cells[3 * i : 3 * i + 3])
        fields = re.fullmatch(
            rf'<td class="numberCol">{i+1}</td><td class="nameCol">([^<]+)</td>'
            r'<td class="timeCol">([^<]+)</td>',
            row,
        )
        if fields is None:
            raise ValueError("Malformed East Coast product row")
        name, stamp = fields.groups()
        day = datetime.strptime(stamp, "%Y/%m/%d %H:%M:%S").date().isoformat()
        if day in DAYS:
            matches.append((name, stamp))
    return dict(
        latest_product_rows=len(cells) // 3,
        selected_rows=len(matches),
        distinct_selected_timestamps=len({stamp for _, stamp in matches}),
        selected_cabot_strait_variants=sum(
            name in {f"Cabot Strait - WIS122{s}" for s in ("", "C", "CT", "SD")}
            for name, _ in matches
        ),
    )


def _methods(raw: bytes) -> Row:
    rows, _ = ice._reports(raw, 2026)
    feb = [r for r in rows if r["when"].strftime("%Y-%m") == "2026-02"]
    selected = [r for r in feb if r["when"].date().isoformat() in DAYS]
    return dict(
        february_methods=dict(Counter(r["method"] for r in feb)),
        selected_methods=dict(Counter(r["method"] for r in selected)),
        selected_days=len(DAYS),
        days_with_sightings=len({r["when"].date() for r in selected}),
    )


def screen() -> Row:
    sources = queries()
    pages = {key: _read(ROOT / f"{key}.raw") for key in sources}
    hashes = {sources[k]: hashlib.sha256(v).hexdigest() for k, v in pages.items()}
    sightings = _read(optical.ROOT / "iip/IIP_2026IcebergSeason.csv")
    if (
        digest(hashes) != SNAPSHOT
        or hashlib.sha256(sightings).hexdigest() != ice.HASHES[2026]
    ):
        raise ValueError("Changed Canadian sources or Ice Patrol season")
    return dict(
        snapshot_sha256=SNAPSHOT,
        catalogue=_catalogue(pages),
        east_coast=_east(pages["east"]),
        cv580=_bounds(pages["index"]),
        ice_patrol=_methods(sightings),
        flight_logs_obtained=0,
        flight_occurrence="unknown",
        independently_measured_water_km2=0,
        labels_admitted=0,
    )
