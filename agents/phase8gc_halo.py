"""Check the proposed 30-pixel context around the eight original validation grids.

Read only the signed 512-square crops. Projected support assumes valid new
samples. Historical strip receipts cannot supply those samples.
"""

from __future__ import annotations

import hashlib
import json
from typing import Any

import numpy as np
from shapely.geometry import shape
from shapely.ops import unary_union

from agents import hh_hv_development as dev
from agents import phase8gb
from agents.artifacts import digest
from agents.hh_hv_native import Band
from agents.public_cache import read_metadata

Row = dict[str, Any]
Mask = np.ndarray[Any, np.dtype[np.bool_]]
SIDE = 512
RADIUS = 30
READ = SIDE + 2 * RADIUS
GUARD = 5
SCREEN = "b14faca66bf1ed15db653978f2f667e4104c2d595ed07fc1a570a8655235657e"


def supported(valid: Mask) -> Mask:
    """Complete 61x61 ring minus 11x11 guard, plus the centre in both bands.

    Input entries describe availability and validity, never fabricated signal.
    Return only the fixed central 512x512 evaluation region.
    """
    if valid.dtype != np.bool_ or valid.shape != (2, READ, READ):
        raise ValueError("Expected dual-band context validity")
    both = np.asarray(valid.all(axis=0), dtype=np.bool_)
    # Integral image of missing locations. The zero origin is a count sentinel.
    integral = np.zeros((READ + 1, READ + 1), dtype=np.int32)
    integral[1:, 1:] = (~both).cumsum(0).cumsum(1)

    def missing(radius: int) -> np.ndarray[Any, Any]:
        start = RADIUS - radius
        end = RADIUS + radius + 1
        a = slice(start, start + SIDE)
        b = slice(end, end + SIDE)
        return integral[b, b] - integral[a, b] - integral[b, a] + integral[a, a]

    core = both[RADIUS:-RADIUS, RADIUS:-RADIUS]
    return np.asarray(core & (missing(RADIUS) == missing(GUARD)), dtype=np.bool_)


def _extent(bands: tuple[Band, Band], window: list[int]) -> list[int]:
    """Keep the registered native origin fixed and check the larger LUT bounds."""
    dev.check_window(bands, window)
    x, y = window[0] - RADIUS, window[1] - RADIUS
    for band in bands:
        cal = band.calibration
        if (
            min(x, y) < 0
            or x + READ > band.width
            or y + READ > band.height
            or not cal.lut_lines[0] <= y <= y + READ - 1 <= cal.lut_lines[-1]
            or not cal.lut_pixels[0] <= x <= x + READ - 1 <= cal.lut_pixels[-1]
        ):
            raise ValueError("Context outside scene or calibration grid")
    return [x, y, READ, READ]


def _coverage(roi: Row, bands: tuple[Band, Band], expected: str) -> int:
    x, y, w, h = roi["window"]
    calibrated = []
    for i, band in enumerate(bands):
        raw = dev._measure(roi, i)
        if raw.shape != (h, w) or raw.dtype != np.uint16:
            raise ValueError("Unexpected native crop")
        calibrated.append(band.calibration.to_sigma0_db(raw, y, x))
    image = np.ascontiguousarray(calibrated, dtype="<f4")
    if hashlib.sha256(image.tobytes()).hexdigest() != expected:
        raise ValueError("Changed native calibration replay")
    valid = np.zeros((2, READ, READ), dtype=np.bool_)
    valid[:, RADIUS:-RADIUS, RADIUS:-RADIUS] = np.isfinite(image) & (image > -60)
    if not valid[:, RADIUS:-RADIUS, RADIUS:-RADIUS].all():
        raise ValueError("Original crop contains invalid pixels")
    return int(supported(valid).sum())


def _rows(extents: list[list[int]]) -> int:
    """Count physical rows once when two windows overlap along-track."""
    total = end = 0
    for _, y, _, height in sorted(extents, key=lambda a: a[1]):
        total += max(0, y + height - max(y, end))
        end = max(end, y + height)
    return total


def _estimates(record: Row, width: int, extents: list[list[int]]) -> tuple[int, int]:
    # Only a budget, conditional on rechecking the TIFF layout. The original
    # reader caps reads at 512, and never saved the transient full strip bytes.
    stride = 2 * width
    for band in record["native_bands"]:
        receipts = band["range_receipts"][-2:]
        origins = set()
        for roi, receipt in zip(record["rois"], receipts, strict=True):
            if receipt["length"] != stride * SIDE:
                raise ValueError("Unexpected historical strip size")
            origins.add(receipt["offset"] - stride * roi["window"][1])
        if len(origins) != 1 or min(origins) < 8:
            raise ValueError("Inconsistent strip offsets")
        if any(
            min(origins) + (y + h) * stride > band["measurement_bytes"]
            for _, y, _, h in extents
        ):
            raise ValueError("Context exceeds measurement size")
    return (2 * stride * READ * len(extents), 2 * stride * _rows(extents))


def _inside(xml: bytes, extent: list[int], envelope: Row) -> None:
    # Reuse the exact geolocation convention from the original water estimate.
    # The union of these four overlapping *polygons* spans all 572 samples.
    x, y, _, _ = extent
    footprint = unary_union(
        [
            phase8gb._grid_polygon(xml, [x + i, y + j, SIDE, SIDE], 0)
            for i in (0, 2 * RADIUS)
            for j in (0, 2 * RADIUS)
        ]
    )
    if not shape(envelope).contains(footprint):
        raise ValueError("Context outside reserved geographic envelope")


def plan() -> Row:
    """Offline bounds, using only the prior validation inputs and water estimate."""
    screen = json.loads(read_metadata(phase8gb.RECEIPT))
    settings, _ = dev.frozen_settings()
    if (
        digest(screen) != SCREEN
        or settings.outer != 2 * RADIUS + 1
        or settings.guard != 2 * GUARD + 1
        or READ**2 > settings.maximum_pixels
    ):
        raise ValueError("Recheck the frozen support assumptions")
    evidence = screen["local"]["transfer"]
    water = evidence["estimated_water"]["overall"]
    release, reservation, hashes = dev._release()
    native = json.loads(dev._bound(release["prepared"])[1])
    records = dev._plan(release, reservation, native, hashes)
    windows = {}
    independent = coalesced = current = passes = 0
    for record in records:
        scene = record["scene"]
        if scene["split"] != "validation":
            continue
        passes += 1
        bands = dev._prepare(record, 0), dev._prepare(record, 1)
        xml = dev._bound(record["native_bands"][0]["annotation"])[1]
        envelopes = {r["regime"]: r["geometry"] for r in scene["rois"]}
        extents = []
        for roi in record["rois"]:
            extent = _extent(bands, roi["window"])
            _inside(xml, extent, envelopes[roi["regime"]])
            current += _coverage(roi, bands, hashes[roi["id"]])
            windows[roi["id"]] = extent
            extents.append(extent)
        a, b = _estimates(record, bands[0].width, extents)
        independent += a
        coalesced += b
    n = len(windows)
    if (
        n != 8
        or passes != 4
        or current != evidence["supported_pixels"]
        or n * SIDE**2 != evidence["valid_dual_band_pixels"]
    ):
        raise ValueError("Validation inventory or base support changed")
    maximum = n * int(supported(np.ones((2, READ, READ), dtype=np.bool_)).sum())
    return dict(
        original_screen_sha256=SCREEN,
        validation_windows=n,
        acquisitions=passes,
        planned_extents_sha256=digest(windows),
        evaluation_side_px=SIDE,
        context_each_side_px=RADIUS,
        read_side_px=READ,
        current_supported_pixels=current,
        supported_pixels_if_all_context_valid=maximum,
        missing_dual_band_locations=n * (READ**2 - SIDE**2),
        missing_uint16_sample_bytes=4 * n * (READ**2 - SIDE**2),
        planned_single_band_windows=2 * n,
        estimated_full_strip_bytes_separate=independent,
        estimated_full_strip_bytes_shared_rows=coalesced,
        original_mapped_water_km2=water["water_km2"],
        current_supported_water_km2=water["supported_water_km2"],
        additional_km2_for_overall_90pct=round(
            0.9 * water["water_km2"] - water["supported_water_km2"], 4
        ),
        supported_water_upper_bound_km2=water["water_km2"],
        extended_support_verified=False,
        new_measurement_reads=0,
        independently_measured_water_km2=0,
    )
