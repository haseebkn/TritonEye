"""Pinned MSM123 orbit and central slant-range metadata, without SAR pixels.

The digest binds normalized fields from the paired public annotations. It
does not authenticate the complete source XML or any measurement data.
"""

import json
import math
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

from agents import navigation_annotation as annotation
from agents import navigation_timing
from agents.artifacts import digest
from agents.navigation_annotation import _GRID, _one, _text
from agents.public_cache import PublicCacheError, publish_once, read_metadata

ORBIT_SHA256 = "937262805257d76173444ee97c95230e1655df8e28b9ccb808ee19c2fd39ecd5"
_CENTRAL = tuple(_GRID[i] for i in (5, 6, 9, 10))


def _number(node: ET.Element, field: str) -> float:
    value = float(_text(node, field))
    if not math.isfinite(value):
        raise PublicCacheError("Non-finite orbital annotation")
    return value


def _band(pol: str) -> tuple[dict[str, Any], dict[str, Any]]:
    body = annotation._download(pol)
    # Run the shared XML safety and grid checks before parsing the same
    # immutable bytes for extra fields. Do not refetch a second revision.
    timing = annotation._parse(body, pol)
    root = ET.fromstring(body.decode("utf-8-sig"))
    general = _one(root, "generalAnnotation")
    direction = _text(_one(general, "productInformation"), "pass")
    states = _one(general, "orbitList")
    if (
        direction != "Ascending"
        or states.get("count") != "16"
        or len(states) != 16
        or any(
            state.tag != "orbit" or _text(state, "frame") != "Earth Fixed"
            for state in states
        )
    ):
        raise PublicCacheError("Unexpected pass, orbit count or reference frame")
    orbits = []
    for state in states[6:10]:
        position, velocity = _one(state, "position"), _one(state, "velocity")
        orbits.append(
            [
                _text(state, "time"),
                *(
                    _number(vector, axis)
                    for vector in (position, velocity)
                    for axis in "xyz"
                ),
            ]
        )
    points = {}
    grid = _one(_one(root, "geolocationGrid"), "geolocationGridPointList")
    for point in grid:
        key = int(_text(point, "line")), int(_text(point, "pixel"))
        if key in _CENTRAL:
            points[key] = [
                *key,
                _number(point, "slantRangeTime"),
                _number(point, "incidenceAngle"),
                _number(point, "height"),
            ]
    return timing, {
        "pass": direction,
        "orbits": orbits,
        "points": [points[key] for key in _CENTRAL],
    }


def _extract() -> dict[str, Any]:
    (vv, first), (vh, second) = (_band(pol) for pol in ("VV", "VH"))
    if vv["timing"] != vh["timing"] or vv["points"] != vh["points"]:
        raise PublicCacheError("VV and VH timing or geolocation grids disagree")
    timing = {
        "headers": [vv["header"], vh["header"]],
        "timing": vv["timing"],
        "points": [vv["points"][key] for key in _GRID],
    }
    if digest(timing) != navigation_timing.EXTRACT:
        raise PublicCacheError("Unrecognized timing or scene identity")
    if digest(first) != digest(second):
        raise PublicCacheError("VV and VH orbit or range fields disagree")
    if digest(first) != ORBIT_SHA256:
        raise PublicCacheError("Unrecognized orbit extract")
    return first


def ensure_orbit(folder: Path, *, offline: bool = True) -> dict[str, Any]:
    """Verify a cached extract or explicitly rebuild a missing one from XML."""
    path = folder / "MSM123_orbit.json"
    if folder.is_symlink() or path.is_symlink():
        raise PublicCacheError("Unsafe orbit path")
    if not path.exists():
        if offline is not False:
            raise PublicCacheError("Missing offline MSM123 orbit extract")
        text = json.dumps(_extract(), separators=(",", ":"), allow_nan=False)
        publish_once(path, (text + "\n").encode())
    record: dict[str, Any] = json.loads(read_metadata(path, 65536))
    if digest(record) != ORBIT_SHA256:
        raise PublicCacheError("Cached orbit digest mismatch")
    return record
