"""Read-only aggregate check of the three frozen NL collection windows.

Run python -m scripts.collection_receipt [--verify] with the local archives.
Only the standard library and lightweight repository readers are needed.
"""

import argparse
import json
import math
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from agents.ais_validation import finite_number, parse_utc, valid_mmsi
from agents.scene_watch import read_ais_window

ROOT = Path(__file__).resolve().parents[1]
RECEIPT = ROOT / "docs/evidence/collection_receipt_20261211.json"
MANIFEST = Path("reservations/targeted_collection/v0.1.0/manifest.json")
PRODUCT = re.compile(
    r"(S1[A-D])_IW_GRDH_1SDH_\d{8}T\d{6}_\d{8}T\d{6}_(\d{6})_([A-F0-9]{6})"
    r"_[A-F0-9]{4}(?:_COG)?(?:\.SAFE)?"
)


def _time(value: str) -> datetime:
    t = parse_utc(value, allow_naive=True)
    if t is None:
        raise ValueError("Unusable archive timestamp")
    return t


def _ring(geometry: dict[str, Any]) -> list[list[float]]:
    if geometry["type"] != "Polygon" or len(geometry["coordinates"]) != 1:
        raise ValueError("Expected a simple polygon")
    points: list[list[float]] = geometry["coordinates"][0]
    if len(points) < 4 or points[0] != points[-1]:
        raise ValueError("Incomplete polygon")
    return points


def _inside(x: float, y: float, ring: list[list[float]]) -> bool:
    """Even-odd rule with boundary for the cached NL footprint rings."""
    inside = False
    for (a, b), (c, d) in zip(ring, ring[1:]):
        if min(a, c) <= x <= max(a, c) and min(b, d) <= y <= max(b, d):
            if abs((x - a) * (d - b) - (y - b) * (c - a)) < 1e-12:
                return True
        if (b > y) != (d > y) and x < a + (y - b) * (c - a) / (d - b):
            inside = not inside
    return inside


def _window(
    plan: dict[str, Any],
    archive: Path,
    products: list[dict[str, Any]],
    beats: list[datetime],
    minimum_speed: float,
) -> dict[str, Any]:
    start, end = _time(plan["collection_start_utc"]), _time(plan["collection_end_utc"])
    mid = start + (end - start) / 2
    margin = math.ceil((end - mid).total_seconds() / 60)
    observations = read_ais_window(str(archive), mid.isoformat(), margin)
    if observations.status not in {"readable", "empty"}:
        raise ValueError(f"AIS window is {observations.status}")
    grid = tuple(plan["target_cell"]["grid"])
    seen = set()
    identities = set()
    cell = moving = unknown_speed = 0
    for row in observations.rows:
        t = _time(row["timestamp"])
        x, y = float(row["lon"]), float(row["lat"])
        identity = valid_mmsi(row["mmsi"])
        key = (
            identity,
            t,
            x,
            y,
            row.get("speed_knots"),
            row.get("course_deg"),
            row.get("length"),
        )
        if not start <= t <= end or key in seen:
            continue
        seen.add(key)
        if (math.floor(x / 0.1), math.floor(y / 0.1)) == grid:
            cell += 1
            identities.add(identity)
            speed = finite_number(row.get("speed_knots"))
            if speed is None or not 0 <= speed < 102.3:
                unknown_speed += 1
            elif speed >= minimum_speed:
                moving += 1

    times = [start, *sorted(t for t in beats if start <= t <= end), end]
    planned = plan["planned_native_group"]
    corners = _ring(plan["target_cell"]["geometry"])
    groups = set()
    for product in products:
        match = PRODUCT.fullmatch(product["Name"])
        if not match:
            continue
        group = "_".join(match.groups())
        if group.rsplit("_", 1)[0] != planned.rsplit("_", 1)[0]:
            continue
        dates = product["ContentDate"]
        if _time(dates["Start"]) > end or _time(dates["End"]) < start:
            continue
        footprint = _ring(product["GeoFootprint"])
        if all(_inside(x, y, footprint) for x, y in corners):
            groups.add(group)
    status = "held_no_candidate"
    if groups:
        status = "group_match_only" if groups == {planned} else "held_datatake_mismatch"
    return {
        "reservation": plan["id"],
        "collection_start_utc": plan["collection_start_utc"],
        "collection_end_utc": plan["collection_end_utc"],
        "planned_native_group": planned,
        "cached_candidate_groups": sorted(groups),
        "status": status,
        "window_reports": len(seen),
        "cell_reports": cell,
        "cell_distinct_id_count": len(identities),
        "cell_moving_reports": moving,
        "cell_unknown_speed_reports": unknown_speed,
        "connected_heartbeats": len(times) - 2,
        "max_heartbeat_gap_seconds_including_edges": round(
            max((b - a).total_seconds() for a, b in zip(times, times[1:])), 2
        )
        if len(times) > 2
        else None,
    }


def build_receipt(root: Path) -> dict[str, Any]:
    manifest = json.loads((root / MANIFEST).read_text(encoding="utf-8-sig"))
    config = root / "configs/reservations/targeted_collection_v010.json"
    minimum = json.loads(config.read_text(encoding="utf-8-sig"))["minimum_speed_knots"]
    archive = root / "data/raw/ais_stream"
    records = root / "data/watch/records/newfoundland_labrador"
    products = [
        json.loads(path.read_text(encoding="utf-8-sig"))["catalogue"]
        for path in records.glob("*.json")
    ]
    journals = list(archive.glob("coverage_*.jsonl"))
    if not products or not journals:
        raise ValueError("Local catalogue and coverage journals required")
    beats = []
    for journal in journals:
        with journal.open(encoding="utf-8-sig") as stream:
            for line in stream:
                event = json.loads(line)
                if event["event"] == "heartbeat" and event.get("connected") is True:
                    beats.append(_time(event["time"]))
    return {
        "reservation_version": manifest["version"],
        "scope": "Cached IW HH/HV same-orbit groups covering target cell corners.",
        "limits": (
            "Counts span each inclusive collection window. Heartbeats do not establish "
            "AIS completeness. No pixel checks, product admission, labels or scores."
        ),
        "minimum_speed_knots": minimum,
        "training_approved": False,
        "ignore_for_accuracy": True,
        "windows": [
            _window(plan, archive, products, beats, minimum)
            for plan in manifest["passes"]
        ],
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--verify", action="store_true")
    args = parser.parse_args()
    receipt = build_receipt(ROOT)
    if args.verify:
        if receipt != json.loads(RECEIPT.read_text(encoding="utf-8-sig")):
            raise SystemExit("Collection receipt differs from the local archive")
        print("Collection receipt verified")
    else:
        print(json.dumps(receipt, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
