"""Phase 8G-B offline commitments, isolation and native support estimates."""

from __future__ import annotations

import json
from typing import Any

import pytest
from shapely import STRtree
from shapely.geometry import Point, box, mapping

from agents import hh_hv_development as dev
from agents import phase8ga
from agents import phase8gb as study
from agents import phase8gb_screen as screen
from agents.artifacts import digest

Row = dict[str, Any]


def test_public_replay_never_opens_grids(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        pytest.fail("private inputs or detector used on public replay")

    for module, name in (
        (study, "_land"),
        (dev, "_prepare"),
        (dev, "_measure"),
        (dev, "detect"),
        (screen, "screen"),
    ):
        monkeypatch.setattr(module, name, fail)
    receipt = json.loads(study.RECEIPT.read_bytes())
    receipt.pop("local")
    assert digest(study.report()) == digest(receipt)
    design = receipt["public"]["design"]
    assert design["combined"]["block_sizes"] == [2, 2, 4, 4, 6]
    assert design["by_band_pair"]["hh/hv"]["short_of_five"] == 1
    assert design["by_band_pair"]["vv/vh"]["short_of_five"] == 3
    assert not receipt["public"]["eligible_for_fresh_test"]
    assert not receipt["public"]["regional_scoring"]


def test_design_rejects_reused_pass_and_close_geography() -> None:
    inputs = phase8ga._inventory()
    primary = phase8ga._benchmark(inputs)[1]
    transfer = [
        r for r in phase8ga._reserved(inputs)[1] if r["collection"] == phase8ga.TRANSFER
    ]
    row = next(r for r in transfer if r["split"] == "validation")
    primary[0]["geometry"] = row["geometry"]
    with pytest.raises(ValueError, match="separation"):
        study._design(primary, transfer, 10000)
    primary[0]["acquisition_group"] = row["acquisition_group"]
    with pytest.raises(ValueError, match="acquisition"):
        study._design(primary, transfer, 10000)


def test_half_pixel_edges_and_land_intersection(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def locate(xml: bytes, row: int, col: int) -> tuple[float, float]:
        return -55 + col / 10000, 50 + row / 10000

    monkeypatch.setattr(study, "locate", locate)
    outer, core = (study._grid_polygon(b"", [100, 200, 512, 512], k) for k in (0, 30))
    assert outer.bounds[1] == pytest.approx(50 + 199.5 / 10000, abs=1e-10)
    assert outer.bounds[0] == pytest.approx(-55 + 99.5 / 10000, abs=1e-10)
    assert core.area / outer.area == pytest.approx((452 / 512) ** 2)
    mask = box(-55, 49, core.bounds[0], 51)
    full, inner = study._water(outer, core, STRtree([mask, mask]))
    assert full < study._area(outer)
    assert inner == pytest.approx(study._area(core))
    with pytest.raises(ValueError, match="outside"):
        study._water(core, outer, STRtree([]))
    with pytest.raises(ValueError, match="water"):
        study._water(outer, core, STRtree([outer]))


def test_scene_and_storage_guards() -> None:
    large = box(-200000, -200000, 200000, 200000)
    guard = screen._Guards(
        {"S1A_123456"},
        {"aa00"},
        box(1, 1, 2, 2),
        STRtree([Point(0, 0)]),
        STRtree([Point(100000, 0)]),
        large,
    )
    p = {
        "Id": "cc",
        "GeoFootprint": mapping(box(0, 0, 1, 1)),
        "Name": (
            "S1A_IW_GRDH_1SDH_20260201T010101_20260201T010126_"
            "123456_AAAAAA_1111.SAFE"
        ),
    }
    assert guard.scene(p) == "prior_pass"
    guard.orbits.clear()
    assert (
        guard.scene(dict(p, catalogue_aliases=[p, {"Id": "AA-00"}])) == "prior_metadata"
    )
    assert guard.scene(p) == "held_scene_overlap"
    assert guard.location(Point(180000, 0), large) == "swath_edge"
    assert guard.location(Point(30000, 0), large) == "protected_area"
    assert guard.location(Point(50000, 0), large) == "previous_window"
    assert guard.location(Point(40000, 0), large) == ""


def test_shortlist_excludes_repeat_orbit_and_nearby_sites() -> None:
    def lead(lon: float, group: str, cells: int, zone: str = "coastal") -> Row:
        return dict(
            center_lon_lat=[lon, 54], group=group, ice_cells=cells, cells=10, zone=zone
        )

    rows = [
        lead(-59, "S1A_000001_ABCDEF", 10),
        lead(-59.1, "S1C_000002_ABCABC", 9),
        lead(-56, "S1A_000001_FFFFFF", 8),
        lead(-57, "S1A_000003_111111", 7),
        lead(-55, "S1C_000004_222222", 6),
        lead(-57.2, "S1A_000005_333333", 8, "offshore"),
        lead(-53, "S1C_000006_444444", 5, "offshore"),
    ]
    assert (
        screen._select(rows)
        == screen._select(rows[::-1])
        == [rows[i] for i in (0, 3, 6)]
    )


def test_local_commitment_and_publication_boundary() -> None:
    local = json.loads(study.RECEIPT.read_bytes())["local"]
    assert (
        digest(local)
        == "4a0e48a5fe7f1364bf52bebaaaa4d12ecabe3700b48b990b1f477adc8b9614cc"
    )
    for private in ("center_lon_lat", ".SAFE", "mmsi", "source_order", "data/", "G:/"):
        assert private not in json.dumps(local)
    traffic = local["search"]["traffic"]
    assert sum(traffic["first_rejections"].values()) == traffic["bracketed_supports"]
    assert not traffic["small_vessel_confirmations"]
    ice = local["search"]["ice"]
    assert ice["selected_by_zone"] == {"coastal": 2, "offshore": 2}
    assert ice["slices"] == ice["slices_screened"] + sum(
        ice["slice_rejections"].values()
    )
    assert ice["valid_radar_water_km2"] is None and not ice["area_reference_complete"]
    stats = local["transfer"]["estimated_water"]
    assert stats["overall"]["ice_cells"] == 0
    assert all(0 < r["fraction"] < 0.9 for r in stats.values())
    assert local["review_packet"]["labels_admitted"] == 0
