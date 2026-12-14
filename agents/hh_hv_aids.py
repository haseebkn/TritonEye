"""Review-only proximity to charted aids in five NL research areas.

Charted positions cannot establish deployment, identity or absence. Always
retain the original radar candidate and its shoreline decision.
"""

import json
import math
from functools import lru_cache
from typing import Any, NamedTuple

from agents.artifacts import REPO_ROOT, digest
from agents.public_cache import read_metadata

CONFIG = REPO_ROOT / "configs/candidates/hh_hv_aids_v1.json"
AID_SHA256 = "b0a9d977d0869ef1718953698b58e88b8720a2eaa637087e33a65ee094c5fe08"
RADIUS_M = 20.0
_EARTH_M = 6_371_008.8


class _Aid(NamedTuple):
    id: str
    lon: float
    lat: float
    kind: str
    schedule: str


def _degrees(dms: str) -> float:
    d, m, s = map(float, dms.split())
    return d + m / 60 + s / 3600


@lru_cache(maxsize=1)
def _inventory() -> tuple[_Aid, ...]:
    """Pin the canonical inventory once per process, including source details."""
    config = json.loads(read_metadata(CONFIG))
    if digest(config) != AID_SHA256:
        raise ValueError("Unexpected navigation aid inventory")
    return tuple(
        _Aid(
            r["id"],
            -_degrees(r["west"]),
            _degrees(r["north"]),
            r["kind"],
            r["schedule"],
        )
        for r in config["aids"]
    )


def _distance(lon: float, lat: float, aid: _Aid) -> float:
    p, q = math.radians(lat), math.radians(aid.lat)
    a = (
        math.sin((p - q) / 2) ** 2
        + math.cos(p) * math.cos(q) * math.sin(math.radians(lon - aid.lon) / 2) ** 2
    )
    return 2 * _EARTH_M * math.asin(math.sqrt(min(1.0, a)))


def screen(lon: float, lat: float) -> dict[str, Any]:
    """Flag a candidate in decimal degrees for separate navigation-aid review.

    Use precise native geometry. Report the nearest qualifying marker and
    all qualifying IDs by distance. A miss describes this inventory only.
    """
    if (
        isinstance(lon, bool)
        or isinstance(lat, bool)
        or not -180 <= lon <= 180
        or not -90 <= lat <= 90
    ):
        raise ValueError("Expected finite longitude and latitude in degrees")

    # Only a cheap latitude bound is needed for this small inventory.
    hits = []
    for aid in _inventory():
        if abs(lat - aid.lat) > RADIUS_M / 110_000:
            continue
        metres = _distance(lon, lat, aid)
        if metres <= RADIUS_M:
            hits.append((metres, aid))
    hits.sort()
    closest = hits[0][1] if hits else None
    return {
        "nearby": bool(hits),
        "id": closest.id if closest else None,
        "distance_m": round(hits[0][0], 1) if hits else None,
        "kind": closest.kind if closest else None,
        "schedule": closest.schedule if closest else None,
        "nearby_ids": [aid.id for _, aid in hits],
    }
