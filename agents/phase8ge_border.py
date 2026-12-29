"""Coordinator-only border checks for the original eight anonymous windows.

Pure functions only. Keep the worklist separate from both readers and the
8G-C comparison queue. No area or object receives automatic credit.
"""

from __future__ import annotations

import re
from typing import Any

from agents import phase8gb_pack as pack
from agents import phase8gc_review as review
from agents.artifacts import digest
from agents.hh_hv_blind_pack import SHAPE, SUPPORT
from agents.phase8gc_halo import RADIUS, SIDE

Row = dict[str, Any]
CUTS = (0, RADIUS, SIDE - RADIUS, SIDE)
ZONES = (
    ("top_left", "top", "top_right"),
    ("left", "core", "right"),
    ("bottom_left", "bottom", "bottom_right"),
)


def public() -> Row:
    """Partition the evaluation grid, excluding the surrounding read context."""
    if (
        SHAPE != (2, SIDE, SIDE)
        or CUTS != (0, 30, 482, 512)
        or SUPPORT != (RADIUS, RADIUS, SIDE - RADIUS, SIDE - RADIUS)
        or len(pack.IDS) != 8
        or review.ROLES != ("annotator", "reviewer")
        or review.RADIUS != 10
    ):
        raise ValueError("Changed review geometry or matching protocol")
    zones = {
        name: [CUTS[i], CUTS[j], CUTS[i + 1], CUTS[j + 1]]
        for j, row in enumerate(ZONES)
        for i, name in enumerate(row)
    }
    counts = {k: (x1 - x0) * (y1 - y0) for k, (x0, y0, x1, y1) in zones.items()}
    if len(zones) != 9 or sum(counts.values()) != SIDE**2:
        raise ValueError("Incomplete coverage partition")
    n = len(pack.IDS)
    return dict(
        schema="tritoneye.phase8ge.border.v1",
        windows=n,
        zones_xyxy_half_open=zones,
        core_pixels=n * counts["core"],
        border_pixels=n * (SIDE**2 - counts["core"]),
        required_area_checks=n * len(zones),
        required_readings=len(review.ROLES),
        pairing_radius_px=review.RADIUS,
        pair_before_partition=True,
        original_support_flags_preserved=True,
        absence_transfers_to_border=False,
        independent_evidence_required_per_zone=True,
        withhold_unresolved=True,
        automatic_label_admission=False,
        regional_scoring=False,
    )


def zone(xy: list[int]) -> str:
    """Use native zero-based [column, row] with no 30-pixel offset."""
    if (
        not isinstance(xy, list)
        or len(xy) != 2
        or any(type(v) is not int or not 0 <= v < SIDE for v in xy)
    ):
        raise ValueError("Expected a native centre in the evaluation window")

    def segment(v: int) -> int:
        return 0 if v < CUTS[1] else 1 if v < CUTS[2] else 2

    x, y = xy
    return ZONES[segment(y)][segment(x)]


def _form(manifest: bytes, checksum: str) -> Row:
    """Caller verifies the original packet with 8G-C before providing bytes."""
    if pack._sha(manifest) != checksum:
        raise ValueError("Changed packet manifest")
    header = review._load(manifest)
    hashes = header.get("sha256")
    names = {"template.json", "REVIEW.md"} | {
        key + ext for key in pack.IDS for ext in (".npy", ".png")
    }
    if (
        header.get("schema") != "independent_sar_packet.v1"
        or header.get("support_xyxy_half_open") != list(SUPPORT)
        or header.get("shape_chw") != list(SHAPE)
        or header.get("bands") != ["HH", "HV"]
        or not isinstance(hashes, dict)
        or hashes.keys() != names
        or not all(
            isinstance(v, str) and re.fullmatch("[0-9a-f]{64}", v)
            for v in hashes.values()
        )
        or pack._sha(pack.REVIEW.encode()) != hashes["REVIEW.md"]
    ):
        raise ValueError("Changed reader instructions or window inventory")
    template = pack._template(hashes)
    if pack._sha(template) != hashes["template.json"]:
        raise ValueError("Changed reader form")
    return review._load(template)


def _window(comparison: Row, rows: dict[str, Row]) -> Row:
    key = comparison["id"]
    # The original 8G-C validator checks every in_support flag. Keep the
    # original IDs to look up evidence, without copying free-text responses.
    locations = {
        role: {
            o["object_id"]: zone(o["center_xy"]) for o in r["windows"][key]["objects"]
        }
        for role, r in rows.items()
    }
    crossings = []
    for i, (a, b) in enumerate(comparison["pairs"]):
        left, right = locations["annotator"][a], locations["reviewer"][b]
        if left != right:
            crossings.append(
                dict(
                    pair_index=i,
                    zones=[left, right],
                    crosses_original_support="core" in (left, right),
                )
            )
    flags = set(comparison["flags"])
    if crossings:
        flags.add("zone_disagreement")
    return dict(
        id=key,
        flags=sorted(flags),
        zones_by_object=locations,
        cross_zone_pairs=crossings,
        area_checks={
            name: dict(
                status="withheld",
                independent_evidence=None,
                verified_vessel_free=None,
                adjudication=None,
            )
            for row in ZONES
            for name in row
        },
    )


def prepare(
    *,
    manifest: bytes,
    packet_sha256: str,
    readings: dict[str, bytes],
    reading_sha256: dict[str, str],
    queue: bytes,
) -> Row:
    """Bind a private overlay to two committed readings and the exact 8G-C queue.

    The coordinator supplies the independently confirmed digests after checking
    identities and the packet. Calling this function never changes the inputs.
    """
    rules = public()
    if readings.keys() != set(review.ROLES) or reading_sha256.keys() != readings.keys():
        raise ValueError("Both independent commitments are required")
    form = _form(manifest, packet_sha256)
    rows = {
        role: review._reading(
            readings[role], reading_sha256[role], role, packet_sha256, form
        )
        for role in review.ROLES
    }
    if rows["annotator"]["code"] == rows["reviewer"]["code"]:
        raise ValueError("Expected distinct reader codes")
    comparisons = [
        review._compare(rows["annotator"]["windows"][k], rows["reviewer"]["windows"][k])
        for k in pack.IDS
    ]
    expected = dict(
        schema="tritoneye.phase8gc.adjudication.v1",
        manifest_sha256=packet_sha256,
        readings=reading_sha256,
        radius_px=review.RADIUS,
        windows=comparisons,
        labels_admitted=0,
    )
    if pack._json(expected) != queue:
        raise ValueError("Changed or missing 8G-C adjudication queue")
    return dict(
        schema="tritoneye.phase8ge.border_worklist.v1",
        protocol_sha256=digest(rules),
        manifest_sha256=packet_sha256,
        queue_sha256=pack._sha(queue),
        windows=[_window(c, rows) for c in comparisons],
        area_checks_completed=0,
        independently_measured_water_km2=0,
        labels_admitted=0,
        regional_scoring=False,
    )
