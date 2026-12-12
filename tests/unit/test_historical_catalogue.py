import json
from datetime import date, datetime, timedelta
from typing import Any
from urllib.parse import unquote_plus
from uuid import UUID

import pytest

from agents.historical_catalogue import catalogue_urls, fetch_catalogue, voyage_url

AREA = {
    "type": "Polygon",
    "coordinates": [[[-60, 45], [-45, 45], [-45, 55], [-60, 45]]],
}
DAY = date(2026, 1, 1)
URL = catalogue_urls([DAY], AREA)[0]
ITEM = {
    "Id": "f206d019-17c1-4eb8-a837-1731c83619cd",
    "Name": "S1D_IW_GRDH_1SDH_20251231T235950_20260101T000015_005097_009A62_AAAA.SAFE",
    "ContentDate": {"Start": "2025-12-31T23:59:50.6Z", "End": "2026-01-01T00:00:15Z"},
}


def _page(**data: Any) -> bytes:
    return json.dumps({"value": [ITEM], "@odata.count": 1, **data}).encode()


def test_dates_are_sorted_merged_bounded_and_preserve_gaps() -> None:
    days = [DAY + timedelta(days=d) for d in [10, 1, 0, 1, 2, 3, 4, 5, 6, 7]]
    urls = [unquote_plus(url) for url in catalogue_urls(days, AREA)]
    assert len(urls) == 3
    for url, (a, b) in zip(urls, [(1, 8), (8, 9), (11, 12)]):
        assert "Collection/Name eq 'SENTINEL-1'" in url
        assert "IW_GRDH" in url and "POLYGON((-60 45,-45 45,-45 55,-60 45))" in url
        assert f"ContentDate/End gt 2026-01-{a:02d}T00:00:00.000Z" in url
        assert f"ContentDate/Start lt 2026-01-{b:02d}T00:00:00.000Z" in url
    assert catalogue_urls([], AREA) == []


def test_short_contiguous_voyage_reuses_week_query() -> None:
    days = [DAY + timedelta(days=d) for d in (6, 0, 0, 1, 2, 3, 4, 5)]
    assert [voyage_url(days, AREA)] == catalogue_urls(days, AREA)


@pytest.mark.parametrize("offsets", [(2, 0, 2), tuple(range(8)), (34, 0)])
def test_voyage_padding_and_midnight_overlap(offsets: tuple[int, ...]) -> None:
    url = voyage_url([DAY + timedelta(days=d) for d in offsets], AREA)
    query = unquote_plus(url)
    end = DAY + timedelta(days=max(offsets) + 1)
    assert "ContentDate/Start ge 2025-12-31T00:00:00.000Z" in query
    assert "ContentDate/End gt 2026-01-01T00:00:00.000Z" in query
    assert f"ContentDate/Start lt {end}T00:00:00.000Z" in query
    assert "$top=1000" in query
    assert fetch_catalogue(url, lambda _: _page()) == [ITEM]


@pytest.mark.parametrize(
    "days", [[], [datetime(2026, 1, 1)], [DAY, DAY + timedelta(days=35)]]
)
def test_invalid_or_overlong_voyages_are_rejected(days: list[date]) -> None:
    with pytest.raises(ValueError):
        voyage_url(days, AREA)


@pytest.mark.parametrize(
    ("original", "replacement"),
    [
        ("2025-12-31", "2025-12-30"),
        ("2026-02-05", "2026-02-06"),
        ("2026-02-05", "2026-01-01"),
        ("$top=1000", "$top=200"),
    ],
)
def test_tampered_voyage_is_rejected_before_fetch(
    original: str, replacement: str
) -> None:
    url = voyage_url([DAY, DAY + timedelta(days=34)], AREA)
    with pytest.raises(ValueError, match="filters or interval"):
        fetch_catalogue(url.replace(original, replacement), lambda _: pytest.fail())


def test_voyage_uses_larger_page_limit_without_relaxing_week_queries() -> None:
    rows = [{**ITEM, "Id": str(UUID(int=i))} for i in range(1, 1001)]
    page = _page(**{"value": rows, "@odata.count": len(rows)})
    voyage = voyage_url([DAY, DAY + timedelta(days=7)], AREA)
    assert fetch_catalogue(voyage, lambda _: page) == rows
    with pytest.raises(ValueError, match="catalogue count"):
        fetch_catalogue(URL, lambda _: page)


def test_impossibly_long_slice_cannot_bypass_voyage_start_bound() -> None:
    item = {
        **ITEM,
        "Name": str(ITEM["Name"]).replace("20251231", "20251230"),
        "ContentDate": {"Start": "2025-12-30T23:59:50Z", "End": "2026-01-01T00:00:15Z"},
    }
    voyage = voyage_url([DAY, DAY + timedelta(days=7)], AREA)
    with pytest.raises(ValueError):
        fetch_catalogue(voyage, lambda _: _page(value=[item]))


def test_slice_starting_at_exclusive_voyage_end_is_outside() -> None:
    item = {
        **ITEM,
        "Name": "S1D_IW_GRDH_1SDH_20260109T000000_20260109T000025_005097_009A62_AAAA",
        "ContentDate": {"Start": "2026-01-09T00:00:00Z", "End": "2026-01-09T00:00:25Z"},
    }
    voyage = voyage_url([DAY, DAY + timedelta(days=7)], AREA)
    with pytest.raises(ValueError, match="interval"):
        fetch_catalogue(voyage, lambda _: _page(value=[item]))


def test_no_unvalidated_geometry_is_interpolated() -> None:
    for coordinate in (float("nan"), 181, "1')", True):
        ring = [[0, 0], [coordinate, 1], [1, 0], [0, 0]]
        with pytest.raises(ValueError):
            catalogue_urls([DAY], {**AREA, "coordinates": [ring]})


def test_midnight_and_continuation() -> None:
    other = {**ITEM, "Id": "d33412f7-f942-4d39-8436-2c92ef563127"}
    follow = URL + "&$skip=1"
    pages = {
        URL: _page(**{"@odata.count": 2, "@OData.nextLink": follow}),
        follow: _page(**{"@odata.count": 2, "value": [other]}),
    }
    assert fetch_catalogue(URL, pages.__getitem__) == [ITEM, other]
    assert (
        fetch_catalogue(URL, lambda _: _page(**{"@odata.count": 0, "value": []})) == []
    )


@pytest.mark.parametrize(
    "next_link",
    [
        "https://example.org/",
        URL,
        URL + "&$skip=0",
        URL + "&$skip=2",
        URL.replace("SENTINEL-1", "SENTINEL-2") + "&$skip=1",
        URL.replace("/Products", "/DeletedProducts") + "&$skip=1",
        URL.replace("https:", "http:") + "&$skip=1",
    ],
)
def test_foreign_drifting_or_cyclic_links_are_never_fetched(next_link: str) -> None:
    pages = {URL: _page(**{"@odata.count": 2, "@odata.nextLink": next_link})}
    with pytest.raises(ValueError):
        fetch_catalogue(URL, pages.__getitem__)


@pytest.mark.parametrize(
    "body",
    [
        b"{}",
        b'{"value":[]}',
        _page(**{"@odata.count": 2}),
        _page(**{"@odata.count": 10001}),
        _page(**{"@odata.count": True}),
        _page(value=[{**ITEM, "Id": "invalid"}]),
        _page(value=[{**ITEM, "Collection": {"Name": "SENTINEL-2"}}]),
        _page(value=[{**ITEM, "Name": "S1D_EW_GRDH_invalid"}]),
        _page(
            value=[
                {
                    **ITEM,
                    "ContentDate": {
                        "Start": "2025-12-31T23:59:50Z",
                        "End": "2026-01-01T00:00:00Z",
                    },
                }
            ]
        ),
        _page(
            value=[
                {
                    **ITEM,
                    "ContentDate": {
                        "Start": "2026-01-01T00:01:00Z",
                        "End": "2026-01-01T00:00:15Z",
                    },
                }
            ]
        ),
        _page(
            value=[
                {
                    **ITEM,
                    "ContentDate": {
                        "Start": "2025-12-31T23:59:50",
                        "End": "2026-01-01T00:00:15Z",
                    },
                }
            ]
        ),
    ],
)
def test_invalid_results_do_not_become_empty_catalogues(body: bytes) -> None:
    with pytest.raises(ValueError):
        fetch_catalogue(URL, lambda _: body)


def test_conflicting_uuid_across_pages() -> None:
    follow = URL + "&$skip=1"
    changed = {**ITEM, "Checksum": ["different"]}
    pages = {
        URL: _page(**{"@odata.count": 2, "@odata.nextLink": follow}),
        follow: _page(**{"@odata.count": 2, "value": [changed]}),
    }
    with pytest.raises(ValueError, match="Conflicting"):
        fetch_catalogue(URL, pages.__getitem__)
