"""Check the December registration lead and repeat public source discovery offline."""

from __future__ import annotations

import argparse
from typing import Any

from agents import phase8ga, phase8ge, phase8gh
from agents import phase8gh_october as october
from agents import phase8gi_ais as ais
from agents import phase8gi_flights as flights
from agents import phase8gi_registry as registry
from agents import phase8gi_station as station
from agents.artifacts import digest
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8gi_registration.json"
RESULT = "ee7181e5e4dc05f73ebcb73952cc97019ee8f0623212483cf589f1a19f168cd4"


def public() -> Row:
    phase8gh.verify(phase8gh.report())
    return dict(
        prior_sha256=phase8gh.RESULT,
        station=station.public(),
        registry=registry.public(),
        ais=ais.public(),
        flight_discovery=flights.public(),
        october=october.public(),
        external_inquiries_sent=0,
        reader_status_at_freeze="pending",
        new_reference_labels=0,
        independent_water_km2=0,
        new_split_assignments=0,
        reinstated_passes=0,
        test_access=False,
        detector_run=False,
        regional_scoring=False,
    )


def report(*, local: bool = False, rebuild: bool = False) -> Row:
    if rebuild and not local:
        raise ValueError("AIS rebuild requires local sources")
    result: Row = dict(schema="tritoneye.phase8gi.v1", public=public())
    if local:
        summary, imo, entry = registry.screen()
        result["local"] = dict(
            station=station.screen(),
            registry=summary,
            ais=ais.screen(imo, entry, rebuild=rebuild),
            flight_discovery=flights.screen(),
            october=october.screen(registry.ROOT / "october"),
        )
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT:
        raise ValueError("Changed frozen registration evidence")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed registration protocol or results")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify", action="store_true", help="Check the frozen evidence"
    )
    parser.add_argument(
        "--local", action="store_true", help="Replay private sources offline"
    )
    parser.add_argument(
        "--rebuild", action="store_true", help="Rescan all eight AIS files with --local"
    )
    args = parser.parse_args()
    if args.rebuild and not args.local:
        parser.error("--rebuild requires --local")
    result = report(local=args.local, rebuild=args.rebuild)
    if args.verify:
        verify(result)
        if not args.local:
            print("Verified the public protocol and frozen registration evidence")
            return
        print("Verified registry, station, AIS, flight discovery and October snapshots")
        result = phase8ge._review(phase8ge._handoff())
    print(_json(result).decode(), end="")


if __name__ == "__main__":
    main()
