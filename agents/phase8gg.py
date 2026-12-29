"""Replay radar, flight and vessel reference searches offline."""

from __future__ import annotations

import argparse
from typing import Any

from agents import phase8ga, phase8ge, phase8gf
from agents import phase8gg_flights as flights
from agents import phase8gg_hulls as hulls
from agents import phase8gg_october as october
from agents import phase8gg_radar as radar
from agents.artifacts import digest
from agents.public_navigation import _json

Row = dict[str, Any]
RECEIPT = phase8ga.EVIDENCE / "phase8gg_collection.json"
RESULT = "40cc89c9988cb719f2e66ded88ab318200b1e62df8701ef34c4fc57fa065b6b8"


def public() -> Row:
    """Bind prior rules and source selections without reading private files."""
    phase8gf.verify(phase8gf.report())
    return dict(
        prior_sha256=phase8gf.RESULT,
        radar=radar.public(),
        flight_sources_sha256=flights.SNAPSHOT,
        flight_queries_sha256=digest(flights.queries()),
        october=october.public(),
        registry=dict(doi=hulls.DOI, licence=hulls.LICENCE, files=hulls.FILES.copy()),
        reader_status_at_freeze="pending",
        new_reference_labels=0,
        independent_water_km2=0,
        new_split_assignments=0,
        test_access=False,
        detector_run=False,
        regional_scoring=False,
    )


def report(*, local: bool = False) -> Row:
    result: Row = dict(schema="tritoneye.phase8gg.v1", public=public())
    if local:
        result["local"] = dict(
            radar=radar.screen(phase8gf._windows()),
            flights=flights.screen(),
            october=october.screen(),
            historical_lengths=hulls.screen(),
        )
    return result


def verify(result: Row) -> None:
    expected = phase8ga._read(RECEIPT)
    if digest(expected) != RESULT:
        raise ValueError("Changed frozen collection")
    if "local" not in result:
        del expected["local"]
    if digest(result) != digest(expected):
        raise ValueError("Changed collection protocol or search results")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--local", action="store_true", help="Replay the private metadata cache offline"
    )
    parser.add_argument(
        "--verify", action="store_true", help="Check against the frozen collection"
    )
    args = parser.parse_args()
    result = report(local=args.local)
    if not args.verify:
        print(_json(result).decode(), end="")
        return
    verify(result)
    if args.local:
        print("Verified the four local searches and earlier commitments")
        print(_json(phase8ge._review(phase8ge._handoff())).decode(), end="")
    else:
        print("Verified the public protocol and collection receipt")


if __name__ == "__main__":
    main()
