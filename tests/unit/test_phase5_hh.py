"""Phase 5 HH/HV expansion tests with synthetic imagery and real LUT interpolation."""

import hashlib
import io
import json
from pathlib import Path
from typing import Any, Self

import numpy as np
import pytest

from agents import phase5_hh as hh
from tests.unit.test_navigation_intake import _fake


def _entry(site: str, lon: float, group: str = "first") -> hh.Row:
    return {
        "site": site,
        "acquisition_group": group,
        "center_lon_lat": [lon, 47.0],
        "guard": {"read_bound_m": 15000},
    }


def test_repeat_allowed_exactly_once_per_acquisition() -> None:
    a = _entry("a", -53.0)
    b = _entry("a", -53.0, "second")
    assert hh._separate([a, b], [(-54.0, 47.0)]) > 10000
    for duplicate in (a, _entry("a", -53.001, "second")):
        with pytest.raises(ValueError, match="repeat site"):
            hh._separate([a, duplicate], [(-54.0, 47.0)])


def test_storage_envelopes_and_prior_reads() -> None:
    a = _entry("a", -53.0)
    # Centres differ by about 38 km. Full storage envelopes make this too close.
    with pytest.raises(ValueError, match="separation"):
        hh._separate([a, _entry("b", -53.5)], [(-54.0, 47.0)])
    with pytest.raises(ValueError, match="separation"):
        hh._separate([a], [(-53.5, 47.0)])


def test_source_object_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(hh.fresh, "audit", lambda _: {"missing": ["iw-hh.tiff"]})
    monkeypatch.setattr(hh.fresh, "_selection", lambda _: {})
    with pytest.raises(ValueError, match="six"):
        hh._source("argentia")


def _scene(folder: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[hh.Row, list[str]]:
    hit = _fake(folder, "HH")
    _fake(folder, "HV")
    hit["acquisition_group"] = "S1A_044605_0552FF"
    point = (hit["lon"], hit["lat"])
    # Simulate an original targeted centre distinct from the fixed survey site.
    hit["lon"] = -49.0
    reads: list[str] = []

    class Reader:
        tile_width = tile_height = 512
        width = height = 4096

        def __init__(self, path: Path):
            self.name = path.name

        def __enter__(self) -> Self:
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def read_window(
            self, *window: int, allowed_tiles: set[tuple[int, int]]
        ) -> np.ndarray[Any, Any]:
            assert window == (1793, 1825, 512, 512)
            assert allowed_tiles == {(3, 3), (3, 4), (4, 3), (4, 4)}
            reads.append(self.name)
            return np.full((512, 512), 32 if self.name == "iw-hh.tiff" else 16)

    def guard(candidate: hh.Row, read: int, crop: int) -> hh.Row:
        assert candidate["candidate"]["lon"] == point[0]
        assert 20000 > read > crop > 0
        return {"dependent_groups": [], "storage_to_protected_m_floor": 20000}

    monkeypatch.setattr(hh, "_LABRADOR", {"new": point})
    monkeypatch.setattr(hh, "Raster", Reader)
    monkeypatch.setattr(hh.intake, "_spatial_guard", guard)
    return {"candidate": hit}, reads


def test_blocked_proposal_prevents_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    choice, reads = _scene(tmp_path, monkeypatch)
    monkeypatch.setattr(
        hh.intake, "_spatial_guard", lambda *_: {"dependent_groups": ["other"]}
    )
    with pytest.raises(ValueError, match="proposal"):
        hh._plan_scene("ocean", tmp_path, choice)
    assert not reads


def test_tile_drift_prevents_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    choice, reads = _scene(tmp_path, monkeypatch)
    (row,) = hh._plan_scene("ocean", tmp_path, choice)
    row["tiles"][0].append([5, 5])
    with pytest.raises(ValueError, match="tile plan"):
        hh._crop(row, tmp_path, choice)
    assert not reads


def test_sealed_native_replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    choice, reads = _scene(tmp_path, monkeypatch)

    def plan() -> tuple[hh.Row, dict[str, Path], dict[str, hh.Row]]:
        rows = hh._plan_scene("ocean", tmp_path, choice)
        return (
            {
                "schema": "fixture",
                "sources": {"ocean": {"source_sha256": {}}},
                "min_additional_clearance_m_floor": 16000,
                "windows": rows,
            },
            {"ocean": tmp_path},
            {"ocean": choice},
        )

    out = tmp_path / "out"
    monkeypatch.setattr(hh, "plan", plan)
    monkeypatch.setattr(hh, "OUTPUT", out)
    monkeypatch.setattr(hh, "SUMMARY", tmp_path / "public.json")
    monkeypatch.setattr(hh, "ROOT", tmp_path)
    assert hh.main(["--plan"]) == 0
    assert not out.exists() and not reads
    assert hh.main(["--publish"]) == 0
    assert reads == ["iw-hh.tiff", "iw-hv.tiff"]
    raw = hh.SUMMARY.read_bytes()
    assert b"center_lon_lat" not in raw and b"S1A_" not in raw
    receipt = json.loads(raw)
    assert receipt["labels_admitted"] == receipt["new_acquisitions"] == 0
    assert receipt["navigation_selected_parent_windows"] == 1
    assert receipt["season_setting"] == {"summer_offshore": 1}
    assert receipt["split"] == "unassigned"
    assert not receipt["training_approved"] and not receipt["accuracy_truth_admitted"]
    (row,) = json.loads((out / "private.json").read_bytes())["windows"]
    file = out / row["file"]
    values = np.load(io.BytesIO(file.read_bytes()), allow_pickle=False)
    assert values.shape == (2, 512, 512) and values.dtype == "<f4"
    assert values[0, 0, 0] - values[1, 0, 0] == pytest.approx(20 * np.log10(2))
    assert hashlib.sha256(values.tobytes()).hexdigest() == row["sigma0_sha256"]
    assert hashlib.sha256(file.read_bytes()).hexdigest() == row["file_sha256"]
    assert hh.main(["--verify"]) == 0
    file.write_bytes(b"changed")
    assert hh.main(["--verify"]) == 1 and hh.main(["--publish"]) == 1
    assert file.read_bytes() == b"changed"
    (out / "plan.json").write_bytes(b"changed")
    reads.clear()
    assert hh.main(["--verify"]) == 1
    assert not reads


def test_shoreline_must_hold_for_every_visit(monkeypatch: pytest.MonkeyPatch) -> None:
    rows: list[hh.Row] = [
        {"setting": "harbour", "window": [1, 1], "source": "visit", "site": "shore"}
        for _ in range(3)
    ]
    monkeypatch.setattr(hh, "read_metadata", lambda _: b"")
    monkeypatch.setattr(hh.shore, "locate", lambda *_: (1, 1))
    mask = np.arange(27) % 2 == 0
    monkeypatch.setattr(hh.shore, "_mask", lambda _: (mask, None))
    assert hh._shoreline(rows, {"visit": Path()})["harbour_land_samples_of_nine"] == [
        5,
        4,
        5,
    ]
    mask[-9:] = True
    with pytest.raises(ValueError, match="mixed"):
        hh._shoreline(rows, {"visit": Path()})
    mask[-1] = False
    monkeypatch.setattr(hh, "check_water", lambda *_: {"water_eligible": False})
    rows.append({"setting": "offshore", "site": "other", "center_lon_lat": [1, 1]})
    with pytest.raises(ValueError, match="offshore"):
        hh._shoreline(rows, {"visit": Path()})


def test_public_expansion_counts_exposed_swaths_separately() -> None:
    evidence = json.loads(hh.SUMMARY.read_bytes())
    assert set(hh._AVALON).isdisjoint(hh._LABRADOR)
    assert evidence["sites"] == len(hh._AVALON) + len(hh._LABRADOR)
    assert evidence["windows"] == 3 * len(hh._AVALON) + len(hh._LABRADOR)
    assert evidence["navigation_selected_parent_windows"] == len(hh._LABRADOR)
    assert evidence["new_acquisitions"] == evidence["operational_alerts"] == 0
    assert evidence["acquisitions_reused"] == len(hh._SOURCES)
    assert evidence["source_objects_verified"] == 6 * len(hh._SOURCES)
    assert evidence["valid_band_samples"] == evidence["windows"] * 2 * 512**2
    assert evidence["minimum_storage_clearance_m_floor"] > hh._GUARD_M
    assert evidence["max_difference_db"] < 1e-4
    assert sum(evidence["season_setting"].values()) == evidence["windows"]
    assert all(n > 0 for n in evidence["season_setting"].values())
    assert evidence["split"] == "unassigned" and not evidence["labels_admitted"]
    assert not evidence["training_approved"] and not evidence["accuracy_truth_admitted"]
