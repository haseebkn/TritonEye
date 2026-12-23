"""Synthetic HH/HV routing and receipt tests. No imagery or private archives."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_blind_return as blind
from agents import hh_hv_fresh_pack as pack
from agents import hh_hv_trial as trial

Row = dict[str, Any]


def _peak(x: int = 64, y: int = 40, n: int = 1) -> Row:
    return {
        "component": n,
        "peak_pixel_xy": [x, y],
        "bbox_px": [x - 2, y - 2, x + 3, y + 3],
        "component_pixels": 5,
        "threshold_margin_db": 1.0,
        "triggered_polarizations": ["HH"],
        "operational_alert": False,
    }


def test_merge_only_across_estimators_with_stable_tie() -> None:
    base = [_peak(65), _peak(63, n=2)]
    extra = [
        _peak(64),
        _peak(62, n=2),
        _peak(67, n=3),
        _peak(67, 41, 4),
        _peak(68, n=5),
    ]
    before = deepcopy((base, extra))
    rows = trial._merge(base, extra)
    assert (base, extra) == before
    assert [r["origin"] for r in rows] == [
        "baseline",
        "baseline",
        "adaptive",
        "adaptive",
    ]
    # Tie goes to the first frozen peak. Distance 2 is inside, sqrt(5) outside.
    assert [r["adaptive_components"] for r in rows] == [[1, 3], [2], [4], [5]]
    assert [r["peak_pixel_xy"] for r in rows[:2]] == [[65, 40], [63, 40]]
    assert trial._merge([], []) == []
    assert len(trial._merge([], extra)) == len(extra)


def _shore(reason: str) -> Row:
    return dict(
        keep=reason == "open_water",
        reason=reason,
        physical_surface="land" if reason == "physical_land" else "water",
        infrastructure_proximity=False,
    )


def test_precedence_and_open_review() -> None:
    p = dict(
        _peak(),
        shoreline=_shore("open_water"),
        aid={"nearby": False},
        clutter={"tier": "priority", "core_support_px_hh_hv": [3, 2]},
    )
    assert trial._route(p) == "open_priority"
    p["clutter"]["tier"] = "review"
    assert trial._route(p) == "open_review"
    p["clutter"]["tier"] = "likely_clutter"
    assert trial._route(p) == "likely_clutter"
    p["aid"]["nearby"] = True
    assert trial._route(p) == "navigation_aid"
    p["shoreline"]["infrastructure_proximity"] = True
    assert trial._route(p) == "fixed_infrastructure"


def test_harbour_needs_coherence_and_land_needs_two_wet_probes() -> None:
    p = dict(
        _peak(),
        shoreline=_shore("physical_land"),
        aid={"nearby": False},
        clutter={"tier": "review", "core_support_px_hh_hv": [2, 1]},
        water_probes=1,
    )
    assert trial._route(p) == "withheld"
    p["water_probes"] = 2
    assert trial._route(p) == "harbour_review"
    p.update(shoreline=_shore("coastal_buffer"), water_probes=0)
    assert trial._route(p) == "harbour_review"
    p["component_pixels"] = 1
    assert trial._route(p) == "withheld"
    p["clutter"]["tier"] = "priority"
    assert trial._route(p) == "harbour_review"
    for support in ([1, 1], [9, 0], [0, 9]):
        p["clutter"]["core_support_px_hh_hv"] = support
        assert trial._route(p) == "withheld"
    p["clutter"]["core_support_px_hh_hv"] = [7, 6]
    p["bbox_px"] = [30, 30, 106, 50]
    assert trial._route(p) == "withheld"


@pytest.fixture
def scene(
    monkeypatch: pytest.MonkeyPatch,
) -> tuple[dict[str, trial.Scene], Row, Row, list[Any]]:
    image = np.full((2, 512, 512), -26, dtype="<f4")
    peak = _peak()
    info = dict(
        tier="review",
        reason="spatial_support",
        core_support_px_hh_hv=[5, 5],
        sector_spread_db_hh_hv=[2, 3],
    )
    monkeypatch.setattr(trial.frozen, "frozen_settings", lambda: (None, None))
    monkeypatch.setattr(
        trial.frozen,
        "generate",
        lambda *a, **kw: ([peak], {"evaluated_pixels": 452**2}),
    )
    monkeypatch.setattr(
        trial.adaptive, "generate", lambda img: ([], {"evaluated_pixels": 452**2})
    )
    monkeypatch.setattr(trial.clutter, "classify", lambda img, p: dict(info))
    monkeypatch.setattr(trial.aids, "screen", lambda lon, lat: {"nearby": False})
    monkeypatch.setattr(trial.coast, "locate", lambda xml, row, col: (col, row))
    points: list[Any] = []

    def screen(coords: list[Any]) -> list[Row]:
        points.extend(coords)
        return [_shore("open_water") for _ in coords]

    monkeypatch.setattr(trial.coast, "screen_points", screen)
    return {"synthetic": (image, b"synthetic", 100, 700)}, peak, info, points


@pytest.mark.parametrize("size,hv,radius", [(24, 5, 10), (25, 4, 10), (25, 5, 20)])
def test_probe_offsets_scale_and_shared_points(
    scene: Any, size: int, hv: int, radius: int
) -> None:
    scenes, peak, info, points = scene
    peak["component_pixels"] = size
    info["core_support_px_hh_hv"] = [5, hv]
    scenes["repeat"] = scenes["synthetic"]
    windows, summaries = trial.run(scenes)
    assert len(points) == 9
    assert points[0] == (164, 740)
    assert (164 + radius, 740) in points
    assert (164, 740 - radius) in points
    assert (164 - 7 * (radius // 10), 740 + 7 * (radius // 10)) in points
    for name, group in windows.items():
        p = group[0]
        assert p["water_probes"] == 8 and p["probe_radius_px"] == radius
        assert "center_index" not in p and "probe_indices" not in p
        assert summaries[name]["shortlist"] == summaries[name]["baseline_kept"] == 1


@pytest.mark.parametrize(
    "size,margin,spread,support,weak",
    [
        (1, 1, 3, 4, True),
        (2, 1, 3, 4, False),
        (1, 1.01, 3, 4, False),
        (1, 1, 3.01, 4, False),
        (1, 1, 3, 3, False),
    ],
)
def test_weak_sea_refinement(
    scene: Any, size: int, margin: float, spread: float, support: int, weak: bool
) -> None:
    scenes, peak, info, points = scene
    peak.update(component_pixels=size, threshold_margin_db=margin)
    info.update(core_support_px_hh_hv=[support, 0], sector_spread_db_hh_hv=[spread, 0])
    windows, summaries = trial.run(scenes)
    assert len(points) == 1
    p = windows["synthetic"][0]
    assert p["water_probes"] is None
    assert p["route"] == ("likely_clutter" if weak else "open_review")
    assert (p["clutter"]["reason"] == "weak_single_band_sea_core") == weak
    assert summaries["synthetic"]["union"] == 1
    assert summaries["synthetic"]["shortlist"] == int(not weak)
    assert p["operational_alert"] is False


def test_refuse_bad_inputs_and_changed_support(
    scene: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    scenes, _, _, points = scene
    with pytest.raises(ValueError, match="No imagery"):
        trial.run({})
    for image in (np.zeros((2, 512, 512)), np.zeros((1, 512, 512), dtype="<f4")):
        with pytest.raises(ValueError, match="native float32"):
            trial.run({"bad": (image, b"", 0, 0)})
    monkeypatch.setattr(
        trial.adaptive, "generate", lambda img: ([], {"evaluated_pixels": 0})
    )
    with pytest.raises(ValueError, match="support"):
        trial.run(scenes)
    assert not points


@pytest.mark.parametrize("issue", ["receipt", "predictions", "keys", None])
def test_reconcile_validates_before_reading_return(
    monkeypatch: pytest.MonkeyPatch, issue: str | None
) -> None:
    windows: Row = {"synthetic": []}
    receipt = {
        "manifest_sha256": "a" * 64,
        "windows": ["wrong" if issue == "keys" else "synthetic"],
    }
    pinned = {
        "source_receipt": {} if issue == "receipt" else receipt,
        "predictions_sha256": (
            "b" * 64 if issue == "predictions" else trial.digest(windows)
        ),
    }
    fake = {
        trial.metrics.EVIDENCE / "hh_hv_trial_fresh_20261212.json": pinned,
        pack.RECEIPT: receipt,
        trial.OUTPUT / "fresh_v1.json": {"windows": windows},
    }
    monkeypatch.setattr(
        trial, "read_metadata", lambda path, *a: json.dumps(fake[path]).encode()
    )
    calls = []

    def load(folder: Path, sha: str, *, review_path: Path) -> Row:
        calls.append((folder, sha, review_path))
        return {"synthetic": {"provisional": True}}

    monkeypatch.setattr(blind, "load_review", load)
    monkeypatch.setattr(
        trial.comparison, "compare", lambda w, r: {"summary": {"count": 0}, "cases": []}
    )
    folder, returned = Path("synthetic"), Path("fake.json")
    if issue:
        with pytest.raises(ValueError, match="Mismatched"):
            trial.reconcile(folder, returned)
        assert not calls
    else:
        public, private = trial.reconcile(folder, returned)
        assert calls == [(folder, "a" * 64, returned)]
        assert private == {"cases": []}
        assert public["precision"] is public["recall"] is None
        assert (
            public["promotion_eligible"] is public["accuracy_truth_admitted"] is False
        )
