"""Check a provisional blind SAR return against a separately pinned pack.

Hashes bind the inputs. Blindness and coverage are self-reported. No review
object is promoted into the accuracy evaluator or an annotation release.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any, NoReturn

from agents import hh_hv_blind_pack as pack
from agents.public_cache import read_metadata

Row = dict[str, Any]
CLASSES = (
    "Probable vessel",
    "Possible vessel",
    "Uncertain",
    "Coastal clutter",
    "Fixed infrastructure",
    "Ice or natural radar return",
    "Speckle or imaging artifact",
)


def _unique(items: list[tuple[str, Any]]) -> Row:
    result = dict(items)
    if len(result) != len(items):
        raise ValueError("Duplicate JSON field")
    for value in result.values():
        if isinstance(value, str):
            value.encode("utf-8")  # Reject unpaired surrogate escapes.
    return result


def _noninteger(token: str) -> NoReturn:
    raise ValueError("Only integer numeric fields are permitted")


def _parse(body: bytes) -> Row:
    try:
        value = json.loads(
            body.decode("utf-8"),
            object_pairs_hook=_unique,
            parse_constant=_noninteger,
            parse_float=_noninteger,
        )
    except RecursionError as exc:
        raise ValueError("Excessive JSON nesting") from exc
    if not isinstance(value, dict):
        raise ValueError("Expected JSON object")
    return value


def _inputs(
    folder: Path, expected: str, output: Path, bands: tuple[str, str] = ("HH", "HV")
) -> dict[str, str]:
    if bands not in (("HH", "HV"), ("VV", "VH")):
        raise ValueError("Unsupported radar bands")
    body = read_metadata(folder / "manifest.json")
    if hashlib.sha256(body).hexdigest() != expected:
        raise ValueError("Manifest differs from the external digest")
    manifest = _parse(body)
    ids, hashes = manifest.get("ids"), manifest.get("sha256")
    if (
        not isinstance(ids, list)
        or not ids
        or any(
            not isinstance(i, str) or not re.fullmatch(r"A(0[1-9]|[1-9][0-9])", i)
            for i in ids
        )
        or sorted(set(ids)) != ids
        or not isinstance(hashes, dict)
        or manifest
        != {
            "schema": "blind_sar_pack.v1",
            "ids": ids,
            "bands": list(bands),
            "units": "sigma0_db",
            "shape_chw": list(pack.SHAPE),
            "nodata": pack.NODATA,
            "preview_range_db": list(pack.DISPLAY),
            "support_xyxy_half_open": list(pack.SUPPORT),
            "sha256": hashes,
        }
    ):
        raise ValueError("Invalid blind pack metadata")
    files = {"REVIEW.md"} | {i + suffix for i in ids for suffix in (".png", ".npy")}
    entries = {folder / name for name in files | {"manifest.json"}}
    if output.parent == folder:
        if output.name != "review.json":
            raise ValueError("Use review.json for an in-pack return")
        entries.add(output)
    if hashes.keys() != files or set(folder.iterdir()) != entries:
        raise ValueError("Unexpected blind pack inventory")
    for name in files:
        if hashlib.sha256(read_metadata(folder / name)).hexdigest() != hashes[name]:
            raise ValueError("Modified blind pack input")
    return {i: hashes[i + ".npy"] for i in ids}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip()) and "\x00" not in value


def _objects(items: list[Any], seen: set[str]) -> None:
    x0, y0, x1, y1 = pack.SUPPORT
    centers: set[tuple[int, int]] = set()
    for obj in items:
        if not isinstance(obj, dict) or set(obj) != {
            "object_id",
            "center_xy",
            "classification",
            "confidence",
            "in_support",
            "evidence",
            "alternative",
        }:
            raise ValueError("Invalid object fields")
        xy = obj["center_xy"]
        if (
            not isinstance(xy, list)
            or len(xy) != 2
            or any(type(v) is not int or not 0 <= v < 512 for v in xy)
        ):
            raise ValueError("Expected native integer pixel coordinates")
        x, y = xy
        key = obj["object_id"]
        if (
            obj["in_support"] is not (x0 <= x < x1 and y0 <= y < y1)
            or (x, y) in centers
            or not _text(key)
            or key.strip() != key
            or key in seen
            or obj["classification"] not in CLASSES
            or obj["confidence"] not in ("low", "medium", "high")
            or not _text(obj["evidence"])
            or not _text(obj["alternative"])
        ):
            raise ValueError("Invalid or duplicate provisional observation")
        seen.add(key)
        centers.add((x, y))


def load_review(
    folder: Path,
    manifest_sha256: str,
    *,
    review_path: Path | None = None,
    bands: tuple[str, str] = ("HH", "HV"),
) -> dict[str, Row]:
    """Keep all centres including borders. Compare only in_support objects."""
    output = review_path or folder / "review.json"
    if any(p.absolute() != p.resolve() for p in (folder, output)):
        raise ValueError("Direct pack and review paths required")
    sources = _inputs(folder.absolute(), manifest_sha256, output.absolute(), bands)
    body = read_metadata(output)
    review = _parse(body)
    flags = {
        "blind_to_predictions": True,
        "independent_review": False,
        "accuracy_truth_admitted": False,
    }
    if (
        set(review) != {"schema", "manifest_sha256", "windows", "method", *flags}
        or review["schema"] != "blind_sar_review.v1"
        or review["manifest_sha256"] != manifest_sha256
        or any(review[k] is not v for k, v in flags.items())
        or not _text(review["method"])
        or not isinstance(review["windows"], list)
    ):
        raise ValueError("Expected a provisional blind return")
    receipts = {
        "review_sha256": hashlib.sha256(body).hexdigest(),
        "manifest_sha256": manifest_sha256,
    }
    result: dict[str, Row] = {}
    seen: set[str] = set()
    for w in review["windows"]:
        if (
            not isinstance(w, dict)
            or set(w)
            != {
                "id",
                "source_sha256",
                "coverage",
                "limitations",
                "verified_empty",
                "objects",
            }
            or not isinstance(w["id"], str)
            or w["id"] not in sources
            or w["id"] in result
            or w["source_sha256"] != sources[w["id"]]
            or w["verified_empty"] is not None
            or w["coverage"] not in ("full", "partial", "unreadable")
            or not isinstance(w["limitations"], str)
            or (w["coverage"] != "full" and not _text(w["limitations"]))
            or not isinstance(w["objects"], list)
            or (w["coverage"] == "unreadable" and w["objects"])
        ):
            raise ValueError("Invalid or duplicate window")
        _objects(w["objects"], seen)
        result[w["id"]] = {**w, **flags, **receipts, "provisional": True}
    if result.keys() != sources.keys():
        raise ValueError("Incomplete image inventory")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--manifest-sha256", required=True)
    parser.add_argument("--review", type=Path)
    args = parser.parse_args()
    try:
        rows = load_review(args.folder, args.manifest_sha256, review_path=args.review)
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(
        json.dumps(
            {
                "status": "provisional_only",
                "review_sha256": next(iter(rows.values()))["review_sha256"],
                "coverage": {k: r["coverage"] for k, r in rows.items()},
                "accuracy_truth_admitted": False,
            },
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
