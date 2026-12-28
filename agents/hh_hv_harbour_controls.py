"""Replay the two coastal training pairs as development controls only."""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np

from agents import hh_hv_development
from agents import hh_hv_trial as trial

dev = hh_hv_development

Row = dict[str, Any]
CONTROLS = frozenset(
    f"{group}_{epoch}_coastal"
    for group in ("burin_shelf", "cartwright_shelf")
    for epoch in ("winter", "summer")
)


def _coastal(records: list[Row]) -> dict[str, tuple[Row, Row]]:
    """Bind all four controls before opening any measurement arrays."""
    selected = {}
    for record in records:
        scene = record["scene"]
        if scene["split"] != "train":
            continue
        (roi,) = [r for r in record["rois"] if r["regime"] == "coastal"]
        key = roi["id"]
        if (
            key not in CONTROLS
            or key in selected
            or key != f"{scene['geographic_group']}_{scene['epoch']}_coastal"
        ):
            raise ValueError("Unexpected coastal training control")
        selected[key] = record, roi
    if selected.keys() != CONTROLS:
        raise ValueError("Incomplete coastal training controls")
    return selected


def load() -> tuple[dict[str, trial.Scene], dict[str, Row]]:
    """Recover original native grids and scene metadata without scoring."""
    release, reservation, hashes = dev._release()
    prepared = json.loads(dev._bound(release["prepared"])[1])
    records = dev._plan(release, reservation, prepared, hashes)
    images: dict[str, trial.Scene] = {}
    scenes = {}
    for key, (record, roi) in _coastal(records).items():
        bands = dev._prepare(record, 0), dev._prepare(record, 1)
        dev.check_window(bands, roi["window"])
        x, y, w, h = roi["window"]
        calibrated = []
        for i, band in enumerate(bands):
            dn = dev._measure(roi, i)
            if dn.shape != (h, w) or dn.dtype != np.uint16:
                raise ValueError("Expected unsigned native measurements")
            calibrated.append(band.calibration.to_sigma0_db(dn, y, x))
        image = np.ascontiguousarray(calibrated, dtype="<f4")
        if (
            not np.isfinite(image).all()
            or hashlib.sha256(image.tobytes()).hexdigest() != hashes[key]
        ):
            raise ValueError("Coastal control differs from sealed calibrated grid")
        xml = dev._bound(record["native_bands"][0]["annotation"])[1]
        images[key] = image, xml, x, y
        scenes[key] = record["scene"]
    return images, scenes
