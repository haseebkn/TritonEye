"""Bounded public CDSE OData discovery for historical Sentinel-1 acquisitions.

https://documentation.dataspace.copernicus.eu/APIs/OData.html
The caller supplies a paced, redirect-safe byte fetcher (or a page replay).
"""

import json
import re
from collections.abc import Callable
from datetime import date, datetime, timedelta, timezone
from typing import Any
from urllib.parse import parse_qsl, urlencode

from agents.acquisition import native_acquisition_group, product_id
from agents.ais_validation import parse_utc
from agents.scene_watch import CATALOGUE

_DAY = timedelta(days=1)
_SPAN = 7 * _DAY
_VOYAGE_SPAN = 35 * _DAY
_TOP = 200
_MAX_PAGES = 50
_OPTIONS = {"$orderby": "ContentDate/Start asc", "$top": str(_TOP), "$count": "true"}
_FILTER = (
    "Collection/Name eq 'SENTINEL-1' and contains(Name,'IW_GRDH') "
    "and ContentDate/End gt {start}T00:00:00.000Z "
    "and ContentDate/Start lt {end}T00:00:00.000Z "
    "and OData.CSC.Intersects(area=geography'SRID=4326;POLYGON(({ring}))')"
)


def _ring(area: dict[str, Any]) -> str:
    rings = area.get("coordinates")
    if area.get("type") != "Polygon" or not isinstance(rings, list) or len(rings) != 1:
        raise ValueError("Expected a single-ring GeoJSON study polygon")
    points = rings[0]
    if not isinstance(points, list) or len(points) < 4 or points[0] != points[-1]:
        raise ValueError("Expected a closed study polygon")
    pairs = []
    for point in points:
        if not isinstance(point, (tuple, list)) or len(point) != 2:
            raise ValueError("Expected longitude and latitude")
        for value, bound in zip(point, (180, 90)):
            if type(value) not in (float, int) or not -bound <= value <= bound:
                raise ValueError("Invalid study polygon coordinate")
        pairs.append(f"{point[0]} {point[1]}")
    if len(set(pairs)) < 3:
        raise ValueError("Degenerate study polygon")
    return ",".join(pairs)


def catalogue_urls(days: list[date], area: dict[str, Any]) -> list[str]:
    """Merge adjacent UTC days into half-open windows of at most a week."""
    if any(type(day) is not date for day in days):
        raise ValueError("Expected UTC calendar dates")
    ring = _ring(area)
    windows: list[tuple[date, date]] = []
    for day in sorted(set(days)):
        if windows and day == windows[-1][1] and day - windows[-1][0] < _SPAN:
            windows[-1] = (windows[-1][0], day + _DAY)
        else:
            windows.append((day, day + _DAY))
    urls = []
    for start, end in windows:
        query = _FILTER.format(start=start, end=end, ring=ring)
        urls.append(
            CATALOGUE + "?" + urlencode({"$filter": query, **_OPTIONS}, safe="$")
        )
    return urls


def voyage_url(days: list[date], area: dict[str, Any]) -> str:
    """One search per voyage. Bound both ends of the indexed start field."""
    if not days or any(type(day) is not date for day in days):
        raise ValueError("Missing or invalid voyage dates")
    start, end = min(days), max(days) + _DAY
    if end - start > _VOYAGE_SPAN:
        raise ValueError("Voyage window exceeds 35 days")
    if end - start <= _SPAN and len(set(days)) == (end - start).days:
        return catalogue_urls(days, area)[0]
    query = _FILTER.format(start=start, end=end, ring=_ring(area))
    # An IW GRDH slice lasts seconds. A day of padding includes slices
    # crossing midnight without scanning years of earlier product starts.
    query += f" and ContentDate/Start ge {start - _DAY}T00:00:00.000Z"
    return (
        CATALOGUE
        + "?"
        + urlencode({"$filter": query, **_OPTIONS, "$top": "1000"}, safe="$")
    )


def _params(url: str) -> dict[str, str]:
    if not isinstance(url, str) or not url.startswith(CATALOGUE + "?") or "#" in url:
        raise ValueError("Unexpected catalogue endpoint")
    pairs = parse_qsl(url.split("?", 1)[1], strict_parsing=True, max_num_fields=5)
    if len(dict(pairs)) != len(pairs):
        raise ValueError("Duplicate catalogue parameter")
    return dict(pairs)


def _interval(params: dict[str, str]) -> tuple[datetime, datetime]:
    query = params.get("$filter", "")
    days = re.findall(r"\d{4}-\d{2}-\d{2}", query)
    ring = re.search(r"POLYGON\(\(([-+.,eE0-9 ]+)\)\)", query)
    if len(days) not in (2, 3) or not ring:
        raise ValueError("Invalid catalogue query")
    expected = _FILTER.format(start=days[0], end=days[1], ring=ring[1])
    start, end = (
        datetime.fromisoformat(d).replace(tzinfo=timezone.utc) for d in days[:2]
    )
    options = _OPTIONS
    span = _SPAN
    if len(days) == 3:
        expected += f" and ContentDate/Start ge {start.date() - _DAY}T00:00:00.000Z"
        options = {**_OPTIONS, "$top": "1000"}
        span = _VOYAGE_SPAN
    if (
        params != {"$filter": expected, **options}
        or not start < end
        or end - start > span
    ):
        raise ValueError("Unexpected catalogue filters or interval")
    return start, end


def _identity(item: Any, start: datetime, end: datetime) -> str:
    if not isinstance(item, dict):
        raise ValueError("Expected a catalogue product")
    name = item.get("Name")
    collection = item.get("Collection", {"Name": "SENTINEL-1"})
    if (
        not isinstance(name, str)
        or not re.match(r"S1[A-D]_IW_GRDH_1S[DS][HV]_", name)
        or not native_acquisition_group(name)
        or not isinstance(collection, dict)
        or collection.get("Name") != "SENTINEL-1"
    ):
        raise ValueError("Unexpected Sentinel-1 collection or product")
    dates = item.get("ContentDate")
    if not isinstance(dates, dict):
        raise ValueError("Missing acquisition interval")
    a, b = parse_utc(dates.get("Start")), parse_utc(dates.get("End"))
    if not a or not b or a >= b or b - a > _DAY or a >= end or b <= start:
        raise ValueError("Invalid or out-of-window acquisition interval")
    for stamp, instant in zip(name.split("_")[4:6], (a, b)):
        named = datetime.fromisoformat(stamp).replace(tzinfo=timezone.utc)
        if abs((named - instant).total_seconds()) >= 1:
            raise ValueError("Acquisition interval conflicts with product name")
    return product_id(item.get("Id"))  # type: ignore[arg-type]


def fetch_catalogue(url: str, fetch: Callable[[str], bytes]) -> list[dict[str, Any]]:
    """Return all products or fail. Never fetch a server-supplied URL directly."""
    params = _params(url)
    start, end = _interval(params)
    products: dict[str, dict[str, Any]] = {}
    total = None
    target = url
    for _ in range(_MAX_PAGES):
        page = json.loads(fetch(target))
        if not isinstance(page, dict) or not isinstance(page.get("value"), list):
            raise ValueError("Invalid catalogue page")
        rows = page["value"]
        count = page.get("@odata.count", page.get("@OData.count", total))
        if (
            type(count) is not int
            or not 0 <= count <= _MAX_PAGES * _TOP
            or (total is not None and count != total)
            or len(rows) > int(params["$top"])
        ):
            raise ValueError("Missing, inconsistent or excessive catalogue count")
        total = count
        for row in rows:
            uid = _identity(row, start, end)
            if uid in products:
                if row != products[uid]:
                    raise ValueError("Conflicting catalogue metadata for one UUID")
                raise ValueError("Repeated UUID in catalogue pagination")
            products[uid] = row
        link = page.get("@odata.nextLink", page.get("@OData.nextLink"))
        if link is None:
            if len(products) != total:
                raise ValueError("Incomplete catalogue result")
            return list(products.values())
        if not rows or len(products) >= total:
            raise ValueError("Inconsistent catalogue continuation")
        skip = str(len(products))
        if _params(link) != {**params, "$skip": skip}:
            raise ValueError("Unexpected catalogue continuation filters or offset")
        target = f"{url}&$skip={skip}"
    raise ValueError("Exceeded catalogue pagination limit")
