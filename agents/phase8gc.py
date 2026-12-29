"""Phase 8G-C. Prepare an independent reading packet and a bounded acquisition plan.

Public verification checks the prior evidence and proposed rules. Private
verification replays the preparation without changing any reader's input.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
from pathlib import Path
from typing import Any
from zipfile import ZIP_STORED, ZipFile, ZipInfo

from agents import hh_hv_development, phase8ga, phase8gb
from agents import phase8gc_archive as archive
from agents import phase8gc_halo as halo
from agents import phase8gc_review as review
from agents.artifacts import REPO_ROOT, digest
from agents.phase8gb_pack import _read
from agents.public_cache import publish_once, read_metadata
from agents.public_navigation import _json

Row = dict[str, Any]
ROOT = REPO_ROOT / "data/research/phase8gc"
RECEIPT = phase8ga.EVIDENCE / "phase8gc_preparation.json"
PACKET = phase8gb.ROOT / "review"
NOTICE = b"""Contains modified Copernicus Sentinel data 2025 and 2026.
https://cds.climate.copernicus.eu/licences/ec-sentinel

Read review/REVIEW.md before starting. Verify review/manifest.json
against the checksum supplied separately. Save responses outside this
archive and outside the review folder. Do not contact the other reader.
"""


def public() -> Row:
    prior = phase8ga._read(phase8gb.RECEIPT)
    if digest(prior) != halo.SCREEN or digest(prior["public"]) != digest(
        phase8gb.public()
    ):
        raise ValueError("Changed Phase 8G-B evidence")
    selection = prior["local"]["search"]
    settings, _ = hh_hv_development.frozen_settings()
    if (
        selection["shortlist_sha256"] != archive.SHORTLIST
        or selection["ice"]["selected_by_zone"] != {"coastal": 2, "offshore": 2}
        or settings.outer != 2 * halo.RADIUS + 1
        or settings.guard != 2 * halo.GUARD + 1
        or halo.READ**2 > settings.maximum_pixels
    ):
        raise ValueError("Changed acquisition or support rule")
    targets = phase8ga._read(phase8ga.RECEIPT)["public"]["benchmark"][
        "provisional_targets"
    ]
    return dict(
        prior_sha256=halo.SCREEN,
        shortlist_sha256=archive.SHORTLIST,
        selected_by_zone=selection["ice"]["selected_by_zone"],
        regional_targets=targets,
        review_roles=list(review.ROLES),
        reading_comparison_radius_px=review.RADIUS,
        review_windows=prior["local"]["review_packet"]["windows"],
        coverage_denominator_side_px=halo.SIDE,
        proposed_context_side_px=halo.READ,
        frozen_support_xyxy_exclusive=prior["public"]["native_support_xyxy_exclusive"],
        current_water_fraction=prior["local"]["transfer"]["estimated_water"]["overall"][
            "fraction"
        ],
        new_test_access=False,
        imagery_authorized=False,
        new_labels=0,
        threshold_selection=False,
        regional_scoring=False,
    )


def _bundle(packet: Path, expected: str) -> bytes:
    """Include only the exact checked files, with no filesystem metadata."""
    manifest = _read(packet / "manifest.json")
    if hashlib.sha256(manifest).hexdigest() != expected:
        raise ValueError("Unrecognized reader manifest")
    names = json.loads(manifest)["sha256"]
    buffer = io.BytesIO()
    with ZipFile(buffer, "w", compression=ZIP_STORED) as out:

        def put(name: str, data: bytes) -> None:
            info = ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            out.writestr(info, data)

        put("NOTICE.txt", NOTICE)
        put("review/manifest.json", manifest)
        for name, sha in sorted(names.items()):
            body = _read(packet / name)
            if hashlib.sha256(body).hexdigest() != sha:
                raise ValueError("Reader file changed during packaging")
            put("review/" + name, body)
    return buffer.getvalue()


def _check_file(path: Path, body: bytes, *, create: bool) -> None:
    if path.resolve() != path.absolute() or path.is_symlink():
        raise ValueError("Indirect preparation output")
    if create and not path.exists():
        publish_once(path, body)
    if path.stat().st_nlink != 1 or read_metadata(path, len(body)) != body:
        raise ValueError(f"Changed preparation output {path.name}")


def _handoff(packet: Path, root: Path, checksum: str, *, create: bool) -> Row:
    review._packet(packet, root / "returns", checksum)
    data = _bundle(packet, checksum)
    _check_file(root / "reader.zip", data, create=create)
    receipt = dict(
        schema="tritoneye.phase8gc.handoff.v1",
        archive_sha256=hashlib.sha256(data).hexdigest(),
        manifest_sha256=checksum,
    )
    _check_file(root / "handoff.json", _json(receipt), create=create)
    return dict(
        handoff_sha256=digest(receipt),
        reader_files=19,
        roles_required=len(review.ROLES),
        archive_bytes=len(data),
    )


def _local(*, prepare: bool, online: bool, rebuild: bool) -> Row:
    from agents import phase8gc_size

    previous = phase8ga._read(phase8gb.RECEIPT)
    if digest(phase8gb.report(local=True)) != digest(previous):
        raise ValueError("Changed private Phase 8G-B inputs")
    expanded = halo.plan()
    search, private = archive.plan(ROOT, online=online)
    sizes = phase8gc_size.screen(ROOT, rebuild=rebuild)
    if prepare and RECEIPT.exists():
        original = phase8ga._read(RECEIPT)["local"]
        if any(
            digest(original[k]) != digest(data)
            for k, data in (("archive", search), ("halo", expanded), ("size", sizes))
        ):
            raise ValueError("Evidence differs from original preparation")
    _check_file(ROOT / "acquisition_plan.json", _json(private), create=prepare)
    checksum = phase8ga._read(phase8gb.ROOT / "key.json")["manifest_sha256"]
    packet = _handoff(PACKET, ROOT, checksum, create=prepare)
    return dict(halo=expanded, archive=search, size=sizes, reader_package=packet)


def report(
    *,
    local: bool = False,
    prepare: bool = False,
    online: bool = False,
    rebuild: bool = False,
) -> Row:
    if online and not prepare:
        raise ValueError("Online staging only during explicit preparation")
    result: Row = dict(schema="tritoneye.phase8gc.v1", public=public())
    if local or prepare or rebuild:
        result["local"] = _local(prepare=prepare, online=online, rebuild=rebuild)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Check published evidence"
    )
    parser.add_argument(
        "--local", action="store_true", help="Include the private replay"
    )
    parser.add_argument(
        "--prepare", action="store_true", help="Create missing private outputs"
    )
    parser.add_argument(
        "--online",
        action="store_true",
        help="Allow staging missing public metadata with --prepare",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Repeat the full local historical record search",
    )
    args = parser.parse_args()
    result = report(
        local=args.local, prepare=args.prepare, online=args.online, rebuild=args.rebuild
    )
    if not args.verify:
        print(_json(result).decode(), end="")
        return
    expected = phase8ga._read(RECEIPT)
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Phase 8G-C evidence changed")
    if "local" in result:
        print("Verified public and local preparation")
        receipt = phase8ga._read(ROOT / "handoff.json")
        status = review.assess(
            PACKET, ROOT / "returns", packet_sha256=receipt["manifest_sha256"]
        )
        print(json.dumps(status, sort_keys=True))
    else:
        print("Verified public preparation rules and prior evidence only")


if __name__ == "__main__":
    main()
