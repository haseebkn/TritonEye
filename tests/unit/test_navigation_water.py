"""Offshore metadata tests use synthetic, tiny vector polygons only."""

import hashlib
import json
import math
import struct
from pathlib import Path

import pytest

from agents import navigation_water as water


def _polygon(index: int, west: float, south: float) -> bytes:
    east, north = west + 0.1, south + 0.1
    points = [(west, south), (west, north), (east, north), (east, south)]
    body = struct.pack("<i4d3i", 5, west, south, east, north, 1, 5, 0)
    body += b"".join(struct.pack("<dd", *p) for p in points + [points[0]])
    return struct.pack(">ii", index, len(body) // 2) + body


@pytest.fixture
def polygons(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    shp = tmp_path / "land.shp"
    records = _polygon(1, -57.0, 53.0) + _polygon(2, -54.0, 55.0)
    header = bytearray(100)
    struct.pack_into(">i", header, 0, 9994)
    struct.pack_into(">i", header, 24, (100 + len(records)) // 2)
    struct.pack_into("<ii4d", header, 28, 1000, 5, -57, 53, -53.9, 55.1)
    shp.write_bytes(header + records)
    shp.with_suffix(".prj").write_bytes(b"fixture")
    monkeypatch.setattr(water, "_LAND", shp)
    monkeypatch.setattr(water, "_POLYGONS", 2)
    monkeypatch.setattr(
        water, "_LAND_SHA", hashlib.sha256(shp.read_bytes()).hexdigest()
    )
    monkeypatch.setattr(water, "_PRJ_SHA", hashlib.sha256(b"fixture").hexdigest())
    return shp


def test_disk_clear_of_all_envelopes(polygons: Path) -> None:
    result = water.check_water(-54.5, 55.0, 5000)
    assert result["water_eligible"] and result["physical_surface"] == "water"
    assert 25_000 < result["window_shore_clearance_lower_bound_m"] < 27_000
    assert result["coastal_buffer_m"] == 300
    assert result["infrastructure_radius_m"] == 500
    assert result["fixed_installations_screened"] == 2
    assert result["shoreline"]["polygons_checked"] == 2
    assert not result["operational_alert"]
    assert "-54.5" not in json.dumps(result, allow_nan=False)


@pytest.mark.parametrize("x", [-54.0, -53.99, -54.01])
def test_intersecting_or_containing_envelope_is_inconclusive(
    polygons: Path, x: float
) -> None:
    result = water.check_water(x, 55, 5000)
    assert not result["water_eligible"]
    assert result["physical_surface"] == "unknown"


def test_coastal_boundary_keeps_physical_class(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(water, "_shore_bound", lambda *_: 5300)
    result = water.check_water(-54.5, 55.0, 5000)
    assert not result["water_eligible"]
    assert result["physical_surface"] == "water"
    assert result["reason"] == "coastal_buffer"


def test_window_near_fixed_site(polygons: Path) -> None:
    site = next(item for item in water.INSTALLATIONS if item["fixed"])
    result = water.check_water(site["lon"], site["lat"] + 0.048, 5000)
    assert not result["water_eligible"] and not result["fixed_reference_clear"]
    assert result["reason"] == "infrastructure_proximity"


@pytest.mark.parametrize("problem", ["shp", "prj", "count", "registry", "infra"])
def test_unverified_reference_stops_screen(
    polygons: Path, monkeypatch: pytest.MonkeyPatch, problem: str
) -> None:
    if problem in {"shp", "prj"}:
        polygons.with_suffix("." + problem).write_bytes(b"changed")
    elif problem == "count":
        monkeypatch.setattr(water, "_POLYGONS", 3)
    elif problem == "registry":
        monkeypatch.setattr(water, "_CONTROL_SHA", "")
    else:
        monkeypatch.setattr(water, "INSTALLATIONS", [])
    with pytest.raises(ValueError):
        water.check_water(-54.5, 55.0, 5000)


@pytest.mark.parametrize(
    "lon,lat,radius",
    [
        (math.inf, 55, 5000),
        (-54, math.nan, 5000),
        (-54, 55, math.inf),
        (-54, 55, 0),
        (-54, 55, -1),
        (-54, 55, True),
        (20, 55, 5000),
        (-61.49, 55, 5000),
    ],
)
def test_invalid_window(lon: float, lat: float, radius: float) -> None:
    with pytest.raises(ValueError):
        water.check_water(lon, lat, radius)
