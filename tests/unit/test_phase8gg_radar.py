"""Synthetic public catalogue pages. No satellite products or private windows."""

from __future__ import annotations

from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase8gg_radar as radar
from agents.phase8ge_optical import DAYS

Row = dict[str, Any]
NAME = radar.COLLECTIONS[0]
DAY = DAYS[0]
URL = radar.query(NAME, DAY)
TIME = DAY + "T12:00:"


def product() -> Row:
    return dict(
        id="example",
        type="Feature",
        collection=NAME,
        geometry=mapping(box(-59, 54, -57, 56)),
        properties=dict(
            datetime=TIME + "00Z",
            start_datetime=TIME + "00Z",
            end_datetime=TIME + "10Z",
        ),
    )


def chain() -> list[Row]:
    cursor = URL + "&page_token=dGVzdA"
    return [
        dict(
            type="FeatureCollection",
            features=[product()],
            numberReturned=1,
            links=[dict(rel="self", href=URL), dict(rel="next", href=cursor)],
        ),
        dict(
            type="FeatureCollection",
            features=[],
            numberReturned=0,
            links=[dict(rel="self", href=cursor)],
        ),
    ]


def test_empty_and_complete_chains() -> None:
    pages = chain()
    assert radar._chain(NAME, DAY, pages) == [product()]
    pages[1]["links"][0]["href"] = URL
    assert not radar._chain(NAME, DAY, pages[1:])
    with pytest.raises(ValueError):
        radar.query(NAME, "2026-01-01")


@pytest.mark.parametrize(
    "change",
    [
        "absent",
        "truncated",
        "wrong_query",
        "switched",
        "count",
        "repeated",
        "loop",
        "extra",
    ],
)
def test_incomplete_pages(change: str) -> None:
    pages = chain()
    if change == "absent":
        pages = []
    elif change == "truncated":
        pages.pop()
    elif change == "wrong_query":
        pages[0]["links"][1]["href"] = pages[1]["links"][0]["href"] = (
            "https://example.org/"
        )
    elif change == "switched":
        pages[1]["links"][0]["href"] += "more"
    elif change == "count":
        pages[0]["numberReturned"] = 2
    elif change == "repeated":
        pages[0]["features"].append(product())
        pages[0]["numberReturned"] = 2
    elif change == "loop":
        pages[1]["links"].append(pages[0]["links"][1])
    else:
        pages.append(pages[-1])
    with pytest.raises(ValueError):
        radar._chain(NAME, DAY, pages)


@pytest.mark.parametrize(
    "change", ["clock", "naive", "day", "point", "outside", "source"]
)
def test_invalid_feature(change: str) -> None:
    pages = chain()
    item = pages[0]["features"][0]
    if change == "clock":
        item["properties"]["end_datetime"] = TIME + "00Z"
    elif change == "naive":
        item["properties"]["end_datetime"] = TIME + "10"
    elif change == "day":
        item["properties"]["end_datetime"] = "2026-02-06T00:00:00Z"
    elif change == "point":
        item["geometry"] = dict(type="Point", coordinates=[-58, 55])
    elif change == "outside":
        item["geometry"] = mapping(box(-42, 30, -41, 31))
    else:
        item["collection"] = "rcm-ard"
    with pytest.raises(ValueError, match="footprint"):
        radar._chain(NAME, DAY, pages)


@pytest.mark.parametrize(
    ("stamp", "gap"), [("10Z", 0.0), ("10.000001Z", 0.000001), ("05Z", 0.0)]
)
def test_closed_intervals_and_repeated_products(stamp: str, gap: float) -> None:
    sample = dict(
        id="test",
        first_row_utc=TIME + stamp,
        last_row_utc=TIME + "11Z",
        footprint=mapping(box(-58.75, 54.25, -57.5, 55.25)),
    )
    items = [product(), dict(product(), id="second")]
    result = radar._compare([sample], items)
    assert result["closest_gap_s"] == gap
    assert result["pairs_overlapping_in_time_and_area"] == (2 if not gap else 0)
    assert result["windows_fully_enclosed"] == result["distinct_time_intervals"] == 1
    edge = dict(sample, footprint=mapping(box(-57, 54, -56, 55)))
    assert radar._compare([edge], items)["closest_gap_s"] is None
    assert (
        radar._compare(
            [
                dict(
                    sample,
                    first_row_utc=DAY + "T11:59:58Z",
                    last_row_utc=DAY + "T11:59:59Z",
                )
            ],
            items,
        )["closest_gap_s"]
        == 1.0
    )


def test_changed_inputs(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="windows"):
        radar.screen([], tmp_path)
    with pytest.raises(ValueError, match="inventory"):
        radar._catalogue(tmp_path)
    for i in range(21):
        (tmp_path / f"{i}.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="metadata"):
        radar._catalogue(tmp_path)


def test_plan_scope(monkeypatch: pytest.MonkeyPatch) -> None:
    raw = b"UTC_STRT,UTC_END\n2026-02-04T23:59:59,2026-02-05T00:00:01\n"
    with pytest.raises(ValueError, match="plans"):
        radar._plans(raw)
    monkeypatch.setattr(radar, "PLANS", sha256(raw).hexdigest())
    assert radar._plans(raw)["records_spanning_target_days"] == 1
