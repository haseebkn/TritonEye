"""Native radar forecasts and TIFF directory byte-range plans for Phase 9D.

Reads only cached XML annotations/calibrations and TIFF IFD directory headers.
Never requests, downloads, or decodes any Sentinel-1 measurement pixel tile.
"""

from __future__ import annotations

from typing import Any

from agents import navigation_intake as intake
from agents import phase8f_geoid
from agents import phase8f_sources as src
from agents import phase9c_native as native9c
from agents import phase9d_sources as sources
from agents.navigation_measurements import Measurement
from agents.phase8gc_archive import _Directory
from agents.public_cache import read_metadata

Row = dict[str, Any]
BANDS = ("HH", "HV")


class NativePlanner:
    """Caches per-slice TIFF directory headers and validates target windows."""

    def __init__(self, *, online: bool) -> None:
        self.online = online
        self._grid = src.geoid_grid(offline=not online)
        self._dirs: dict[tuple[str, str], _Directory] = {}
        self._meta: dict[tuple[str, str], tuple[Row, Any]] = {}

    def _directory(
        self, product_id: str, folder: Any, archive: Row, band: str
    ) -> _Directory:
        key = (product_id, band)
        if key not in self._dirs:
            name = f"measurement/iw-{band.lower()}.tiff"
            item = Measurement(name, *archive["listing"][name])
            self._dirs[key] = _Directory(folder, archive["prefix"], item, self.online)
        return self._dirs[key]

    def _metadata(
        self, product_id: str, folder: Any, hit: Row, band: str
    ) -> tuple[Row, Any]:
        key = (product_id, band)
        if key not in self._meta:
            self._meta[key] = intake._metadata(folder, hit, band)
        return self._meta[key]

    def plan_target(self, row: Row) -> tuple[Row | None, str]:
        """Compute native forecast and storage plan without reading any pixel tile."""
        hit = row["candidate"]
        pid = hit["product_id"]
        folder, archive = src.annotations(sources.ROOT, hit, offline=True)
        if archive != row["archive"]:
            raise ValueError("Phase 9D annotation archive mismatch")
        (level,) = phase8f_geoid.undulation(self._grid, [(row["lon"], row["lat"])])
        try:
            forecast = native9c.model(row, folder, level)
        except ValueError:
            return None, "native_forecast_failed"

        window = forecast["window"]
        doc_hh, _ = self._metadata(pid, folder, hit, "HH")
        timing = doc_hh["timing"]
        width, height = int(timing["numberOfSamples"]), int(timing["numberOfLines"])
        x, y, w, h = window
        if x < 0 or y < 0 or x + w > width or y + h > height:
            return None, "window_outside_image"

        xml = read_metadata(folder / "annotation/iw-hh.xml")
        plan: dict[str, Row] = {}
        for band in BANDS:
            doc, cal = self._metadata(pid, folder, hit, band)
            tif = self._directory(pid, folder, archive, band)
            try:
                tiles, rect = intake._plan(tif, cal, window, doc)
                radius = native9c.extent(xml, rect, row["lon"], row["lat"])
            except ValueError:
                return None, "native_storage_ineligible"
            if not 0 < radius <= 20000:
                return None, "storage_radius_exceeded"
            plan[band] = dict(
                storage_xywh=rect,
                tile_size=[tif.tile_width, tif.tile_height],
                directory=tif.spans,
                tile_xy_offset_length=tif.ranges(tiles),
                bound_m=radius,
            )
        return dict(row, forecast=forecast, window=window, plan=plan), ""
