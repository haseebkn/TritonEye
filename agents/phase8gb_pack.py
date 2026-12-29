"""One anonymous two-reader packet for the eight verified HH/HV windows."""

from __future__ import annotations

import hashlib
import io
import json
import secrets
from pathlib import Path
from typing import Any

import numpy as np

from agents.hh_hv_blind_pack import DISPLAY, NODATA, SHAPE, SUPPORT, _preview
from agents.public_cache import read_metadata

Array = np.ndarray[Any, Any]
IDS = tuple(f"A{i:02}" for i in range(1, 9))

REVIEW = """# Independent human review of dual-band radar windows

The annotator and the second reviewer must each complete a separate first
reading. Work alone from your own clean copy. Save your answers outside the
packet. Do not consult predictions, earlier interpretations, vessel tracks,
maps, the other reader or automated labels. If you recognize any source or
have seen previous results, stop and disclose that exposure to the coordinator.
Keep the two returns separate until the coordinator records both checksums.

1. Check the SHA-256 of manifest.json against the digest supplied separately
   by the coordinator. Verify all files listed in its sha256 table before
   and after review. Stop on any mismatch or unexpected file.
2. Each PNG shows HH on the left and HV on the right. The display clips at
   -32 and +8 dB. Black means missing. Measure on the original numeric NPY
   grids using allow_pickle=False. They store sigma-nought in dB with HH
   first, HV second, then rows and columns. Ignore -60 as missing.
3. Inspect all four quadrants of both full 512 by 512 bands. Recheck weak
   returns, close neighbours, shoreline and boundaries. Look for all plausible
   objects and confounders. Assume no target count, location or presence.
4. Save your own copy of template.json as UTF-8 JSON. Supply your reader
   code, role (annotator or reviewer), qualifications, method, packet digest
   and truthful declarations. Account for every window. Set coverage to full,
   partial or unreadable. Record limitations and any unreviewed portions.
   Mark the second pass complete only after the recheck.

For each object append a copy of object_fields to that window's objects.
Use a unique local object_id and integer center_xy [column, row] on one band,
counting from zero at the upper left. Mark in_support true only when both
coordinates are 30 through 481 inclusive. Include objects outside that
central support. Choose vessel, ice, fixed_structure, clutter, artifact or
unresolved. Use unresolved for uncertain classes and record alternatives.
Give low, medium or high confidence and evidence from both bands, including
measurements and units. Record unresolved counts inside support separately.

An empty list proves nothing. Leave verified_vessel_free_support null when
coverage or interpretation is uncertain. Use false for a vessel in support.
Use true only after complete inspection with no unresolved support and an
explicit explanation in absence_evidence. Never assume empty water. Neither
reader can admit labels, identify a vessel or establish detector performance.
"""


def _json(value: Any) -> bytes:
    return (
        json.dumps(value, indent=2, sort_keys=True, allow_nan=False) + "\n"
    ).encode()


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _template(hashes: dict[str, str]) -> bytes:
    return _json(
        {
            "schema": "independent_sar_reading.v1",
            "manifest_sha256": "",
            "reader_code": "",
            "role": "",
            "qualifications": "",
            "method": "",
            "worked_independently": None,
            "blind_to_predictions": None,
            "prior_exposure": None,
            "object_fields": {
                "object_id": "",
                "center_xy": [],
                "in_support": None,
                "classification": "",
                "confidence": "",
                "evidence": "",
                "alternatives": "",
            },
            "windows": [
                {
                    "id": key,
                    "source_sha256": hashes[key + ".npy"],
                    "coverage": None,
                    "limitations": "",
                    "second_pass_complete": None,
                    "unresolved_in_support": None,
                    "verified_vessel_free_support": None,
                    "absence_evidence": "",
                    "objects": [],
                }
                for key in IDS
            ],
        }
    )


def _files(images: dict[str, Array], order: list[str]) -> dict[str, bytes]:
    files = {"REVIEW.md": REVIEW.encode()}
    for key, source in zip(IDS, order, strict=True):
        image = np.ascontiguousarray(images[source])
        buffer = io.BytesIO()
        np.save(buffer, image, allow_pickle=False)
        files[key + ".npy"] = buffer.getvalue()
        files[key + ".png"] = _preview(image)
    hashes = {name: _sha(body) for name, body in files.items()}
    files["template.json"] = _template(hashes)
    hashes["template.json"] = _sha(files["template.json"])
    files["manifest.json"] = _json(
        {
            "schema": "independent_sar_packet.v1",
            "bands": ["HH", "HV"],
            "units": "sigma0_db",
            "shape_chw": SHAPE,
            "nodata": NODATA,
            "preview_range_db": DISPLAY,
            "support_xyxy_half_open": SUPPORT,
            "sha256": hashes,
        }
    )
    return files


def _read(path: Path) -> bytes:
    if path.resolve() != path.absolute() or path.lstat().st_nlink != 1:
        raise ValueError("Indirect packet file")
    return read_metadata(path)


def package(images: dict[str, Array], root: Path, *, create: bool) -> dict[str, Any]:
    """Create once or reconstruct byte-for-byte using the private permutation."""
    review, key = root / "review", root / "key.json"
    if root.resolve() != root.absolute() or review.resolve() != review.absolute():
        raise ValueError("Indirect packet directory")
    if len(images) != len(IDS) or any(
        not isinstance(name, str)
        or not name
        or type(image) is not np.ndarray
        or image.shape != SHAPE
        or image.dtype.str != "<f4"
        or image.dtype.metadata is not None
        or not np.isfinite(image).all()
        for name, image in images.items()
    ):
        raise ValueError("Expected eight finite native dual-band grids")

    if create:
        if key.exists() or key.is_symlink() or review.exists():
            raise FileExistsError("Packet or private key already exists")
        order = sorted(images)
        secrets.SystemRandom().shuffle(order)
    else:
        saved = json.loads(_read(key))
        stored = saved.get("source_order") if isinstance(saved, dict) else None
        if (
            not isinstance(stored, list)
            or not all(isinstance(v, str) for v in stored)
            or sorted(stored) != sorted(images)
        ):
            raise ValueError("Invalid private packet mapping")
        order = stored

    files = _files(images, order)
    private = _json(
        {"source_order": order, "manifest_sha256": _sha(files["manifest.json"])}
    )
    if create:
        review.mkdir(parents=True, exist_ok=False)
        for name, body in files.items():
            with (review / name).open("xb") as stream:
                stream.write(body)
        with key.open("xb") as stream:
            stream.write(private)
    if _read(key) != private or {p.name for p in review.iterdir()} != files.keys():
        raise ValueError("Packet inventory or private key changed")
    if any(_read(review / name) != body for name, body in files.items()):
        raise ValueError("Packet contents changed")
    return {
        "windows": len(images),
        "files_verified": len(files),
        "required_independent_readers": 2,
        "labels_admitted": 0,
    }
