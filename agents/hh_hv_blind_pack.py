"""Create an isolated, anonymous HH/HV review pack from authorized new crops."""

from __future__ import annotations

import hashlib
import io
import json
import re
import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np

Array = np.ndarray[Any, Any]
SHAPE = (2, 512, 512)
NODATA = -60
DISPLAY = (-32, 8)
SUPPORT = (30, 30, 482, 482)

REVIEW = """# Blind review of dual-polarization radar imagery

Inspect each anonymous image independently for potential vessel returns.
Use only this folder. Limit commands to local analysis, checksum verification
and writing review.json. No network, outside files, other repositories, prior
results or contacts. Leave every input unchanged. If exposed to predictions
or unable to verify the files, stop and report why.

1. Check every SHA-256 in manifest.json. Read each .npy with NumPy using
   allow_pickle=False. These arrays store sigma-nought in dB, indexed by
   band, row and column. HH is first, HV second. Mask -60 as missing.
   Each PNG shows HH on the left and HV on the right at native sampling.
   Each panel starts at its own top left. Black denotes missing samples.
   Intensities 1 to 255 span -32 to +8 dB with clipping. Measure on arrays.
2. Scan both complete bands visually and quantitatively, then make a second
   pass over weak, ambiguous and closely spaced returns. Consider land,
   infrastructure, ice and sea clutter. Choose and document your method.
   Assume no expected location, count, alignment or vessel presence.
3. Report distinct plausible and ambiguous objects, including alternative
   interpretations, across the whole image. Use integer [x,y] coordinates
   with columns increasing rightward and rows downward from zero to 511.
   Set in_support true exactly when both coordinates are 30 to 481 inclusive.
   Account for every image, even with no findings. State any coverage gaps.
   An empty list cannot establish that the image is vessel-free.

Write a single valid UTF-8 JSON object in review.json. Use these fields

- schema = "blind_sar_review.v1", manifest_sha256 = hash of manifest.json,
  blind_to_predictions = true, independent_review = false,
  accuracy_truth_admitted = false, method = text, windows = array.
- Each window has id, source_sha256 (the .npy file hash), coverage ("full",
  "partial" or "unreadable"), limitations (text), verified_empty (null)
  and objects (array).
- Each object has object_id (unique string), center_xy, in_support (boolean),
  classification, confidence ("low", "medium" or "high"), evidence (text
  including measured values and units), alternative (text).
- Choose classification from "Probable vessel", "Possible vessel",
  "Uncertain", "Coastal clutter", "Fixed infrastructure",
  "Ice or natural radar return" or "Speckle or imaging artifact".

Keep all interpretations provisional. Do not create training labels, claim
human verification, identify vessels or infer detection accuracy. Check the
JSON and input hashes before finishing. Report any unfinished work explicitly.
"""


def _chunk(tag: bytes, body: bytes) -> bytes:
    return (
        struct.pack(">I", len(body))
        + tag
        + body
        + struct.pack(">I", zlib.crc32(tag + body))
    )


def _preview(image: Array) -> bytes:
    """Two native grids with a shared linear dB scale. Reserve zero for nodata."""
    panels = np.concatenate((image[0], image[1]), axis=1)
    low, high = DISPLAY
    values = 1 + np.rint(254 * (np.clip(panels, low, high) - low) / (high - low))
    values[panels == NODATA] = 0
    pixels = b"".join(b"\0" + row.tobytes() for row in values.astype("u1"))
    header = struct.pack(">2I5B", 1024, 512, 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", header)
        + _chunk(b"IDAT", zlib.compress(pixels))
        + _chunk(b"IEND", b"")
    )


def build(
    images: dict[str, Array],
    destination: Path,
    *,
    bands: tuple[str, str] = ("HH", "HV"),
) -> str:
    """Write only numeric arrays, previews and review instructions to a fresh path."""
    if bands not in (("HH", "HV"), ("VV", "VH")):
        raise ValueError("Unsupported radar bands")
    if not images or destination.resolve() != destination.absolute():
        raise ValueError("Need images and a direct destination")
    for key, image in images.items():
        if (
            re.fullmatch(r"A(?:0[1-9]|[1-9][0-9])", key) is None
            or type(image) is not np.ndarray
            or image.shape != SHAPE
            or image.dtype != np.dtype("<f4")
            or not np.isfinite(image).all()
            or not np.any((image[:, 30:482, 30:482] != NODATA).all(axis=0))
        ):
            raise ValueError("Expected anonymous dual-band float32 imagery")
    destination.mkdir(parents=True, exist_ok=False)
    hashes: dict[str, str] = {}

    def write(name: str, body: bytes) -> None:
        with (destination / name).open("xb") as f:
            f.write(body)
        hashes[name] = hashlib.sha256(body).hexdigest()

    instructions = REVIEW.replace("HH", bands[0]).replace("HV", bands[1])
    write("REVIEW.md", instructions.encode())
    for key in sorted(images):
        image = np.ascontiguousarray(images[key], dtype="<f4")
        buffer = io.BytesIO()
        np.save(buffer, image, allow_pickle=False)
        write(key + ".npy", buffer.getvalue())
        write(key + ".png", _preview(image))
    metadata = {
        "schema": "blind_sar_pack.v1",
        "ids": sorted(images),
        "bands": list(bands),
        "units": "sigma0_db",
        "shape_chw": SHAPE,
        "nodata": NODATA,
        "preview_range_db": DISPLAY,
        "support_xyxy_half_open": SUPPORT,
        "sha256": hashes,
    }
    write(
        "manifest.json",
        (json.dumps(metadata, sort_keys=True, indent=2) + "\n").encode(),
    )
    return hashes["manifest.json"]
