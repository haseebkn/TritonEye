"""Height of mean sea level above the WGS84 ellipsoid, from the public EGM96 grid.

Radar range depends on the real sea surface. Across the study area it lies up to
about 60 m above the ellipsoid, which moves a ship by tens of metres in range.
Source: US NGA EGM96 15-minute grid (public domain), as published by OSGeo.
"""

import math
import struct
from pathlib import Path

from agents.artifacts import sha256_file

URL = "https://download.osgeo.org/proj/vdatum/egm96_15/egm96_15.gtx"
HOSTS = {"download.osgeo.org"}
SHA256 = "c02a6eb70a7a78efebe5adf3ade626eb75390e170bb8b3f36136a2c28f5326a0"
_ROWS, _COLS, _STEP = 721, 1440, 0.25


def undulation(path: Path, points: list[tuple[float, float]]) -> list[float]:
    """Bilinear geoid height in metres at each longitude and latitude."""
    if sha256_file(path) != SHA256:
        raise ValueError("Unverified geoid grid")
    data = path.read_bytes()
    header = struct.unpack_from(">4d2i", data)
    if header != (-90.0, -180.0, _STEP, _STEP, _ROWS, _COLS):
        raise ValueError("Unexpected geoid layout")

    def node(row: int, col: int) -> float:
        index = row * _COLS + col % _COLS
        value: float = struct.unpack_from(">f", data, 40 + 4 * index)[0]
        if not -110 < value < 90:
            raise ValueError("Invalid geoid height")
        return value

    result = []
    for lon, lat in points:
        if not (-180 <= lon <= 180 and -90 <= lat < 90):
            raise ValueError("Invalid geoid position")
        y, x = (lat + 90) / _STEP, (lon + 180) / _STEP
        i, j = math.floor(y), math.floor(x)
        v, u = y - i, x - j
        south = (1 - u) * node(i, j) + u * node(i, j + 1)
        north = (1 - u) * node(i + 1, j) + u * node(i + 1, j + 1)
        result.append((1 - v) * south + v * north)
    return result
