"""Phase 8G-F. Offline archive replay and isolated intake for future evidence."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from shapely import STRtree

from agents import phase8ga, phase8gb, phase8ge
from agents import phase8ge_timing as timing
from agents import phase8gf_ais as ais
from agents import phase8gf_identity as identity
from agents import phase8gf_intake as intake
from agents import phase8gf_survey as survey
from agents import phase8gf_swaths as swaths
from agents.artifacts import digest
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8gf_collection.json"
RESULT = "a50faca96e11436706c058d29054ae5d87f8b2fce3260e502ef276b6b980f36d"


def public() -> Row:
    phase8ge.verify(phase8ge.report())
    prior = phase8ga._read(phase8ge.RECEIPT)["local"]["timing"]["labrador"]
    if prior["private_windows_sha256"] != survey.WINDOWS:
        raise ValueError("Changed survey areas")
    return dict(
        prior_sha256=phase8ge.RESULT,
        identity=identity.public(),
        survey=survey.public(),
        reference_schema=intake.SCHEMA,
        nsidc_collections=swaths.COLLECTIONS,
        swaths_sha256=swaths.SNAPSHOT,
        ais_days=list(ais.DAYS),
        ais_listing_sha256=ais.INDEX,
        ais_inventory_sha256=ais.PLAN,
        ais_files_sha256=ais.COMPRESSED,
        nafo_response_sha256=ais.REGISTER,
        reader_status_at_freeze="pending",
        new_reference_labels=0,
        independent_water_km2=0,
        new_split_assignments=0,
        test_access=False,
        detector_run=False,
        regional_scoring=False,
    )


def _windows() -> list[Row]:
    summary, rows = timing.extract()
    if digest(summary) != digest(phase8ga._read(phase8ge.RECEIPT)["local"]["timing"]):
        raise ValueError("Changed footprint or radar clock")
    return rows


def report(*, local: bool = False, rebuild: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8gf.v1", public=public())
    if local or rebuild:
        rows = _windows()
        # No source in this frozen search supplied a continuous visibility mask.
        # Future submissions are deliberately separate from this receipt.
        result["local"] = dict(
            nasa=swaths.screen(rows),
            survey=survey.screen(rows, [], STRtree(phase8gb._land().values)),
            ais=ais.screen(rows, rebuild=rebuild),
        )
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT or digest(expected["local"]["ais"]) != ais.DIAGNOSTIC:
        raise ValueError("Changed frozen collection")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed evidence or collection rules")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Compare with the frozen aggregate"
    )
    parser.add_argument(
        "--local",
        action="store_true",
        help="Verify cached files and replay local metadata",
    )
    parser.add_argument(
        "--rebuild",
        action="store_true",
        help="Also decompress and scan all eight AIS files",
    )
    parser.add_argument("--references", type=Path, help="Private evidence manifest")
    parser.add_argument("--sha256", help="Separately confirmed manifest checksum")
    args = parser.parse_args()
    if args.references is not None or args.sha256 is not None:
        if (
            not (args.references and args.sha256)
            or args.local
            or args.rebuild
            or args.verify
        ):
            parser.error("Use --references with --sha256 separately from replay")
        verify(report())
        doc = intake.load(args.references, args.sha256)
        print(
            _json(
                intake.screen(_windows(), STRtree(phase8gb._land().values), doc)
            ).decode(),
            end="",
        )
        return
    result = report(local=args.local, rebuild=args.rebuild)
    if not args.verify:
        print(_json(result).decode(), end="")
        return
    verify(result)
    if "local" in result:
        print(
            "Verified full AIS replay"
            if args.rebuild
            else "Verified local archives and cached AIS aggregate"
        )
        print(_json(phase8ge._review(phase8ge._handoff())).decode(), end="")
    else:
        print("Verified the public protocol and collection receipt")


if __name__ == "__main__":
    main()
