"""Offline two-window HH/HV blind release, with private provenance kept apart."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_blind_pack as pack
from agents import hh_hv_fresh
from agents.calibration import CalibrationError
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

fresh = hh_hv_fresh

Batch = dict[str, tuple[dict[str, Any], np.ndarray[Any, Any]]]
SITES = {"A01": "argentia", "A02": "ocean"}
RECEIPT = fresh.OUTPUT / "blind_receipt.json"


def _checked(destination: Path, *, create: bool) -> tuple[str, Batch]:
    """Replay both crops and the pack. A repeat release never overwrites a file."""
    target = destination.absolute()
    if (
        target.resolve() != target
        or RECEIPT.resolve() != RECEIPT.absolute()
        or RECEIPT.is_relative_to(target)
        or target.is_relative_to(RECEIPT.parent)
    ):
        raise ValueError("Expected an isolated review directory")
    exists = target.exists()
    if not exists and not create:
        raise ValueError("Missing review directory")
    batch = {key: fresh.prepare(site) for key, site in SITES.items()}
    images = {key: image for key, (_, image) in batch.items()}
    private = {}
    for key, (info, pixels) in batch.items():
        if (
            info["site"] != SITES[key]
            or hashlib.sha256(pixels.tobytes()).hexdigest() != info["sigma0_sha256"]
        ):
            raise ValueError("Mismatched review inputs")
        # Only the runner needs the local absolute path to the verified XML.
        private[key] = {k: v for k, v in info.items() if k != "annotation"}

    with tempfile.TemporaryDirectory() as work:
        reference = Path(work).resolve() / "reference"
        seal = pack.build(images, reference)
        receipt = _json(
            {
                "schema": "tritoneye.hh_hv_fresh_pack.v1",
                "manifest_sha256": seal,
                "windows": private,
                "metadata_sha256": {
                    k: hashlib.sha256(_json(v)).hexdigest() for k, v in private.items()
                },
            }
        )
        if not exists:
            publish_once(RECEIPT, receipt)
            if pack.build(images, target) != seal:
                raise ValueError("Inconsistent release")
        if read_metadata(RECEIPT) != receipt:
            raise ValueError("Private source receipt changed")
        expected = {p.name for p in reference.iterdir()}
        actual = {p.name for p in target.iterdir()}
        if not create and "review.json" in actual:
            returned = target / "review.json"
            if returned.is_symlink() or not returned.is_file():
                raise ValueError("Invalid return path")
            actual.remove("review.json")
        if expected != actual or any(
            read_metadata(target / k) != read_metadata(reference / k) for k in expected
        ):
            raise ValueError("Review folder differs from the blind release")
    return seal, batch


def release(destination: Path) -> str:
    """Create the blind folder, or verify a pristine existing copy."""
    return _checked(destination, create=True)[0]


def verify(destination: Path) -> str:
    """Verify input bytes only. A returned review is never interpreted here."""
    return _checked(destination, create=False)[0]


def replay(destination: Path) -> Batch:
    """Recheck all inputs before returning native metadata and calibrated arrays."""
    return _checked(destination, create=False)[1]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--release", type=Path, metavar="DIRECTORY")
    mode.add_argument("--verify", type=Path, metavar="DIRECTORY")
    args = parser.parse_args(argv)
    try:
        seal = release(args.release) if args.release else verify(args.verify)
        print(json.dumps({"manifest_sha256": seal, "ids": sorted(SITES)}))
        return 0
    except (
        ValueError,
        TypeError,
        KeyError,
        IndexError,
        OSError,
        ArithmeticError,
        CalibrationError,
        ET.ParseError,
    ) as exc:
        print(f"Blind release refused ({exc})", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
