"""Decode approved Phase 9D crops and recount saved detector outputs offline."""

from __future__ import annotations

import hashlib
import math
from typing import Any

import numpy as np

from agents import navigation_intake as intake
from agents import phase8f_score as scoring
from agents import phase8f_sources as src
from agents import phase8gd_plan, phase9a, phase9b_acquire
from agents import phase9c_native as native
from agents import phase9d_acquire as acquisition
from agents.calibration import CalibrationError
from agents.navigation_measurements import Measurement
from agents.phase9b_windows import WindowError
from agents.phase9d_sources import ROOT

Row = dict[str, Any]


def decode(entry: Row, manifest: Row) -> tuple[np.ndarray[Any, Any], Row]:
    pending = phase9b_acquire._requests(entry)
    states = manifest["tiles"]
    for k in pending:
        if "failure" in states[k]:
            raise WindowError(states[k]["failure"])
    hit = entry["candidate"]
    folder, archive = src.annotations(ROOT, hit, True)
    if archive != entry["archive"]:
        raise ValueError("Changed annotation")

    def read(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        key = phase8gd_plan.key(prefix, item, offset, length)
        if key not in pending:
            raise ValueError("Unplanned tile")
        pending.pop(key)
        return acquisition.tile(key, length, states[key]["sha256"])

    window = entry["window"]
    raw = []
    calibrated = []
    checks = []
    for pol in native.BANDS:
        doc, cal = intake._metadata(folder, hit, pol)
        tif = native.raster(folder, archive, pol)
        tiles, rect = intake._plan(tif, cal, window, doc)
        band = entry["plan"][pol]
        if (
            rect != band["storage_xywh"]
            or tif.spans != band["directory"]
            or [tif.tile_width, tif.tile_height] != band["tile_size"]
            or tif.ranges(tiles) != band["tile_xy_offset_length"]
        ):
            raise ValueError("Changed storage plan")
        try:
            dn = np.ascontiguousarray(tif.decode(read, window, tiles), dtype="<u2")
        except ValueError as exc:
            if "TIFF" not in str(exc) or "Unauthorized" in str(exc):
                raise
            raise WindowError("decode") from exc
        if dn.shape != (512, 512) or not dn.all():
            raise WindowError("invalid_sample")
        try:
            sigma, cal_check = intake._calibrate(dn, cal, *window[:2])
        except (ValueError, CalibrationError) as exc:
            raise WindowError("calibration") from exc
        raw.append(dn)
        calibrated.append(sigma)
        checks.append(cal_check)
    if pending:
        raise ValueError("Missing planned tile")
    image = np.ascontiguousarray(calibrated, dtype="<f4")
    if not np.isfinite(image).all() or (image <= -60).any():
        raise WindowError("incomplete_support")
    return image, dict(
        dn_sha256=hashlib.sha256(np.stack(raw).tobytes()).hexdigest(),
        sigma_sha256=hashlib.sha256(image.tobytes()).hexdigest(),
        calibration=checks,
    )


def compare(entry: Row, ranked: Row) -> Row:
    """Count one match per forecast and list. Use the first qualifying peak
    in frozen rank order for the descriptive contrast summaries.
    """
    rows = ranked["rows"]
    ref = ranked["reference"]["rows"]
    if (
        ranked["rule"] != phase9a.RULE
        or ranked["hh_cutoff_db"] != phase9a.HH_CUTOFF_DB
        or [(p["xy"], p["reason"]) for p in rows]
        != [(p["xy"], p["reason"]) for p in ref]
        or ranked["priority_xy"] != [p["xy"] for p in ref if p["reason"] != "defer"]
        or ranked["strict_xy"] != [p["xy"] for p in rows if p["strict"]]
    ):
        raise ValueError("Changed ranking or order")
    for p in rows:
        hh = p["hh_contrast_3_db"]
        if not math.isfinite(hh) or p["strict"] is not (
            p["reason"] == "dual" and hh > phase9a.HH_CUTOFF_DB
        ):
            raise ValueError("Strict subset drift")
    x, y = entry["forecast"]["target"]
    left, top = entry["window"][:2]
    target = (x - left, y - top)
    full = scoring.window(rows, target)
    strict = scoring.window([p for p in rows if p["strict"]], target)
    # All raw peaks (including deferred peaks) contribute to raw coverage.
    raw = scoring.window([dict(p, reason="raw") for p in rows], target)
    result: Row = dict(
        raw=full["detector"]["within"],
        priority=full["ranked"]["within"],
        strict=strict["ranked"]["within"],
        chance=dict(
            raw=raw["chance"], priority=full["chance"], strict=strict["chance"]
        ),
        loss=None,
        trigger_types=[],
        contrast=None,
    )
    near = [
        i
        for i, p in enumerate(rows)
        if p["reason"] != "defer"
        and math.dist(p["xy"], target) * scoring.PIXEL_M <= 100
    ]
    kept = [i for i in near if rows[i]["strict"]]
    if len(near) != result["priority"]["100"] or len(kept) != result["strict"]["100"]:
        raise ValueError("Proximity mismatch")
    if near:
        i = (kept or near)[0]
        hv = ref[i]
        result["contrast"] = dict(
            hh_3_db=rows[i]["hh_contrast_3_db"],
            hv_peak_db=hv["hv_threshold_db"]
            + hv["hv_margin_db"]
            - hv["hv_background_db"],
        )
        if not kept:
            reasons = sorted({rows[j]["reason"] for j in near})
            result["loss"] = "contrast" if "dual" in reasons else "dual_trigger"
            if result["loss"] == "dual_trigger":
                result["trigger_types"] = reasons
    return result
