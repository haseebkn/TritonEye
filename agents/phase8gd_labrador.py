"""Decode the four preplanned, unassigned Labrador context windows.

The caller replays the geographic and exposure guards, handles approval and
supplies a conditional range reader or a checked offline cache. Validate the
entire frozen plan locally before giving any tile request to that reader.
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import numpy as np

from agents import navigation_intake as intake
from agents import phase8f_sources, phase8gc
from agents.artifacts import digest
from agents.calibration import Calibrator
from agents.navigation_exposure import _xy
from agents.navigation_measurements import Measurement
from agents.navigation_window import _extent_m
from agents.phase8gc_archive import _Directory
from agents.phase8gc_halo import RADIUS, READ, SIDE
from agents.public_cache import read_metadata

Row = dict[str, Any]
Reader = Callable[[str, Measurement, int, int], bytes]
PLAN = "b5f9170779d3480f60f67cac084e852ac7d560f3df70326954a05f49c8d59c1d"
BANDS = ("HH", "HV")


class _Tiles(_Directory):
    """Keep the original TIFF decoder. Grant each checked tile span once."""

    _reader: Reader | None = None

    def _read(self, offset: int, length: int) -> bytes:
        if self._reading:
            return super()._read(offset, length)
        if self._reader is None or (offset, length) not in self._pending:
            raise ValueError("Unplanned or repeated measurement span")
        self._pending.remove((offset, length))
        data = self._reader(self.prefix, self.item, offset, length)
        if type(data) is not bytes or len(data) != length:
            raise ValueError("Incomplete tile bytes")
        return data

    def decode(
        self, read: Reader, window: list[int], tiles: set[tuple[int, int]]
    ) -> list[list[int]]:
        self._pending = {(start, size) for _, _, start, size in self.ranges(tiles)}
        self._reader = read
        try:
            values = self.read_window(*window, allowed_tiles=tiles)
            if self._pending:
                raise ValueError("Incomplete planned storage read")
            return values
        finally:
            self._reader = None


@dataclass
class _Prepared:
    group: str
    regime: str
    xml: bytes
    crop: list[int]
    context: list[int]
    bands: list[tuple[_Tiles, Calibrator, set[tuple[int, int]]]]


def _prepare(entry: Row) -> _Prepared:
    hit = phase8f_sources.candidate(entry["record"])
    hit["lon"], hit["lat"] = entry["center_lon_lat"]
    folder, archive = phase8f_sources.annotations(phase8gc.ROOT, hit, offline=True)
    if archive != entry["archive"] or hit["acquisition_group"] != entry["group"]:
        raise ValueError("Changed Labrador listing or annotations")
    meta = [intake._metadata(folder, hit, band) for band in BANDS]
    doc, x, y = intake._locate(meta[0][0], meta[1][0], hit)
    center = _xy(hit["lon"], hit["lat"])
    crop = [round(x) - SIDE // 2, round(y) - SIDE // 2, SIDE, SIDE]
    context = [crop[0] - RADIUS, crop[1] - RADIUS, READ, READ]
    if (
        crop != entry["evaluation_xywh"]
        or context != entry["context_xywh"]
        or _extent_m(context, doc, center) != entry["protection"]["crop_bound_m"]
    ):
        raise ValueError("Changed evaluation or context extent")

    bands = []
    for band, (_, cal) in zip(BANDS, meta, strict=True):
        name = f"measurement/iw-{band.lower()}.tiff"
        item = Measurement(name, *archive["listing"][name])
        tif = _Tiles(folder, archive["prefix"], item, online=False)
        tiles, rect = intake._plan(tif, cal, context, doc)
        if entry["plan"][band] != {
            "storage_xywh": rect,
            "bound_m": _extent_m(rect, doc, center),
            "tile_size": [tif.tile_width, tif.tile_height],
            "directory": tif.spans,
            "tile_xy_offset_length": tif.ranges(tiles),
        }:
            raise ValueError("Changed tile layout, directory or storage extent")
        bands.append((tif, cal, tiles))

    xml = read_metadata(folder / "annotation/iw-hh.xml")
    if (
        hashlib.sha256(xml).hexdigest()
        != archive["annotation_sha256"]["annotation/iw-hh.xml"]
    ):
        raise ValueError("Changed HH grid")
    return _Prepared(hit["acquisition_group"], entry["zone"], xml, crop, context, bands)


def _decode(
    window: _Prepared, read: Reader, *, region: str = "Labrador", epoch: str = "winter"
) -> Row:
    x, y = window.context[:2]
    dn = np.ascontiguousarray(
        [tif.decode(read, window.context, tiles) for tif, _, tiles in window.bands],
        dtype="<u2",
    )
    if dn.shape != (2, READ, READ):
        raise ValueError("Wrong native window dimensions")
    sigma = np.ascontiguousarray(
        [
            cal.to_sigma0_db(band, y, x)
            for band, (_, cal, _) in zip(dn, window.bands, strict=True)
        ],
        dtype="<f4",
    )
    return dict(
        region=region,
        regime=window.regime,
        epoch=epoch,
        xml=window.xml,
        window=window.crop,
        valid=np.isfinite(sigma) & (sigma > -60),
        acquisition_group=window.group,
        sigma_sha256=hashlib.sha256(sigma.tobytes()).hexdigest(),
        dn_sha256=hashlib.sha256(dn.tobytes()).hexdigest(),
        core_dn_sha256=hashlib.sha256(
            dn[:, RADIUS:-RADIUS, RADIUS:-RADIUS].tobytes()
        ).hexdigest(),
        core_sigma_sha256=hashlib.sha256(
            sigma[:, RADIUS:-RADIUS, RADIUS:-RADIUS].tobytes()
        ).hexdigest(),
    )


def load(plan: Row, read: Reader) -> list[Row]:
    """Return private validity masks and checksums. Never return amplitudes."""
    if digest(plan) != PLAN:
        raise ValueError("Expected frozen 8G-C acquisition plan")
    windows = [_prepare(entry) for entry in plan["entries"]]
    return [_decode(window, read) for window in windows]
