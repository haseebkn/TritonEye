"""Profile the pinned external Embed2Scale metadata without imagery or pooling.

The CSV was retrieved from the public Hugging Face dataset. Verify the local
download checksum before importing or replaying. No network operations, ML
splits, image reads, vessel assignment, or label admission are provided.
"""

import argparse
import csv
import hashlib
import io
import json
import math
import re
import sys
from collections import Counter, defaultdict
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from agents.artifacts import digest
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import AREA, ROOT, _json
from agents.track_geometry import covers, distance_m, validate_geometry

OUTPUT = ROOT / "vv_external"
_SHA = "b2bf00cd93068c45cb02728a96b27f86603634dd72df426c32d5b6624608f6e9"
_SIZE = 786958
_COUNT = 2010
_SIDE = 264
_HEADER = (
    "loc_id,time_id,timestamp_s1,vessel_imo,vessel_mmsi,vessel_type,vessel_name,"
    "vessel_length,vessel_width,vessel_draft,vessel_cargo,vessel_longitude,"
    "vessel_latitude,geometry,vessel_x,vessel_y,file_name"
).split(",")
_CARD = "https://huggingface.co/datasets/embed2scale/S1-single-ship-downstream"
_REVISION = "f72be474b44c339ef9870f4a2641c99589d7c6b9"
_Row = dict[str, Any]


def _number(value: str) -> float:
    result = float(value)
    if not math.isfinite(result):
        raise ValueError("Nonfinite value")
    return result


def _rectangle(wkt: str, x: float, y: float) -> None:
    """Check closure, topology, axis alignment, enclosure and midpoint."""
    match = re.fullmatch(r"POLYGON \(\(([-0-9., ]+)\)\)", wkt)
    if not match:
        raise ValueError("Expected a single rectangular WKT polygon")
    points = [[_number(v) for v in pair.split()] for pair in match[1].split(",")]
    if len(points) != 5 or any(len(p) != 2 for p in points):
        raise ValueError("Unexpected polygon dimensions")
    geom = {"type": "Polygon", "coordinates": [points]}
    validate_geometry(geom)
    xs, ys = zip(*points, strict=True)
    if (
        len(set(xs)) != 2
        or len(set(ys)) != 2
        or not covers(geom, x, y)
        or distance_m(x, y, (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2) > 0.01
    ):
        raise ValueError("Inconsistent center or box")


def _dependence(keys: list[tuple[str, str]]) -> tuple[_Row, list[list[int]]]:
    """Conservative connected components of shared raw MMSI or exact epoch.

    No inference that a token uniquely identifies a ship or a time uniquely
    identifies an acquisition. Components are diagnostics, never assignments.
    """
    parent = list(range(len(keys)))

    def root(index: int) -> int:
        while parent[index] != index:
            parent[index] = parent[parent[index]]
            index = parent[index]
        return index

    counts: _Row = {}
    for field, values in zip(
        ("mmsi_tokens", "unix_timestamps"), zip(*keys, strict=True), strict=True
    ):
        freq = Counter(values)
        counts[field] = {
            "distinct": len(freq),
            "repeated": sum(n > 1 for n in freq.values()),
            "rows_in_repeated_groups": sum(n for n in freq.values() if n > 1),
            "max_rows_per_group": max(freq.values()),
        }
        first: dict[str, int] = {}
        for index, token in enumerate(values):
            parent[root(index)] = root(first.setdefault(token, index))
    groups: dict[int, list[int]] = defaultdict(list)
    for i in range(len(keys)):
        groups[root(i)].append(i + 1)
    components = list(groups.values())
    counts["linked_components"] = len(components)
    counts["largest_component_rows"] = max(map(len, components))
    return counts, components


def _profile(raw: bytes, area: _Row) -> tuple[_Row, _Row]:
    reader = csv.reader(io.StringIO(raw.decode("utf-8"), newline=""), strict=True)
    if next(reader, None) != _HEADER:
        raise ValueError("Unexpected external metadata schema")
    files: set[str] = set()
    locations: set[str] = set()
    keys: list[tuple[str, str]] = []
    times: list[datetime] = []
    offsets: Counter[int] = Counter()
    exceptions: dict[str, list[int]] = {
        k: []
        for k in (
            "date_differs_from_unix_utc",
            "mmsi_not_nine_digits",
            "imo_zero_sentinel",
            "imo_unexpected_format",
            "missing_draft",
            "nonpositive_draft",
            "missing_cargo",
            "length_less_than_width",
            "center_inside_study_area",
        )
    }
    pixels: list[int] = []
    for i, values in enumerate(reader, 1):
        r = dict(zip(_HEADER, values, strict=True))
        loc, day, name = r["loc_id"], r["time_id"], r["file_name"]
        code = re.fullmatch(r"lat([0-9]{8})lon(-[0-9]{7,8})", loc)
        if (
            not code
            or not re.fullmatch("time[0-9]{8}", day)
            or name != f"{loc}__{day}"
            or name in files
            or loc in locations
            or not re.fullmatch("[0-9]{10}", r["timestamp_s1"])
        ):
            raise ValueError("Invalid or repeated sample key")
        files.add(name)
        locations.add(loc)
        x, y = _number(r["vessel_longitude"]), _number(r["vessel_latitude"])
        _rectangle(r["geometry"], x, y)
        # Observed identifier encoding in this release. Do not infer a
        # GeoTIFF affine transform or crop center from this code.
        if (int(x * 1e5), int(y * 1e5)) != (int(code[2]), int(code[1])):
            raise ValueError("Location code disagrees with geographic center")
        for axis in ("vessel_x", "vessel_y"):
            if not r[axis].isdigit() or not 0 <= int(r[axis]) < _SIDE:
                raise ValueError("Invalid center index")
            pixels.append(int(r[axis]))
        instant = datetime.fromtimestamp(int(r["timestamp_s1"]), UTC)
        times.append(instant)
        delta = (datetime.strptime(day, "time%Y%m%d").date() - instant.date()).days
        offsets[delta] += 1
        if delta:
            exceptions["date_differs_from_unix_utc"].append(i)
        if covers(area, x, y):
            exceptions["center_inside_study_area"].append(i)
        token = r["vessel_mmsi"]
        if not re.fullmatch(r"[0-9]+\.0", token) or not r["vessel_name"].strip():
            raise ValueError("Missing or malformed vessel metadata")
        if len(token[:-2]) != 9:
            exceptions["mmsi_not_nine_digits"].append(i)
        keys.append((token, r["timestamp_s1"]))
        imo = r["vessel_imo"]
        if imo == "IMO0000000":
            exceptions["imo_zero_sentinel"].append(i)
        elif not re.fullmatch(r"IMO[0-9]{7}", imo):
            exceptions["imo_unexpected_format"].append(i)
        length, width = _number(r["vessel_length"]), _number(r["vessel_width"])
        if min(length, width) <= 0 or not _number(r["vessel_type"]).is_integer():
            raise ValueError("Invalid vessel dimensions or type")
        if length < width:
            exceptions["length_less_than_width"].append(i)
        if not r["vessel_draft"]:
            exceptions["missing_draft"].append(i)
        elif _number(r["vessel_draft"]) <= 0:
            exceptions["nonpositive_draft"].append(i)
        if not r["vessel_cargo"]:
            exceptions["missing_cargo"].append(i)
        elif not _number(r["vessel_cargo"]).is_integer():
            raise ValueError("Unexpected cargo code")
    n = len(keys)
    if n != _COUNT:
        raise ValueError("Unexpected external sample count")
    dependence, components = _dependence(keys)
    private = {
        "source_sha256": _SHA,
        "one_based_data_row_exceptions": exceptions,
        "linked_rows": components,
    }
    public = {
        "schema": "tritoneye.navigation_vv_external.v1",
        "status": "external_metadata_only",
        "source": {
            "dataset": _CARD,
            "tree_at_retrieval": _REVISION,
            "retrieved_utc_date": "2026-12-12",
            "local_sha256": _SHA,
            "bytes": len(raw),
            "attribution": "Embed2Scale, CC BY 4.0 for copyrightable contributions",
            "underlying": (
                "NOAA Office for Coastal Management, Marine Cadastre and "
                "US Coast Guard. See dataset card for terms."
            ),
            "reported_band_order": ["VV", "VH"],
        },
        "private_evidence_sha256": digest(private),
        "study_area_sha256": digest(area),
        "rows": n,
        "unique_sample_keys": len(files),
        "unique_location_codes": len(locations),
        "valid_centered_rectangles": n,
        "center_tolerance_m": 0.01,
        "pixel_indices_in_declared_bounds": n,
        "declared_chip_side_px": _SIDE,
        "pixel_index_range": [min(pixels), max(pixels)],
        "by_utc_year": dict(sorted(Counter(str(t.year) for t in times).items())),
        "distinct_utc_days": len({t.date() for t in times}),
        "date_code_minus_utc_days": {str(k): v for k, v in sorted(offsets.items())},
        "exceptions": {k: len(v) for k, v in exceptions.items()},
        "dependence": dependence,
        "images_read": 0,
        "georeferencing_verified": False,
        "band_order_verified": False,
        "identity_verified": False,
        "nl_pooled": False,
        "split_assigned": False,
        "training_approved": False,
        "evaluation_approved": False,
        "labels_admitted": 0,
    }
    return public, private


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--import-csv",
        type=Path,
        help="Import only the exact external metadata release",
    )
    mode.add_argument(
        "--verify", type=Path, help="Recompute and check all saved evidence offline"
    )
    args = parser.parse_args(argv)
    try:
        source = OUTPUT / "ship_labels_metadata.csv"
        raw = read_metadata(args.import_csv or source)
        if len(raw) != _SIZE or hashlib.sha256(raw).hexdigest() != _SHA:
            raise ValueError("External metadata checksum mismatch")
        area = json.loads(read_metadata(AREA))["features"][0]["geometry"]
        public, private = _profile(raw, area)
        run = digest(public)
        folder = OUTPUT / "runs" / run
        if args.verify and digest(json.loads(read_metadata(args.verify))) != run:
            raise ValueError("External summary changed")
        if args.import_csv:
            publish_once(source, raw)
        for label, data in (("private", private), ("public_summary", public)):
            path = folder / (label + ".json")
            if args.verify:
                if digest(json.loads(read_metadata(path))) != digest(data):
                    raise ValueError("Saved evidence changed")
            else:
                publish_once(path, _json(data))
        print(
            json.dumps(
                {
                    "run": run,
                    "verified": bool(args.verify),
                    "rows": public["rows"],
                    "labels_admitted": 0,
                }
            )
        )
        return 0
    except (
        OSError,
        ValueError,
        TypeError,
        KeyError,
        ArithmeticError,
        IndexError,
        csv.Error,
    ):
        # Parsing errors may contain raw identifiers or other private fields.
        print(
            "External metadata profile incomplete. Check release and saved evidence.",
            file=sys.stderr,
        )
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
