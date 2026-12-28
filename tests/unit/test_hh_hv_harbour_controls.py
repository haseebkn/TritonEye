"""Coastal controls must preserve the existing train/validation separation."""

import hashlib
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_harbour_controls as controls

Row = dict[str, Any]


@pytest.fixture
def records() -> list[Row]:
    rows = []
    for site in ("burin_shelf", "cartwright_shelf", "st_lewis_shelf"):
        for epoch in ("winter", "summer"):
            rows.append(
                {
                    "scene": {
                        "geographic_group": site,
                        "epoch": epoch,
                        "split": "validation" if site == "st_lewis_shelf" else "train",
                    },
                    "native_bands": [{"annotation": "hh"}, {"annotation": "hv"}],
                    "rois": [
                        {
                            "regime": regime,
                            "id": f"{site}_{epoch}_{regime}",
                            "window": [50, 80, 512, 512],
                        }
                        for regime in ("offshore", "coastal")
                    ],
                }
            )
    return rows


@pytest.mark.parametrize("change", ["missing", "duplicate", "epoch", "extra", "split"])
def test_controls_require_the_exact_training_pairs(
    records: list[Row], change: str
) -> None:
    if change == "missing":
        records.pop(0)
    elif change == "duplicate":
        records.append(records[0])
    elif change == "epoch":
        records[0]["scene"]["epoch"] = "summer"
    elif change == "extra":
        records[-1]["scene"]["split"] = "train"
    else:
        records[0]["scene"]["split"] = "validation"
    with pytest.raises(ValueError):
        controls._coastal(records)


@pytest.mark.parametrize("change", ["none", "hash", "dtype", "shape"])
def test_loader_keeps_original_offsets_bands_and_split(
    records: list[Row], monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    dev = controls.dev
    raster = np.empty((2, 512, 512), dtype="<f4")
    raster[0], raster[1] = 3, 4
    expected = hashlib.sha256(raster.tobytes()).hexdigest()
    hashes = dict.fromkeys(controls.CONTROLS, expected if change != "hash" else "bad")
    monkeypatch.setattr(dev, "_release", lambda: ({"prepared": "plan"}, {}, hashes))
    monkeypatch.setattr(dev, "_plan", lambda *args: records)
    monkeypatch.setattr(
        dev, "_bound", lambda ref: (Path(ref), b"{}" if ref == "plan" else ref.encode())
    )
    calls: list[tuple[str, int]] = []

    def calibrate(dn: np.ndarray[Any, Any], y: int, x: int) -> np.ndarray[Any, Any]:
        assert (y, x) == (80, 50)
        return dn.astype(float)

    def prepare(record: Row, i: int) -> SimpleNamespace:
        assert record["scene"]["split"] == "train"
        cal = SimpleNamespace(
            lut_lines=[0, 999], lut_pixels=[0, 999], to_sigma0_db=calibrate
        )
        return SimpleNamespace(
            polarization=dev.BANDS[i],  # type: ignore[attr-defined]
            grid="same",
            width=1000,
            height=1000,
            calibration=cal,
        )

    def measure(roi: Row, i: int) -> np.ndarray[Any, Any]:
        assert roi["regime"] == "coastal"
        calls.append((roi["id"], i))
        shape = (512, 511) if change == "shape" else (512, 512)
        return np.full(shape, i + 3, dtype=float if change == "dtype" else np.uint16)

    monkeypatch.setattr(dev, "_prepare", prepare)
    monkeypatch.setattr(dev, "_measure", measure)
    if change != "none":
        with pytest.raises(
            ValueError, match="sealed" if change == "hash" else "unsigned"
        ):
            controls.load()
        return
    images, scenes = controls.load()
    assert images.keys() == scenes.keys() == controls.CONTROLS
    assert len(calls) == len(set(calls)) == 8
    for record in records[:4]:
        key = record["rois"][1]["id"]
        assert scenes[key] is record["scene"]
        image, xml, x, y = images[key]
        assert (xml, x, y) == (b"hh", 50, 80)
        assert image.dtype == raster.dtype and np.array_equal(image, raster)
