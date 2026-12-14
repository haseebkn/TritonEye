"""External ice and wave context for Phase 8A challenge windows.

Context comes only from public maps that are independent of the radar image:

- Ice: NOAA/NSIDC MASIE-NH daily 4 km sea ice extent (G02186, ice_only
  GeoTIFF). Ice is present in a window when any 4 km MASIE ice cell lies
  within the window radius plus one cell diagonal.
- Waves: PacIOOS WaveWatch III global 0.5 degree hourly significant wave
  height (Thgt), GFS forced. This is a model, not an observation. Rough water
  is Hs >= 2.5 m (WMO code 3700 "rough" lower bound) at the nearest
  non-missing model node within 0.75 degree, at the hour closest to the
  acquisition midpoint. UnavailableError before 2017-01-01.

Neither layer is used to claim that a window contains or lacks a vessel.
All downloads stay under the Phase 8A Google Drive root. Rows record the
SHA-256 of every context file so offline replays can verify them.
"""

import csv
import hashlib
import io
import json
import math
import struct
from datetime import UTC, datetime, timedelta

from agents.ais_validation import parse_utc
from agents.phase8a_r2r import UnavailableError, _get
from agents.public_cache import publish_once, read_metadata

MASIE = "https://noaadata.apps.nsidc.org/NOAA/G02186/geotiff/4km/ice_only"
WW3 = "https://pae-paha.pacioos.hawaii.edu/erddap/griddap/ww3_global.csv"
HOSTS = {"noaadata.apps.nsidc.org", "pae-paha.pacioos.hawaii.edu"}
ROUGH_HS_M = 2.5
WW3_START = datetime(2017, 1, 2, tzinfo=UTC)
_SIDE = 6144
_CELL = 4000.0
_ORIGIN = 12288000.0
_A = 6378137.0
_E = 0.0818191908426215


def _t(phi):
    s = math.sin(phi)
    return math.tan(math.pi / 4 - phi / 2) / ((1 - _E * s) / (1 + _E * s)) ** (_E / 2)


_PC = math.radians(60.0)
_MC = math.cos(_PC) / math.sqrt(1 - _E**2 * math.sin(_PC) ** 2)
_TC = _t(_PC)


def masie_xy(lon, lat):
    """WGS84 polar stereographic, true scale 60N, central meridian 80W."""
    rho = _A * _MC * _t(math.radians(lat)) / _TC
    d = math.radians(lon + 80.0)
    return rho * math.sin(d), -rho * math.cos(d)


def _tags(data):
    if data[:4] != b"II*\x00":
        raise ValueError("Unexpected MASIE TIFF header")
    off = struct.unpack("<I", data[4:8])[0]
    (n,) = struct.unpack("<H", data[off : off + 2])
    size = {1: 1, 2: 1, 3: 2, 4: 4, 5: 8, 12: 8}
    code = {1: "B", 3: "H", 4: "I", 12: "d"}
    tags = {}
    for i in range(n):
        tag, typ, cnt = struct.unpack(
            "<HHI", data[off + 2 + 12 * i : off + 10 + 12 * i]
        )
        raw = data[off + 10 + 12 * i : off + 14 + 12 * i]
        nbytes = size[typ] * cnt
        if nbytes > 4:
            (ptr,) = struct.unpack("<I", raw)
            raw = data[ptr : ptr + nbytes]
        if typ == 2:
            tags[tag] = raw[:cnt]
        elif typ == 5:
            tags[tag] = struct.unpack(f"<{2 * cnt}I", raw[:nbytes])
        else:
            tags[tag] = struct.unpack(f"<{cnt}{code[typ]}", raw[:nbytes])
    return tags


class Masie:
    """One verified MASIE day, read from G: without memory mapping."""

    def __init__(self, data):
        t = _tags(data)
        if (
            t[256] != (_SIDE,)
            or t[257] != (_SIDE,)
            or t[258] != (8,)
            or t[259] != (1,)
            or t[278] != (1,)
            or t[33550][:2] != (_CELL, _CELL)
            or t[33922][3:5] != (-_ORIGIN, _ORIGIN)
            or t[34736] != (60.0, -80.0, 1.0, 0.0, 0.0, 298.257223563, 6378137.0)
            or len(t[273]) != _SIDE
        ):
            raise ValueError("Unexpected MASIE grid or projection")
        self.data = data
        self.rows = t[273]

    def value(self, row, col):
        if not (0 <= row < _SIDE and 0 <= col < _SIDE):
            raise ValueError("Outside MASIE grid")
        return self.data[self.rows[row] + col]

    def ice(self, lon, lat, radius_m):
        x, y = masie_xy(lon, lat)
        reach = radius_m + _CELL * math.sqrt(2)
        r0 = int((_ORIGIN - y - reach) // _CELL)
        r1 = int((_ORIGIN - y + reach) // _CELL)
        c0 = int((x + _ORIGIN - reach) // _CELL)
        c1 = int((x + _ORIGIN + reach) // _CELL)
        cells = ice = 0
        for r in range(r0, r1 + 1):
            for c in range(c0, c1 + 1):
                cx = -_ORIGIN + (c + 0.5) * _CELL
                cy = _ORIGIN - (r + 0.5) * _CELL
                if math.hypot(cx - x, cy - y) > reach:
                    continue
                v = self.value(r, c)
                if v not in (0, 3):
                    raise ValueError("Unexpected MASIE ice_only value")
                cells += 1
                ice += v == 3
        return dict(cells=cells, ice_cells=ice)


class Context:
    def __init__(self, root, offline):
        self.root = root / "context"
        self.offline = offline
        self.receipts = {}

    def _fetch(self, url, path):
        receipt = path.with_name(path.name + ".json")
        if receipt.exists():
            meta = json.loads(read_metadata(receipt))
            data = read_metadata(path, 64 * 1024**2)
            if hashlib.sha256(data).hexdigest() != meta["sha256"]:
                raise ValueError("Changed context file")
            return data, meta
        if self.offline:
            raise UnavailableError("Context file not cached")
        data = _get(url, limit=64 * 1024**2, hosts=HOSTS)
        meta = dict(
            url=url,
            sha256=hashlib.sha256(data).hexdigest(),
            bytes=len(data),
            retrieved_at=datetime.now(UTC).isoformat(timespec="seconds"),
        )
        publish_once(path, data)
        publish_once(receipt, json.dumps(meta, sort_keys=True).encode())
        return data, meta

    def masie(self, when):
        day = when.astimezone(UTC)
        name = f"masie_ice_r00_v01_{day:%Y}{day.timetuple().tm_yday:03d}_4km.tif"
        data, meta = self._fetch(
            f"{MASIE}/{day:%Y}/{name}", self.root / "ice" / "masie" / name
        )
        return Masie(data), dict(source="NOAA/NSIDC MASIE-NH G02186 v1", **meta)

    def waves(self, when, bbox):
        when = when.astimezone(UTC)
        if when < WW3_START:
            return None, None
        hour = (when + timedelta(minutes=30)).replace(minute=0, second=0, microsecond=0)
        lon0, lat0, lon1, lat1 = bbox
        lo = [math.floor(v * 2) / 2 for v in (lat0 - 1, (lon0 - 1) % 360)]
        hi = [math.ceil(v * 2) / 2 for v in (lat1 + 1, (lon1 + 1) % 360)]
        if hi[1] <= lo[1]:
            raise ValueError("Scene crosses the WW3 longitude seam")
        url = (
            f"{WW3}?Thgt%5B({hour:%Y-%m-%dT%H:%M:%SZ})%5D%5B(0.0)%5D"
            f"%5B({lo[0]}):({hi[0]})%5D%5B({lo[1]}):({hi[1]})%5D"
        )
        key = hashlib.sha256(url.encode()).hexdigest()[:32]
        data, meta = self._fetch(url, self.root / "waves" / "ww3" / f"{key}.csv")
        rows = list(csv.reader(io.StringIO(data.decode("utf-8"))))
        if rows[:2] != [
            ["time", "depth", "latitude", "longitude", "Thgt"],
            ["UTC", "m", "degrees_north", "degrees_east", "meters"],
        ]:
            raise ValueError("Unexpected WW3 columns")
        nodes = []
        for r in rows[2:]:
            if parse_utc(r[0]) != hour:
                raise ValueError("Unexpected WW3 time")
            hs = float(r[4])
            if math.isfinite(hs):
                lon = float(r[3])
                nodes.append((lon - 360 if lon > 180 else lon, float(r[2]), hs))
        return nodes, dict(
            source="PacIOOS WaveWatch III global 0.5 deg (GFS forced model)",
            model_hour_utc=f"{hour:%Y-%m-%dT%H:%M:%SZ}",
            **meta,
        )


def wave_at(nodes, lon, lat):
    if nodes is None:
        return None
    best = None
    for nlon, nlat, hs in nodes:
        d = math.hypot((nlon - lon) * math.cos(math.radians(lat)), nlat - lat)
        if d <= 0.75 and (best is None or d < best[0]):
            best = (d, hs)
    return None if best is None else round(best[1], 2)


def describe(ice, hs):
    """Context strata from external layers only."""
    return dict(
        ice=ice["ice_cells"] > 0,
        masie_cells=ice["cells"],
        masie_ice_cells=ice["ice_cells"],
        ww3_hs_m=hs,
        rough_water=None if hs is None else hs >= ROUGH_HS_M,
    )
