"""Synthetic discovery tests. No external connections."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents import phase8gh_flights as flights

Row = dict[str, Any]


def _item(id_: str, end: str, n: int) -> Row:
    return {
        "position": n,
        "item": {
            "@id": id_,
            "@type": "Dataset",
            "name": "Observed Sea Ice Charts (GIF Format)",
            "description": "Includes air and ship observations",
            "temporalCoverage": "1970-Jan-1/" + end,
            "dateModified": "2015-02-19",
        },
    }


def test_unknown_end_and_inclusive_boundary() -> None:
    lead = _item("CCIN11838", "Not Defined", 1)
    other = _item("test", "2026-Feb-5", 2)
    page = {"@type": "ItemList", "itemListElement": [lead, other]}
    result = flights._polar([page, page])
    assert result["records"] == 2
    assert result["unknown_end"] == result["known_date_overlaps"] == 1
    assert not result["chart_distribution_listed"]
    other["item"]["temporalCoverage"] = "2012-Feb-7/2012-Feb-6"
    with pytest.raises(ValueError, match="Inverted"):
        flights._polar([page])


def test_new_data_require_screening() -> None:
    lead = _item("CCIN11838", "Not Defined", 1)
    lead["item"]["distribution"] = ["new"]
    with pytest.raises(ValueError, match="availability"):
        flights._polar([{"@type": "ItemList", "itemListElement": [lead]}])
    with pytest.raises(ValueError, match="Incomplete"):
        flights._polar([{"@type": "ItemList", "itemListElement": [lead] * 20}])


@pytest.mark.parametrize("change", ["more", "shifted", "count", "repeated"])
def test_weather_result_integrity(change: str) -> None:
    features = [dict(id=1, properties=dict(title="Flight logs", description="test"))]
    links = [dict(rel="self", href="search")]
    page: Row = dict(
        type="FeatureCollection",
        features=features,
        numberReturned=1,
        numberMatched=1,
        links=links,
    )
    assert flights._weather(page, "search") == (1, 1)
    if change == "more":
        links.append(dict(rel="next", href="extra"))
    elif change == "shifted":
        links[0]["href"] = "another"
    elif change == "count":
        page["numberMatched"] = 2
    else:
        features.append(features[0])
        page["numberMatched"] = page["numberReturned"] = 2
    with pytest.raises(ValueError, match="WIS2"):
        flights._weather(page, "search")


def test_changed_cache(tmp_path: Path) -> None:
    for key in flights.queries():
        (tmp_path / (key + ".json")).write_bytes(b"{}")
    with pytest.raises(ValueError, match="discovery"):
        flights.screen(tmp_path)
