"""Metadata-only negative controls for the regional reference protocol."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Never

import pytest
from shapely.geometry import box, mapping

from agents import phase8ge as study
from agents import phase8ge_border as border
from agents import phase8ge_hulls as hulls
from agents import phase8ge_ice as ice
from agents import phase8ge_optical as optics
from agents import phase8ge_timing as timing

Row = dict[str, Any]


def fail(*args: Any, **kwargs: Any) -> Never:
    pytest.fail("Unexpected private access or coordinator write")


def test_public_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    for obj, field in (
        (study, "_local"),
        (study, "_handoff"),
        (timing, "extract"),
        (study, "publish_once"),
        (border, "prepare"),
    ):
        monkeypatch.setattr(obj, field, fail)
    result = study.report()
    study.verify(result)
    assert "local" not in result
    rules = result["public"]
    assert rules["human_review"] == "pending"
    assert not any(
        rules[k]
        for k in (
            "test_access",
            "regional_scoring",
            "detector_run",
            "independently_measured_water_km2",
        )
    )
    assert rules["border"]["required_area_checks"] == 72
    receipt = json.loads(study.RECEIPT.read_bytes())
    study.verify(receipt)
    local = receipt["local"]
    assert local["ice_patrol"]["distinct_rows"] == 16713
    assert local["optical"]["combined"]["items"] == 145
    assert local["optical"]["combined"]["windows_intersected"] == 1
    assert local["optical"]["combined"]["windows_with_full_footprint"] == 0
    assert local["vessel_size"]["verified_lengths_at_radar_line_time"] == 0
    for group in ("labrador", "transfer"):
        assert local["ice_patrol"][group]["same_day_inside_pairs"] == 0
    receipt["local"]["ice_patrol"]["labels_admitted"] = 1
    with pytest.raises(ValueError, match="reference evidence"):
        study.verify(receipt)


def test_public_rejects_edited_private_aggregate(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    path = tmp_path / "aggregate.json"
    data = json.loads(study.RECEIPT.read_bytes())
    data["local"]["optical"]["independent_area_references"] = 4
    path.write_text(json.dumps(data), encoding="utf-8")
    monkeypatch.setattr(study, "RECEIPT", path)
    with pytest.raises(ValueError, match="receipt"):
        study.verify(study.report())


@pytest.mark.parametrize("status", ["awaiting_readers", "both_bound"])
def test_pending_cannot_write_worklist(
    status: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "_handoff", lambda: "x")
    monkeypatch.setattr(study, "_review", lambda _: {"status": status})
    monkeypatch.setattr(study, "publish_once", fail)
    monkeypatch.setattr(border, "prepare", fail)
    with pytest.raises(ValueError, match="8G-C queue"):
        study.worklist()


def _window() -> Row:
    return dict(
        id="private",
        cohort="labrador",
        first_row_utc="2026-02-05T12:00:00.000000Z",
        last_row_utc="2026-02-05T12:00:00.766000Z",
        footprint=mapping(box(-55, 54, -54.9, 54.1)),
    )


def _item(x: float, stamp: str) -> Row:
    return dict(
        id=str(x),
        type="Feature",
        collection="sentinel-2-l2a",
        properties={"datetime": stamp, "platform": "sentinel-2c"},
        geometry=mapping(box(x, 53, x + 1, 56)),
    )


def test_optical_date_area_boundary_and_time_gap() -> None:
    r = optics._overlaps(
        [_window()],
        [
            _item(-55.95, "2026-02-05T12:00:02.000000Z"),
            _item(-55.5, "2026-02-06T12:00:00.000000Z"),
            _item(-56, "2026-02-05T12:00:00.000000Z"),
        ],
    )
    assert r["windows_intersected"] == 1
    assert r["overlapping_item_window_pairs"] == 1
    assert r["windows_with_full_footprint"] == 0
    assert r["nominal_times_inside_radar_interval"] == 0
    assert r["closest_time_gap_seconds"] == 1.234
    assert r["largest_single_item_footprint_fraction"] == pytest.approx(0.5, abs=0.001)
    full = optics._overlaps([_window()], [_item(-55.5, "2026-02-05T12:00:00.766000Z")])
    assert (
        full["windows_with_full_footprint"]
        == full["nominal_times_inside_radar_interval"]
        == 1
    )
    assert full["closest_time_gap_seconds"] == 0
    assert optics._overlaps([_window()], [])["closest_time_gap_seconds"] is None


def test_optical_results_cannot_be_partial_or_repeated() -> None:
    item = _item(-55.5, "2026-02-05T12:00:00.000000Z")
    page: Row = dict(
        type="FeatureCollection", features=[item], numberMatched=2, numberReturned=1
    )
    with pytest.raises(ValueError, match="Incomplete"):
        optics._items(page, "sentinel-2-l2a", "2026-02-05")
    page.update(features=[item, item], numberReturned=2)
    with pytest.raises(ValueError, match="repeated"):
        optics._items(page, "sentinel-2-l2a", "2026-02-05")
    page.update(features=[item], numberMatched=1, numberReturned=1)
    with pytest.raises(ValueError, match="Unexpected"):
        optics._items(page, "sentinel-2-l2a", "2026-02-06")
    assert optics._items(page, "sentinel-2-l2a", "2026-02-05") == [item]


def test_changed_reference_cache(tmp_path: Path) -> None:
    for name in optics.queries():
        (tmp_path / name).write_text("{}", encoding="utf-8")
    with pytest.raises(ValueError, match="metadata changed"):
        optics._catalogue(tmp_path)
    (tmp_path / "IIP_2025IcebergSeason.csv").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed Ice Patrol"):
        ice.screen([], tmp_path)


def test_old_and_new_ice_dates_and_match_controls() -> None:
    header = ice.HEADER + "\n"
    old = "2025,21,11/3/24,0012,54,-55,SAT-HIGH,L,B,SN1A\n"
    records, count = ice._reports((header + old * 2).encode(), 2025)
    assert count == 1 and len(records) == 1
    assert records[0]["when"].year == 2024
    current = "2026,21,2/5/2026,1200,54.05,-54.95,VIS,L,B,S\n"
    distant = current.replace("54.05", "54.5")
    satellite = current.replace("VIS", "SAT-HIGH")
    older = current.replace("1200", "1000")
    rows, _ = ice._reports(
        (header + current + distant + satellite + older).encode(), 2026
    )
    r = ice._cohort([_window()], rows)
    assert r["same_day_pairs"] == 4
    assert r["same_day_inside_pairs"] == 3
    assert r["inside_matching_minute_pairs"] == r["within_hour_and_3900m_pairs"] == 2
    assert r["visual_or_radar_visual_subset"] == 1
    assert "labels" not in r
    with pytest.raises(ValueError):
        ice._reports((header + current.replace("-54.95", "54.95")).encode(), 2026)
    with pytest.raises(ValueError):
        ice._reports((header + current.replace("1200", "2460")).encode(), 2026)


def test_no_calendar_substitution() -> None:
    with pytest.raises(ValueError, match="coincident"):
        hulls._coincident([_window()], {"2025-01-06"})
    with pytest.raises(ValueError, match="four frozen"):
        optics.screen([_window()])
