"""No weights, GPU or raster downloads required."""

import json
from pathlib import Path
from typing import Any

import pytest

from agents import inference_cache as cache
from agents import xview3_detector
from agents.artifacts import sha256_file


def test_tile_local_rounding_survives_odd_edge_origin() -> None:
    point = {"row": 101.5, "col": 104.5, "tile_id": (101, 103)}
    assert cache.sample_pixel(point) == (101, 105)


class _Detector:
    runs = 0
    failed = False
    empty = False

    def __init__(self, weights: str, threshold: float, device: str) -> None:
        _Detector.runs += 1
        self.device = device
        self.scene_stats = {
            "tiles_total": 1,
            "tiles_processed": int(not self.failed),
            "tiles_failed": int(self.failed),
            "tiles_nodata": 0,
            "nodata_detections_rejected": 0,
        }

    def detect_scene(self, *args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        if self.empty:
            return []
        return [
            {
                "row": 10.5,
                "col": 17.0,
                "score": 0.9,
                "tile_id": (0, 0),
                "size_raw": 0.2,
                "vessel_raw": -0.1,
            }
        ]


@pytest.fixture
def scene(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    _Detector.runs = 0
    monkeypatch.setattr(xview3_detector, "XView3Detector", _Detector)
    monkeypatch.setattr(cache, "_runtime", lambda d: {"device": d, "torch": "test"})
    monkeypatch.setattr(
        cache, "_grid", lambda _: {"width": 64, "height": 128, "georef": "a"}
    )
    monkeypatch.setenv("TRITONEYE_INFERENCE_CACHE", "1")
    measurement = tmp_path / "measurement"
    xml = tmp_path / "annotation" / "calibration"
    measurement.mkdir()
    xml.mkdir(parents=True)
    weights = tmp_path / "weights"
    weights.write_bytes(b"model")
    config: dict[str, Any] = {
        "base_dir": str(tmp_path),
        "weights": str(weights),
        "expected": sha256_file(weights),
        "threshold": 0.15,
        "device": "cpu",
        "overlap": 128,
    }
    for pol in ("vv", "vh"):
        stem = f"s1-{pol}-scene"
        path = measurement / f"{stem}.tiff"
        path.write_text(pol)
        (xml / f"calibration-{stem}.xml").write_text(f"{pol}-lut")
        config[f"{pol}_path"] = str(path)
    return config


@pytest.mark.parametrize("empty", [False, True])
def test_hit_without_model_load(
    scene: dict[str, Any], empty: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_Detector, "empty", empty)
    points, first = cache.detect_points(**scene)
    replay, second = cache.detect_points(**scene)
    assert points == replay and _Detector.runs == 1
    assert second == {**first, "cache_hit": True}
    assert first["cache_hit"] is False
    assert first["input_sha256"]["VH"] == sha256_file(scene["vh_path"])
    assert first["calibration_sha256"]["VV"] != first["calibration_sha256"]["VH"]
    Path(scene["weights"]).write_bytes(b"different")
    with pytest.raises(ValueError, match="SHA-256"):
        cache.detect_points(**scene)


def test_disabled_by_default(
    scene: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.delenv("TRITONEYE_INFERENCE_CACHE")
    for _ in range(2):
        _, stats = cache.detect_points(**scene)
        assert not stats["cache_enabled"] and not stats["cache_hit"]
    assert _Detector.runs == 2
    assert not (tmp_path / "data").exists()


def test_incomplete_is_never_published(
    scene: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(_Detector, "failed", True)
    with pytest.raises(ValueError, match="Incomplete"):
        cache.detect_points(**scene)
    assert not list(tmp_path.rglob("*.json"))


def test_changed_raster_during_inference(
    scene: dict[str, Any], monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def change(*args: Any, **kwargs: Any) -> list[dict[str, Any]]:
        Path(scene["vh_path"]).write_bytes(b"replacement")
        return []

    monkeypatch.setattr(_Detector, "detect_scene", change)
    with pytest.raises(RuntimeError, match="inputs changed"):
        cache.detect_points(**scene)
    assert not list(tmp_path.rglob("*.json"))


@pytest.mark.parametrize("issue", ["truncated", "checksum", "failed", "tile", "score"])
def test_bad_entry_recomputed(
    scene: dict[str, Any], tmp_path: Path, issue: str
) -> None:
    original, first = cache.detect_points(**scene)
    path = next(tmp_path.rglob("*.json"))
    entry = json.loads(path.read_bytes())
    data = entry["data"]
    if issue == "failed":
        data["stats"]["tiles_failed"] = 1
    if issue == "tile":
        data["points"][0]["tile_id"] = [128, 128]
    if issue == "score":
        data["points"][0]["score"] = 1.2
    entry["sha256"] = cache._digest([entry["key"], data])
    if issue == "checksum":
        data["points"][0]["score"] = 0.6
    path.write_text("{" if issue == "truncated" else json.dumps(entry))
    assert cache.detect_points(**scene) == (original, first)
    assert _Detector.runs == 2
    assert cache.detect_points(**scene)[1]["cache_hit"]


def test_invalidation(
    scene: dict[str, Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def miss() -> None:
        assert cache.detect_points(**scene)[1]["cache_hit"] is False

    miss()
    for name, value in [("threshold", 0.3), ("overlap", 32), ("device", "cuda")]:
        scene[name] = value
        miss()
    for path in [*tmp_path.rglob("*.tiff"), *tmp_path.rglob("*.xml")]:
        path.write_bytes(b"changed")
        miss()
    Path(scene["weights"]).write_bytes(b"new")
    scene["expected"] = sha256_file(scene["weights"])
    miss()
    monkeypatch.setattr(
        cache, "_grid", lambda _: {"width": 64, "height": 128, "georef": "b"}
    )
    miss()
    monkeypatch.setattr(cache, "_runtime", lambda d: {"device": d, "torch": "new"})
    miss()
    monkeypatch.setattr(cache.calibration, "__file__", scene["weights"])
    miss()
    monkeypatch.setattr(xview3_detector, "__file__", scene["weights"])
    miss()
    next(tmp_path.rglob("*.xml")).unlink()
    with pytest.raises(xview3_detector.XView3Unavailable):
        cache.detect_points(**scene)
