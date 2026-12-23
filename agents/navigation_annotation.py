"""Reproduce the MSM123 timing extract from two public annotation XML files.

Only the normalized fields used by navigation_timing are pinned. The digest
does not attest to other XML fields, measurement objects or raw response bytes.
"""

import json
import xml.etree.ElementTree as ET
from contextlib import closing
from http.client import HTTPException, HTTPSConnection
from itertools import product
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from agents.artifacts import digest
from agents.navigation_timing import _ROOT, EXTRACT
from agents.public_cache import PublicCacheError, publish_once, read_metadata

_SCENE = "S1A_IW_GRDH_1SDV_20231224T212449_20231224T212517_051802_0641E5_A685"
_URLS = {
    pol: f"{_ROOT}{_SCENE}/annotation/iw-{pol.lower()}.xml" for pol in ("VV", "VH")
}
_MAX_XML = 8 * 1024 * 1024
_HEADER = (
    "absoluteOrbitNumber",
    "missionDataTakeId",
    "missionId",
    "mode",
    "polarisation",
    "productType",
    "startTime",
    "stopTime",
)
_TIMING = (
    "azimuthPixelSpacing",
    "azimuthTimeInterval",
    "numberOfLines",
    "numberOfSamples",
    "productFirstLineUtcTime",
    "productLastLineUtcTime",
    "rangePixelSpacing",
)
_FIELDS = ("line", "pixel", "latitude", "longitude", "azimuthTime")
_GRID = tuple(product((8008, 10010, 12012, 14014), (19230, 20512, 21794, 23076)))


def _download(pol: str) -> bytes:
    """Never follow redirects or accept a caller-supplied location."""
    target = urlsplit(_URLS[pol])
    try:
        with closing(HTTPSConnection(target.netloc, timeout=30)) as conn:
            conn.request(
                "GET",
                target.path,
                headers={"User-Agent": "TritonEye/public-navigation"},
            )
            with conn.getresponse() as response:
                if response.status != 200:
                    raise PublicCacheError(f"Annotation HTTP {response.status}")
                declared = response.getheader("Content-Length")
                body = response.read(_MAX_XML + 1)
                if not 0 < len(body) <= _MAX_XML or (
                    declared is not None and declared != str(len(body))
                ):
                    raise PublicCacheError("Empty, truncated or oversized annotation")
                return body
    except (HTTPException, OSError) as exc:
        raise PublicCacheError("Public annotation request failed") from exc


def _one(parent: ET.Element, tag: str) -> ET.Element:
    matches = parent.findall(tag)
    if len(matches) != 1:
        raise PublicCacheError("Missing or repeated annotation field")
    return matches[0]


def _text(parent: ET.Element, tag: str) -> str:
    node = _one(parent, tag)
    if len(node) or not node.text or not node.text.strip():
        raise PublicCacheError("Invalid annotation scalar")
    return node.text.strip()


def _parse(body: bytes, pol: str) -> dict[str, Any]:
    if not 0 < len(body) <= _MAX_XML or b"\x00" in body or b"<!DOCTYPE" in body:
        raise PublicCacheError("Unsafe annotation XML")
    try:
        root = ET.fromstring(body.decode("utf-8-sig"))
    except (ET.ParseError, UnicodeDecodeError) as exc:
        raise PublicCacheError("Malformed annotation XML") from exc
    if root.tag != "product":
        raise PublicCacheError("Expected a Sentinel-1 product annotation")
    header = _one(root, "adsHeader")
    if _text(header, "polarisation") != pol:
        raise PublicCacheError("Incorrect annotation polarization")
    timing = _one(_one(root, "imageAnnotation"), "imageInformation")
    grid = _one(_one(root, "geolocationGrid"), "geolocationGridPointList")
    if not len(_GRID) <= len(grid) <= 4096 or grid.get("count") != str(len(grid)):
        raise PublicCacheError("Invalid annotation grid count")
    points: dict[tuple[int, int], list[str]] = {}
    for point in grid:
        row = [_text(point, field) for field in _FIELDS]
        key = (int(row[0]), int(row[1]))
        if point.tag != "geolocationGridPoint" or key in points:
            raise PublicCacheError("Unexpected or repeated grid point")
        points[key] = row
    if not points.keys() >= set(_GRID):
        raise PublicCacheError("Incomplete local annotation grid")
    return {
        "header": {k: _text(header, k) for k in _HEADER},
        "timing": {k: _text(timing, k) for k in _TIMING},
        "points": points,
    }


def _extract() -> dict[str, Any]:
    vv, vh = (_parse(_download(pol), pol) for pol in ("VV", "VH"))
    if vv["timing"] != vh["timing"] or vv["points"] != vh["points"]:
        raise PublicCacheError("VV and VH annotation timing or grids disagree")
    result = {
        "headers": [vv["header"], vh["header"]],
        "timing": vv["timing"],
        "points": [vv["points"][key] for key in _GRID],
    }
    if digest(result) != EXTRACT:
        raise PublicCacheError("Unrecognized annotation extract")
    return result


def ensure_annotation(folder: Path, *, offline: bool = True) -> Path:
    """Verify existing evidence or build a missing extract on explicit opt-in."""
    path = folder / "MSM123_annotation.json"
    if folder.is_symlink() or path.is_symlink():
        raise PublicCacheError("Unsafe annotation path")
    if not path.exists():
        if offline is not False:
            raise PublicCacheError("Missing offline MSM123 annotation extract")
        text = json.dumps(_extract(), separators=(",", ":"))
        publish_once(path, (text + "\n").encode())
    if digest(json.loads(read_metadata(path, 65536))) != EXTRACT:
        raise PublicCacheError("Cached annotation digest mismatch")
    return path
