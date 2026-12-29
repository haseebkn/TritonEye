"""Independent records for regional validation. Offline replay and private intake."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from shapely import STRtree
from shapely.errors import GEOSException

from agents import phase8ga, phase8gb, phase8ge, phase8gf, phase8gg
from agents import phase8gf_intake as intake
from agents import phase8gh_flights as flights
from agents import phase8gh_hulls as hulls
from agents import phase8gh_october as october
from agents import phase8gh_references as refs
from agents.artifacts import digest
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8gh_records.json"
RESULT = "a1eec93e25ec3bb4e4fd18b412eb4e2548865acd633f7e9d8b796e869048f9b5"


def public() -> Row:
    phase8gg.verify(phase8gg.report())
    return dict(
        prior_sha256=phase8gg.RESULT,
        reference_protocol=refs.public(),
        flight_sources_sha256=flights.SNAPSHOT,
        flight_queries_sha256=digest(flights.queries()),
        october=october.public(),
        station_amendments=hulls.public(),
        reader_status_at_freeze="pending",
        new_reference_labels=0,
        independent_water_km2=0,
        new_split_assignments=0,
        reinstated_passes=0,
        test_access=False,
        detector_run=False,
        regional_scoring=False,
    )


def report(*, local: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8gh.v1", public=public())
    if local:
        result["local"] = dict(
            scope=refs.scope(phase8gf._windows(), refs.cases()),
            flights=flights.screen(),
            station_amendments=hulls.screen(),
            october=october.screen(),
        )
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT:
        raise ValueError("Changed frozen record")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed collection protocol or search results")


def references(path: Path, checksum: str, uncertainty_us: int | None) -> Row:
    """Separate coordinator operation. Never update the frozen evidence."""
    verify(report())
    doc = intake.load(path, checksum)
    return refs.screen(
        doc,
        phase8gf._windows(),
        STRtree(phase8gb._land().values),
        refs.cases(),
        uncertainty_us,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Compare with the frozen results"
    )
    parser.add_argument(
        "--local", action="store_true", help="Replay private sources offline"
    )
    parser.add_argument(
        "--references", type=Path, help="Private corrected flight or hull manifest"
    )
    parser.add_argument("--sha256", help="Separately confirmed manifest digest")
    parser.add_argument(
        "--uncertainty-us",
        type=int,
        help="Combined clock uncertainty for hull histories",
    )
    args = parser.parse_args()
    if any(x is not None for x in (args.references, args.sha256, args.uncertainty_us)):
        if not (args.references and args.sha256) or args.verify or args.local:
            parser.error("Use --references and --sha256 separately from replay")
        try:
            result = references(args.references, args.sha256, args.uncertainty_us)
        except (
            ValueError,
            TypeError,
            KeyError,
            OSError,
            OverflowError,
            IndexError,
            GEOSException,
        ):
            parser.error(
                "Reference check failed. Check sources, digests, timing and geometry."
            )
    else:
        result = report(local=args.local)
        if args.verify:
            verify(result)
            if not args.local:
                print("Verified the public protocol and record commitments")
                return
            print("Verified local sources, interval roster and prior commitments")
            result = phase8ge._review(phase8ge._handoff())
    print(_json(result).decode(), end="")


if __name__ == "__main__":
    main()
