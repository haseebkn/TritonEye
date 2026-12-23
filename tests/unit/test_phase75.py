"""Synthetic checks for the research queue and intake."""

from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase75 as study
from agents import phase75_collect as collect
from agents import phase75_track as track

Array = np.ndarray[Any, Any]


def blank() -> Array:
    return np.full((2, 512, 512), -24, dtype=np.float32)


@pytest.mark.parametrize(
    ("band", "contrast", "reason"),
    [(0, 9, "hh_only"), (1, 7, "defer"), (1, 12, "strong_hv")],
)
def test_isolated(band: int, contrast: int, reason: str) -> None:
    image = blank()
    image[band, 30, 481] += contrast
    result = study.rank(image)
    assert study.points(result, False) == [(481, 30)]
    assert result["rows"][0]["reason"] == reason
    assert bool(study.points(result, True)) == (reason != "defer")


def test_supported_hv_and_dual() -> None:
    image = blank()
    image[1, 100:103, 100:103] += 5
    image[1, 101, 101] += 3
    image[:, 250, 250] += 10
    result = study.rank(image)
    assert [r["reason"] for r in result["rows"]] == ["dual", "supported_hv"]
    assert result["rows"][1]["support"] == 9
    assert result["hv_floor_proxy_db"] == pytest.approx(-24)
    assert study.summary([result])["priority"] == 2


def test_texture_raises_threshold() -> None:
    image = blank()
    image[1, 210, 210] += 12
    low = study.rank(image)["rows"][0]
    image[1, :205, :] += 3
    high = study.rank(image)["rows"][0]
    assert high["hv_threshold_db"] > low["hv_threshold_db"] + 1


@pytest.mark.parametrize("value", [-60, np.nan, np.inf])
def test_incomplete(value: float) -> None:
    image = blank()
    image[0, 0, 0] = value
    with pytest.raises(ValueError, match="support"):
        study.rank(image)


def test_missing_and_corrupt_objects(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collect, "SOURCE", tmp_path)
    assert collect.stage() == {}
    path = tmp_path / "annotation/iw-hh.xml"
    path.parent.mkdir()
    path.write_bytes(b"truncated")
    with pytest.raises((ValueError, RuntimeError, OSError)):
        collect.stage()


def test_track_rejects_nonprimary(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(track.mastertrack_source, "ensure_archive", lambda *args: None)
    monkeypatch.setattr(
        track.mastertrack,
        "bracket",
        lambda hit: [track.motion._time("2023-12-02T09:56:05Z")],
    )
    monkeypatch.setattr(
        track.mastertrack,
        "read_seconds",
        lambda path, key, windows: {t: {"flag": "GAP"} for t in windows[0]},
    )
    with pytest.raises(ValueError, match="Primary"):
        track.fixes({"candidate": {}})


def test_anonymous_return_and_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import json

    image = blank()
    image[1, 80, 90] += 7
    import hashlib
    import io

    data = io.BytesIO()
    np.save(data, image, allow_pickle=False)
    key = hashlib.sha256(data.getvalue()).hexdigest()
    monkeypatch.setattr(collect, "OUT", tmp_path / "private")
    monkeypatch.setattr(study.p.phase5, "EVIDENCE", tmp_path / "public")
    monkeypatch.setattr(collect, "adjacent", lambda: [({"file_sha256": key}, image)])
    monkeypatch.setattr(study.p, "records", lambda: [])
    folder = tmp_path / "blind"
    collect.build(folder)
    manifest = hashlib.sha256((folder / "manifest.json").read_bytes()).hexdigest()
    review = dict(
        schema="blind_sar_review.v1",
        manifest_sha256=manifest,
        blind_to_predictions=True,
        independent_review=False,
        accuracy_truth_admitted=False,
        method="Synthetic test of review intake.",
        windows=[
            dict(
                id="A01",
                source_sha256=key,
                coverage="full",
                limitations="Synthetic data only.",
                verified_empty=None,
                objects=[],
            )
        ],
    )
    (folder / "review.json").write_text(json.dumps(review))
    collect.compare(folder)
    report = json.loads((tmp_path / "public/phase75_agreement.json").read_text())
    assert report["priority"]["agreement_only"]["empty_status_unknown"] == 1
    (folder / "A01.npy").write_bytes(b"changed")
    with pytest.raises(ValueError):
        collect.compare(folder)


def test_msm123_forecast_bound_to_result() -> None:
    """When the local caches exist, the sealed forecast must match the receipt."""
    import json

    result = study.p.phase5.EVIDENCE / "phase75_track_result.json"
    forecast = study.OUT / "forecast.json"
    if not (result.exists() and forecast.exists()):
        pytest.skip("MSM123 private cache not present")
    receipt = json.loads(result.read_bytes())
    sealed = json.loads(forecast.read_bytes())
    assert study.p.digest(sealed) == receipt["forecast_sha256"]
    assert sealed["primary_radius_m"] == 100
    assert sealed["sensitivity_radii_m"] == [50, 150, 250]
    assert receipt["precision"] is None and receipt["recall"] is None
