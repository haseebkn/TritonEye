"""Synthetic navigation and catalogue slices. No satellite or network I/O."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from agents.ais_validation import utc_string
from agents.public_tracks import Fix
from agents.track_geometry import distance_m
from agents.voyage_overlap import screen

BASE = datetime(2025, 8, 2, 23, 55, tzinfo=UTC)


def box(
    west: float, east: float, south: float = 47, north: float = 49
) -> dict[str, Any]:
    ring = [[west, south], [east, south], [east, north], [west, north], [west, south]]
    return {"type": "Polygon", "coordinates": [ring]}


AREA = box(-57, -50, 46, 50)


def fix(seconds: int, lon: float = -53.25, lat: float = 48.125) -> Fix:
    return Fix(BASE + timedelta(seconds=seconds), lon, lat)


def product(
    idx: int = 1,
    start: float = 290,
    end: float = 310,
    pol: str = "DV",
    take: str = "008EFD",
    footprint: dict[str, Any] | None = None,
) -> dict[str, Any]:
    a, b = (BASE + timedelta(seconds=s) for s in (start, end))
    return {
        "Id": str(UUID(int=idx)),
        "Name": (
            f"S1D_IW_GRDH_1S{pol}_{a:%Y%m%dT%H%M%S}_{b:%Y%m%dT%H%M%S}_"
            f"004769_{take}_5767.SAFE"
        ),
        "ContentDate": {"Start": utc_string(a), "End": utc_string(b)},
        "GeoFootprint": footprint if footprint is not None else box(-54, -52),
    }


def test_midpoint_across_utc_midnight_and_conservative_motion_allowance() -> None:
    before, after = fix(0, -53.26, 48.12), fix(600, -53.22, 48.14)
    scene = product(start=289.5, end=310.5)
    summary, rows = screen([before, after], [scene], AREA)
    assert len(rows) == summary["interior"] == 1
    row = rows[0]
    assert row["midpoint_utc"] == "2025-08-03T00:00:00Z"
    assert row["lon"] == pytest.approx(-53.24)
    assert row["lat"] == pytest.approx(48.13)
    assert row["bracket_seconds"] == 600
    movement = distance_m(before.lon, before.lat, -53.24, 48.13)
    assert row["movement_buffer_m"] == pytest.approx(15 * (300 + 10.5 + 60) + movement)
    assert row["boundary_distance_m"] > row["movement_buffer_m"]
    assert row["product_id"] == scene["Id"]
    assert row["classification"] == "interior"
    assert row["acquisition_group"] == "S1D_004769_008EFD"
    aggregate = json.dumps(summary, allow_nan=False)
    for private in [scene["Id"], scene["Name"], "008EFD", "2025", "-53", "48.13"]:
        assert private not in aggregate


def test_polarizations_and_adjacent_slices_count_physical_datatakes() -> None:
    products = [
        product(),
        product(2, 310, 335, footprint=box(-53.25, -52)),
        product(3, pol="DH", take="008EFE", footprint=box(-53.24, -52)),
        product(4, pol="SH", take="008EFF", footprint=box(-52, -51)),
        product(5, pol="SV", take="008F00"),
    ]
    summary, rows = screen([fix(0), fix(600)], products, AREA)
    assert summary["slices"] == 5
    assert summary["datatakes"] == 4
    assert summary["candidate_slices"] == len(rows) == 4
    assert summary["candidate_datatakes"] == 3
    assert summary["excluded"]["outside_footprint"] == 1
    pol = summary["by_polarization"]
    assert pol["VV/VH"]["interior"] == pol["VV/VH"]["uncertain_edge"] == 1
    assert pol["VV/VH"]["candidate_datatakes"] == 1
    assert pol["HH/HV"]["possible_edge"] == 1
    assert pol["single"]["slices"] == 2
    assert pol["single"]["candidate_slices"] == 1
    assert [row["classification"] for row in rows] == [
        "interior",
        "uncertain_edge",
        "possible_edge",
        "interior",
    ]


def test_uneven_bracket_uses_the_nearer_later_fix() -> None:
    fixes = [fix(0, -53.28), fix(600, -53.22)]
    _, rows = screen(fixes, [product(start=490, end=510)], AREA)
    assert rows[0]["lon"] == pytest.approx(-53.23)
    offset = distance_m(-53.23, 48.125, -53.22, 48.125)
    assert rows[0]["movement_buffer_m"] == pytest.approx(15 * 170 + offset)


def test_interior_of_hole_and_region_exclusion_are_respected() -> None:
    footprint = box(-54, -52)
    footprint["coordinates"].extend(box(-53.5, -53, 48, 48.5)["coordinates"])
    summary, rows = screen([fix(0), fix(600)], [product(footprint=footprint)], AREA)
    assert not rows
    assert summary["excluded"]["outside_footprint"] == 1
    summary, rows = screen([fix(0), fix(600)], [product()], box(-53.249, -52))
    assert not rows
    assert summary["excluded"]["outside_region"] == 1


@pytest.mark.parametrize(
    "fixes,reason",
    [
        ([], "no_bracket"),
        ([fix(300)], "no_bracket"),
        ([fix(291), fix(600)], "no_bracket"),
        ([fix(0), fix(309)], "no_bracket"),
        ([fix(0), fix(721)], "gap"),
        ([fix(0), fix(600, -54)], "speed"),
        # A measured midpoint must not hide unsupported slice edges.
        ([fix(-500), fix(300), fix(600)], "gap"),
        ([fix(0), fix(300), fix(1100)], "gap"),
        ([fix(0, -54), fix(300), fix(600)], "speed"),
        ([fix(0), fix(300), fix(600, -54)], "speed"),
    ],
)
def test_rejects_unsupported_intervals(fixes: list[Fix], reason: str) -> None:
    summary, rows = screen(fixes, [product()], AREA)
    assert rows == []
    assert summary["candidate_slices"] == summary["candidate_datatakes"] == 0
    assert summary["excluded"][reason] == sum(summary["excluded"].values()) == 1


def test_full_support_includes_endpoints_and_exact_twelve_minute_gaps() -> None:
    summary, rows = screen([fix(0), fix(720)], [product()], AREA)
    assert summary["candidate_slices"] == 1
    assert rows[0]["bracket_seconds"] == 720
    fixes = [fix(-1000), fix(290), fix(300), fix(310), fix(2000)]
    summary, rows = screen(fixes, [product()], AREA)
    assert summary["interior"] == 1
    assert rows[0]["bracket_seconds"] == 0
    assert rows[0]["movement_buffer_m"] == 1050


@pytest.mark.parametrize(
    "fixes",
    [[fix(0), fix(0)], [fix(600), fix(0)], [Fix(datetime(2025, 8, 1), -53, 48)]],
)
def test_ambiguous_navigation_order_rejected(fixes: list[Fix]) -> None:
    with pytest.raises(ValueError, match="timestamps"):
        screen(fixes, [product()], AREA)


def test_bad_geometry_and_intervals_fail_even_if_no_bracket() -> None:
    broken = box(-54, -52)
    broken["coordinates"][0].pop()
    with pytest.raises(ValueError):
        screen([], [product(footprint=broken)], AREA)
    with pytest.raises(ValueError):
        screen([], [], broken)
    with pytest.raises(ValueError, match="interval"):
        screen([], [product(start=310, end=300)], AREA)
