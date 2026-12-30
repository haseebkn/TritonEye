"""Phase 9B selection and integrity checks without private files or imagery."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import Point, box

from agents import hh_hv_shoreline as shore
from agents import phase8gb_screen as screen
from agents import phase9b as study
from agents import phase9b_inventory as inventory
from agents import phase9b_native as native
from agents import phase9b_sample as sample
from agents.artifacts import digest


def _visits(n: int = 5) -> list[dict[str, Any]]:
    return [
        dict(
            acquisition_group=f"pass{i}",
            geographic_group=f"site{i}",
            zone="offshore",
            context=dict(ice_cells=0),
            water=dict(core_m2=10e6, full_m2=20e6),
        )
        for i in range(n)
    ]


def test_supply_needs_five_connected_blocks_and_enough_core_water() -> None:
    rows = _visits(6)
    rows[1]["geographic_group"] = "site0"
    assert sample.qualify(rows)["blocks"] == 5
    assert sample.qualify(rows)["planned_windows"] == 6
    rows[2]["acquisition_group"] = "pass1"
    result = sample.qualify(rows)
    assert result["blocks"] == 4
    assert result["planned_windows"] == 0
    assert result["status"] == "insufficient_supply"


def test_area_gate_uses_full_precision_and_excludes_context() -> None:
    rows = _visits()
    limit = math.log(60) / 0.1
    rows[0]["water"]["core_m2"] = (limit - 40) * 1e6
    assert sample.qualify(rows)["status"] == "eligible"
    rows[0]["water"]["core_m2"] -= 0.001
    assert sample.qualify(rows)["status"] == "insufficient_supply"


def test_grid_order_and_boundaries() -> None:
    assert sample.grid(box(0, 0, 1.5, 0.75), False) == [
        (0.5, 0.25),
        (1.0, 0.25),
        (0.5, 0.5),
        (1.0, 0.5),
    ]
    winter = sample.grid(box(-61, 51, -52, 60), True)
    assert len(winter) == 29**2
    assert winter[:2] == [(-60, 52), (-59.75, 52)]
    assert winter[-1] == (-53, 59)


def test_spacing_and_orbit_are_strict(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(screen, "_point", Point)
    lead = dict(orbit="a", lon_lat=[0, 0])
    assert sample._separation(lead, [("a", Point(80000, 0))]) == "same_pass"
    assert sample._separation(lead, [("b", Point(50000, 0))]) == "within_50_km"
    assert sample._separation(lead, [("b", Point(50001, 0))]) == ""


def test_snap_native_line_and_sample(monkeypatch: pytest.MonkeyPatch) -> None:
    def locate(_: bytes, line: int, col: int) -> tuple[float, float]:
        return -55 + col * 0.0001, 52 + line * 0.00009

    monkeypatch.setattr(shore, "_grid", lambda _: ([0, 64], [0, 64], {}))
    monkeypatch.setattr(shore, "locate", locate)
    assert native.nearest(b"", *locate(b"", 37, 12)) == (12, 37, 0.0)
    with pytest.raises(native.IneligibleError, match="unresolved_grid"):
        native.nearest(b"", -54, 51)
    monkeypatch.setattr(shore, "locate", lambda *_: (-55, 52))
    assert native.nearest(b"", -55, 52) == (0, 0, 0.0)


def test_metadata_only_archive(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(inventory, "ROOT", tmp_path.resolve())
    folder = tmp_path / "archive/pass/product"
    for name in ["annotation/iw-hh.xml", "directory/iw-hv/0-8.bin"]:
        file = folder / name
        file.parent.mkdir(parents=True)
        file.touch()
    inventory.check_staging()
    (folder / "measurement").mkdir()
    (folder / "measurement/iw-hh.tiff").touch()
    with pytest.raises(ValueError, match="Unplanned file"):
        inventory.check_staging()


def test_inventory_requires_complete_identical_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(inventory, "ROOT", tmp_path)
    path = tmp_path / "inventory.json"
    names = tmp_path / "denied.json"
    names.write_text('["folder"]', encoding="utf-8")
    row = dict(roots=["folder"], entries=[], unreadable=[])
    monkeypatch.setattr(inventory, "INVENTORY", digest(row))
    path.write_text(json.dumps(row), encoding="utf-8")
    assert inventory._supplement() == row
    names.write_text('["other"]', encoding="utf-8")
    with pytest.raises(ValueError, match="Windows inventory"):
        inventory._supplement()
    names.write_text('["folder"]', encoding="utf-8")
    incomplete = dict(row, unreadable=["folder/unknown"])
    monkeypatch.setattr(inventory, "INVENTORY", digest(incomplete))
    path.write_text(json.dumps(incomplete), encoding="utf-8")
    with pytest.raises(ValueError, match="Windows inventory"):
        inventory._supplement()


def test_freeze_requires_equal_replays(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(study, "PUBLIC", tmp_path / "public.json")
    monkeypatch.setattr(study, "PRIVATE", tmp_path / "private.json")
    report = dict(roster_sha256="sample")
    runs = iter([({"v": 1}, report), ({"v": 2}, report)])
    monkeypatch.setattr(study, "_build", lambda: next(runs))
    with pytest.raises(ValueError, match="differ"):
        study.freeze()
    assert not study.PRIVATE.exists() and not study.PUBLIC.exists()
    study.PUBLIC.write_bytes(b"sealed")
    with pytest.raises(ValueError, match="Already frozen"):
        study.freeze()
    assert study.PUBLIC.read_bytes() == b"sealed"


def test_public_freeze_contains_only_aggregate_evidence() -> None:
    raw = study.PUBLIC.read_text(encoding="utf-8")
    record = json.loads(raw)
    plan = record["plan"]
    assert study.verify() == record["approval_digest"] == digest(plan)
    assert record["approval_digest"] == (
        "5fd31b2f9e8bd54d9717f5234c76107d48e8436886728fedc65c98a055cd9c1b"
    )
    assert plan["layout"]["passes"] == plan["layout"]["blocks"] == 24
    assert plan["selection"]["history"]["inventory"]["remaining_access_gaps"] == 0
    strata = plan["selection"]["strata"]
    assert [strata[k]["planned_windows"] for k in sample.STRATA] == [6, 8, 10]
    assert all(x["core_water_km2"] >= sample.MIN_WATER for x in strata.values())
    assert plan["false_alarms_per_water_km2"] is None
    assert plan["labels_admitted"] == 0
    for key in ("centre_lon_lat", "tile_xy_offset_length", "core_wkb", ".SAFE"):
        assert key not in raw


@pytest.mark.parametrize("reseal", [False, True])
def test_changed_plan_or_imagery_permission_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, reseal: bool
) -> None:
    record = json.loads(study.PUBLIC.read_bytes())
    if reseal:
        record["plan"]["imagery_authorized"] = True
        record["approval_digest"] = digest(record["plan"])
    else:
        record["plan"]["layout"]["passes"] += 1
    monkeypatch.setattr(study, "PUBLIC", tmp_path / "altered.json")
    study.PUBLIC.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(ValueError, match="Changed public freeze"):
        study.verify()
