"""Phase 8G-E. Verify the border protocol and screen independent references offline."""

from __future__ import annotations

import argparse
from typing import Any

from agents import phase8ga, phase8gb_pack, phase8gc, phase8gc_review, phase8gd
from agents import phase8ge_border as border
from agents import phase8ge_hulls as hulls
from agents import phase8ge_ice as ice
from agents import phase8ge_optical as optical
from agents import phase8ge_timing as timing
from agents.artifacts import digest, sha256_file
from agents.public_cache import publish_once
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8ge_references.json"
PROTOCOL = "e77f22be10efce296a4344b932d0b7f1b5666c636370863ab6b6dccf6099aedc"
RESULT = "df1d272f70912333b1a446ec01255c373d8ff51cbfcd77b2d26339dc3bdf7c64"


def public() -> Row:
    previous = phase8gd._published()
    if digest(previous["public"]) != digest(phase8gd.public()):
        raise ValueError("Changed coverage commitments")
    rules = border.public()
    baseline = previous["local"]["transfer"]
    if (
        digest(rules) != PROTOCOL
        or rules["core_pixels"] != baseline["original_supported_pixels"]
        or rules["border_pixels"] + rules["core_pixels"] != baseline["supported_pixels"]
        or baseline["supported_pixels"] != baseline["evaluation_pixels"]
        or rules["windows"] != previous["local"]["centres_verified_dn_and_sigma"]
    ):
        raise ValueError("Changed support or border rules")
    return dict(
        prior_sha256=phase8gd.RESULT,
        border_protocol_sha256=PROTOCOL,
        border=rules,
        optics_queries_sha256=digest(optical.queries()),
        iip_seasons_sha256={str(k): v for k, v in ice.HASHES.items()},
        human_review="pending",
        reference_labels_admitted=0,
        independently_measured_water_km2=0,
        new_split_assignments=0,
        test_access=False,
        regional_scoring=False,
        detector_run=False,
    )


def _handoff() -> str:
    receipt = phase8ga._read(phase8gc.ROOT / "handoff.json")
    frozen = phase8ga._read(phase8gc.RECEIPT)["local"]["reader_package"]
    if (
        digest(receipt) != frozen["handoff_sha256"]
        or sha256_file(phase8gc.ROOT / "reader.zip") != receipt["archive_sha256"]
    ):
        raise ValueError("Changed reader package")
    return str(receipt["manifest_sha256"])


def _review(checksum: str) -> Row:
    return phase8gc_review.assess(
        phase8gc.PACKET, phase8gc.ROOT / "returns", packet_sha256=checksum
    )


def worklist() -> None:
    """Separate future action for the coordinator, after 8G-C has both returns."""
    verify(report())
    checksum = _handoff()
    if _review(checksum)["status"] != "adjudication_required":
        raise ValueError("Requires both bound readings and the 8G-C queue")
    folder = phase8gc.ROOT / "returns"
    read = phase8gb_pack._read
    data = border.prepare(
        manifest=read(phase8gc.PACKET / "manifest.json"),
        packet_sha256=checksum,
        readings={
            role: read(folder / (role + ".json")) for role in phase8gc_review.ROLES
        },
        reading_sha256={
            role: read(folder / (role + ".sha256")).decode("ascii")
            for role in phase8gc_review.ROLES
        },
        queue=read(folder / phase8gc_review.QUEUE),
    )
    path = optical.ROOT / "border_worklist.json"
    if path.resolve() != path:
        raise ValueError("Indirect coordinator output")
    publish_once(path, _json(data))


def _local() -> Row:
    clocks, rows = timing.extract()
    return dict(
        timing=clocks,
        optical=optical.screen(rows),
        ice_patrol=ice.screen(rows, optical.ROOT / "iip"),
        vessel_size=hulls.screen(rows),
    )


def report(*, local: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8ge.v1", public=public())
    if local:
        result["local"] = _local()
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT:
        raise ValueError("Changed reference receipt")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed border rules or reference evidence")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local",
        action="store_true",
        help="Replay private metadata and report reader status",
    )
    parser.add_argument(
        "--verify", action="store_true", help="Check the frozen commitments"
    )
    parser.add_argument(
        "--worklist",
        action="store_true",
        help="Coordinator only, after the 8G-C queue exists",
    )
    args = parser.parse_args()
    if args.worklist:
        if args.verify or args.local:
            parser.error("Keep worklist creation separate from verification")
        worklist()
        print("Private border worklist checked. No decisions recorded.")
        return
    result = report(local=args.local)
    if args.verify:
        verify(result)
        print(
            "Verified protocol and local reference searches"
            if args.local
            else "Verified public protocol and receipt"
        )
    else:
        print(_json(result).decode(), end="")
    if args.local:
        print(_json(_review(_handoff())).decode(), end="")


if __name__ == "__main__":
    main()
