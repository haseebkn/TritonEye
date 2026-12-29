"""Bounded acquisition and public evidence checks. Never read real imagery."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Never

import pytest
from shapely import STRtree
from shapely.geometry import Point, box

from agents import phase8gb
from agents import phase8gd as study
from agents import phase8gd_labrador as tiles
from agents import phase8gd_plan as plan
from agents import phase8gd_transfer as transfer
from agents.artifacts import digest
from agents.navigation_measurements import Measurement
from agents.public_navigation import _json


def fail(*args: Any, **kwargs: Any) -> Never:
    pytest.fail("Unexpected private or network access")


def test_public_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(plan, "preflight", fail)
    monkeypatch.setattr(study, "_range", fail)
    saved = study._published()
    local = saved.pop("local")
    assert study.report() == saved
    assert not saved["public"]["test_access"]
    assert not saved["public"]["detector_run"]
    assert saved["public"]["independent_readings"] == "pending"
    frozen = json.loads(plan.PLAN.read_bytes())
    assert digest(frozen) == study.READ_PLAN
    assert not frozen["exposure"]["exhaustive_clearance"]
    assert not frozen["exposure"]["fresh_test_eligible"]
    assert local["centres_verified_dn_and_sigma"] == 8
    assert local["tiles"] == sum(frozen[k]["tiles"] for k in ("transfer", "labrador"))
    assert local["compressed_bytes"] == sum(
        frozen[k]["compressed_bytes"] for k in ("transfer", "labrador")
    )
    for k in ("transfer", "labrador"):
        assert local[k]["windows"] == frozen[k]["windows"]
        assert local[k]["acquisitions"] == frozen[k]["passes"]
        assert local[k]["independently_measured_water_km2"] == 0
        assert not local[k]["regional_scoring"]
        assert local[k]["all_strata_meet_processing_target"]
        assert local[k]["valid_context_pixels"] == 572**2 * frozen[k]["windows"]
        assert local[k]["supported_pixels"] == 512**2 * frozen[k]["windows"]
        assert all(
            s["fraction"] == 1.0 and s["supported_water_km2"] == s["water_km2"]
            for s in local[k]["estimated_water"].values()
        )
    assert local["transfer"]["estimated_water"]["overall"]["water_km2"] == 157.6466
    assert local["labrador"]["estimated_water"]["overall"]["water_km2"] == 105.507


def test_modified_coverage_receipt(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = study._published()
    changed["local"]["labrador"]["regional_scoring"] = True
    path = tmp_path / "modified.json"
    path.write_bytes(_json(changed))
    monkeypatch.setattr(study, "RECEIPT", path)
    monkeypatch.setattr(plan, "preflight", fail)
    with pytest.raises(ValueError, match="published coverage"):
        study.report(acquire=True)


def test_changed_plan_stops_before_reads(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    frozen = json.loads(plan.PLAN.read_bytes())
    frozen["transfer"]["tiles"] += 1
    path = tmp_path / "modified.json"
    path.write_text(json.dumps(frozen), encoding="utf-8")
    monkeypatch.setattr(plan, "PLAN", path)
    monkeypatch.setattr(plan, "preflight", fail)
    with pytest.raises(ValueError, match="read plan"):
        study.report(acquire=True)


def test_exact_ranges_and_offline_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(plan, "ROOT", tmp_path)
    obj = Measurement("measurement/iw-hh.tiff", 1000, "a" * 32)
    token = plan.key("product/", obj, 500, 4)
    allowed = {token: 4}
    checksum = hashlib.sha256(b"abcd").hexdigest()
    manifest = digest(
        dict(plan_sha256=study.READ_PLAN, tiles={token: checksum}, grids=[])
    )
    fresh = study._Cache(allowed, True, manifest)
    monkeypatch.setattr(study, "_range", fail)
    with pytest.raises(ValueError, match="Unplanned"):
        fresh.read("other/", obj, 500, 4)
    with pytest.raises(ValueError, match="Unplanned"):
        fresh.read("product/", obj, 501, 4)
    with pytest.raises(ValueError, match="Unplanned"):
        fresh.read("product/", obj, 500, 5)
    with pytest.raises(ValueError, match="Incomplete"):
        fresh.finish([])
    with pytest.raises(FileNotFoundError):
        study._Cache(allowed, False, manifest)
    monkeypatch.setattr(study, "_range", lambda *args: b"abc")
    with pytest.raises(ValueError, match="length"):
        fresh.read("product/", obj, 500, 4)
    assert not fresh.root.exists()
    monkeypatch.setattr(study, "_range", lambda *args: b"abcd")
    assert fresh.read("product/", obj, 500, 4) == b"abcd"
    with pytest.raises(ValueError, match="repeated"):
        fresh.read("product/", obj, 500, 4)
    saved = fresh.finish([])
    monkeypatch.setattr(study, "_range", fail)
    replay = study._Cache(allowed, False, manifest)
    assert replay.read("product/", obj, 500, 4) == b"abcd"
    assert replay.finish([]) == saved
    (fresh.root / (token + ".bin")).write_bytes(b"abce")
    with pytest.raises(ValueError, match="Changed tile"):
        study._Cache(allowed, True, manifest).read("product/", obj, 500, 4)
    # Changing the file and its adjacent checksum together must still fail.
    (fresh.root / (token + ".json")).write_bytes(
        _json(dict(token=token, length=4, sha256=hashlib.sha256(b"abce").hexdigest()))
    )
    with pytest.raises(ValueError, match="Changed tile"):
        study._Cache(allowed, False, manifest).read("product/", obj, 500, 4)
    (fresh.root / "extra.bin").write_bytes(b"unapproved")
    with pytest.raises(ValueError, match="Unexpected"):
        study._Cache(allowed, False, manifest)


def test_spans_bound_to_object_and_etag() -> None:
    spans = [[0, 0, 30, 100]]
    entry: dict[str, Any] = dict(
        archive=dict(
            prefix="product/",
            listing={
                "measurement/iw-" + pol + ".tiff": [200, "1" * 32]
                for pol in ("hh", "hv")
            },
        ),
        plan={pol: dict(tile_xy_offset_length=spans) for pol in ("HH", "HV")},
    )
    original = plan.ranges(dict(entries=[entry]))
    assert len(original) == 2
    entry["archive"]["listing"]["measurement/iw-hh.tiff"][1] = "2" * 32
    assert len(set(original) & set(plan.ranges(dict(entries=[entry])))) == 1
    with pytest.raises(ValueError, match="Duplicate"):
        plan.ranges(dict(entries=[entry, entry]))
    spans[0][-1] = 171
    with pytest.raises(ValueError, match="invalid"):
        plan.ranges(dict(entries=[entry]))


@pytest.mark.parametrize("changed", ["core_sigma_sha256", "core_dn_sha256"])
def test_changed_centre(monkeypatch: pytest.MonkeyPatch, changed: str) -> None:
    grid = dict(core_dn_sha256="native", core_sigma_sha256="calibrated")
    grid[changed] = "different"
    monkeypatch.setattr(tiles, "_decode", lambda *args, **kwargs: grid)
    inputs: list[Any] = [object()]
    item = dict(
        region="Labrador",
        epoch="winter",
        expected_dn_sha256="native",
        expected_sigma_sha256="calibrated",
    )
    with pytest.raises(ValueError, match="centre"):
        transfer.load(dict(entries=[item]), inputs, fail)


def test_storage_guard_checks_full_radius() -> None:
    point = Point(0, 0)
    swath = box(-50000, -50000, 50000, 50000)
    held = STRtree([Point(32000, 0)])
    assert (
        transfer._clearance(point, 12000, held, [(Point(32000, 0), 1000)], swath, swath)
        == 19000
    )
    with pytest.raises(ValueError, match="protected"):
        transfer._clearance(point, 12000, held, [(Point(23000, 0), 1000)], swath, swath)
    with pytest.raises(ValueError, match="swath"):
        transfer._clearance(
            point,
            12000,
            held,
            [(Point(31000, 0), 1000)],
            swath,
            box(-1000, -5000, 5000, 5000),
        )


def test_baseline_all_strata() -> None:
    previous = json.loads(phase8gb.RECEIPT.read_bytes())["local"]["transfer"]
    result = json.loads(study.RECEIPT.read_bytes())["local"]["transfer"]
    study._baseline(result, previous)
    result["estimated_water"]["Labrador winter coastal"]["water_km2"] -= 0.0001
    with pytest.raises(ValueError, match="denominator"):
        study._baseline(result, previous)
