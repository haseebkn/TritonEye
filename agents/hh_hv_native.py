"""Validate and calibrate an approved native IW GRDH HH/HV detector window.

No product selection, resampling, geographic authorization or network calls.
This adapter requires matching annotation and calibration headers, native
offsets, and exact registration. Only the research generator consumes it.
"""

import hashlib
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

import numpy as np

from agents.acquisition import native_acquisition_group
from agents.artifacts import digest
from agents.calibration import Calibrator
from agents.hh_hv_candidates import frozen_settings, generate
from agents.public_cache import read_metadata

Array = np.ndarray[Any, Any]
Row = dict[str, Any]
BANDS = ("HH", "HV")


@dataclass(frozen=True)
class Band:
    polarization: str
    grid: str
    width: int
    height: int
    calibration: Calibrator


def _element(root: ET.Element, path: str) -> ET.Element:
    nodes = root.findall(path)
    if len(nodes) != 1:
        raise ValueError(f"Missing or duplicate {path}")
    return nodes[0]


def _text(root: ET.Element, path: str) -> str:
    value = _element(root, path).text
    if not value:
        raise ValueError(f"Empty {path}")
    return value


def _xml(path: Path) -> ET.Element:
    raw = read_metadata(path)
    if b"<!DOCTYPE" in raw.upper():
        raise ValueError("Unexpected XML document type")
    return ET.fromstring(raw.decode("utf-8-sig"))


def _check_headers(
    safe: str, pol: str, annotation: ET.Element, calibration: ET.Element
) -> None:
    group = native_acquisition_group(safe)
    if not group or "_IW_GRDH_1SDH_" not in safe or pol not in BANDS:
        raise ValueError("Expected native Sentinel-1 IW GRDH HH/HV")
    mission, orbit, take = group.split("_")
    header = _element(annotation, "adsHeader")
    other = _element(calibration, "adsHeader")
    for tag, expected in (
        ("missionId", mission),
        ("productType", "GRD"),
        ("mode", "IW"),
        ("swath", "IW"),
        ("polarisation", pol),
        ("imageNumber", "001" if pol == "HH" else "002"),
    ):
        if _text(header, tag) != expected or _text(other, tag) != expected:
            raise ValueError("Band metadata mismatch")
    for tag, number in (
        ("absoluteOrbitNumber", int(orbit)),
        ("missionDataTakeId", int(take, 16)),
    ):
        if int(_text(header, tag)) != number or int(_text(other, tag)) != number:
            raise ValueError("Acquisition group mismatch")
    for tag, stamp in zip(("startTime", "stopTime"), safe.split("_")[4:6], strict=True):
        raw = _text(header, tag)
        if (
            raw != _text(other, tag)
            or datetime.fromisoformat(raw).strftime("%Y%m%dT%H%M%S") != stamp
        ):
            raise ValueError("Acquisition time mismatch")


def prepare_band(safe: str, pol: str, annotation: Path, calibration: Path) -> Band:
    """Validate the product, line clock, geometry and grid before reading DNs."""
    root, lut = _xml(annotation), _xml(calibration)
    _check_headers(safe, pol, root, lut)
    image = _element(root, "imageAnnotation/imageInformation")
    if (
        float(_text(image, "rangePixelSpacing")) != 10
        or float(_text(image, "azimuthPixelSpacing")) != 10
        or _text(root, ".//thermalNoiseCorrectionPerformed") != "false"
        or not 0.001 < float(_text(image, "azimuthTimeInterval")) < 0.002
    ):
        raise ValueError("Incompatible native spacing, timing or noise processing")
    width = int(_text(image, "numberOfSamples"))
    height = int(_text(image, "numberOfLines"))
    grid = _element(root, "geolocationGrid/geolocationGridPointList")
    if len(grid) < 4 or len(grid) != int(grid.attrib["count"]):
        raise ValueError("Incomplete location grid")
    points = [
        [_text(p, k) for k in ("line", "pixel", "azimuthTime", "latitude", "longitude")]
        for p in grid
    ]
    clock = [
        _text(image, k)
        for k in (
            "productFirstLineUtcTime",
            "productLastLineUtcTime",
            "azimuthTimeInterval",
        )
    ]
    vectors = _element(lut, "calibrationVectorList")
    cal = Calibrator(str(calibration))
    lines, pixels, values = cal.lut_lines, cal.lut_pixels, cal.lut_values
    if (
        len(vectors) != int(vectors.attrib["count"])
        or len(lines) != len(vectors)
        or min(len(lines), len(pixels)) < 2
        or not np.all(np.diff(lines) > 0)
        or not np.all(np.diff(pixels) > 0)
        or not np.all(np.isfinite(values) & (values > 0))
        or any(
            _text(v, "pixel").split() != _text(vectors[0], "pixel").split()
            for v in vectors
        )
    ):
        raise ValueError("Incomplete or inconsistent calibration grid")
    return Band(pol, digest([safe, clock, points]), width, height, cal)


def check_window(bands: tuple[Band, Band], window: list[int]) -> None:
    if len(window) != 4 or any(type(n) is not int for n in window):
        raise ValueError("Expected integer native offsets and dimensions")
    x, y, w, h = window
    if (
        tuple(b.polarization for b in bands) != BANDS
        or len({(b.grid, b.width, b.height) for b in bands}) != 1
        or (w, h) != (512, 512)
        or min(x, y) < 0
        or x + w > bands[0].width
        or y + h > bands[0].height
    ):
        raise ValueError(
            "Expected registered native HH then HV and bounded 512 px window"
        )
    for band in bands:
        cal = band.calibration
        if not (
            cal.lut_lines[0] <= y <= y + h - 1 <= cal.lut_lines[-1]
            and cal.lut_pixels[0] <= x <= x + w - 1 <= cal.lut_pixels[-1]
        ):
            raise ValueError("Window would extrapolate calibration")


def detect(
    bands: tuple[Band, Band],
    window: list[int],
    raw: tuple[Array, Array],
    *,
    expected_sha256: str,
) -> Row:
    """Run frozen candidate generation only after exact calibrated replay."""
    check_window(bands, window)
    x, y, w, h = window
    calibrated = []
    for band, dn in zip(bands, raw, strict=True):
        if dn.shape != (h, w) or dn.dtype != np.uint16:
            raise ValueError("Expected unsigned native measurements")
        calibrated.append(band.calibration.to_sigma0_db(dn, y, x))
    values = np.ascontiguousarray(calibrated, dtype="<f4")
    if (
        not np.isfinite(values).all()
        or hashlib.sha256(values.tobytes()).hexdigest() != expected_sha256
    ):
        raise ValueError("Calibrated window differs from independent raster digest")
    settings, _ = frozen_settings()
    candidates, support = generate(values, polarizations=BANDS, settings=settings)
    if not support["evaluated_pixels"]:
        raise ValueError("No valid background support")
    return {
        "sigma0_sha256": expected_sha256,
        "support": support,
        "candidates": candidates,
        "classifier_scored": False,
        "operational_alert": False,
    }
