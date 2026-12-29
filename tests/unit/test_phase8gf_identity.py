"""Synthetic hull histories. No real identities, clocks or licensed data."""

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from agents import phase8gf_identity as identity

Row = dict[str, Any]
T = datetime(2026, 2, 2, 10, tzinfo=UTC)


@pytest.fixture
def case() -> Row:
    common = dict(
        hull_id="synthetic-hull",
        valid_from_utc="2026-02-01T00:00:00Z",
        valid_to_utc="2026-02-03T00:00:00Z",
    )
    return dict(
        mmsi="999999999",
        line_time=T,
        uncertainty=timedelta(seconds=1),
        assignments=[dict(common, mmsi="999999999", source_sha256="a" * 64)],
        lengths=[
            dict(
                common,
                source_sha256="b" * 64,
                length=30.48,
                unit="m",
                definition="length_overall",
                independently_measured=True,
            )
        ],
        sources={
            key
            * 64: dict(
                source="synthetic " + key,
                licence="synthetic research",
                lineage_verified=True,
                research_use_verified=True,
            )
            for key in ("a", "b")
        },
    )


def withheld(case: Row) -> None:
    result = identity.screen(**case)
    assert result["status"] == "withheld"
    assert result["length_m"] is None


def test_private_candidate_only(case: Row) -> None:
    sizes = case["lengths"]
    sizes.append(dict(sizes[0], length=100, unit="ft"))
    sizes.append(dict(sizes[0], length=3048, unit="cm"))
    sizes.append(dict(sizes[0], length=30480, unit="mm"))
    assert identity.screen(**case) == dict(
        status="candidate_for_human_review", length_m=30.48
    )
    public = identity.public()
    assert not any(
        public[k] for k in ("labels_admitted", "reinstated_passes", "split_assignments")
    )
    sizes[-1]["length"] += 1
    withheld(case)
    sizes.reverse()
    withheld(case)


@pytest.mark.parametrize("kind", ["assignments", "lengths"])
def test_both_records_must_cover_the_entire_closed_query(case: Row, kind: str) -> None:
    record = case[kind][0]
    record["valid_from_utc"] = "2026-02-02T09:59:59Z"
    record["valid_to_utc"] = "2026-02-02T10:00:01.000001+00:00"
    assert identity.screen(**case)["status"] == "candidate_for_human_review"
    record["valid_to_utc"] = "2026-02-02T10:00:01Z"
    withheld(case)
    record["valid_from_utc"] = "2026-02-02T10:00:00.0000001Z"
    case["uncertainty"] = timedelta(0)
    withheld(case)
    record["valid_from_utc"] = "2026-02-02T09:59:59"
    withheld(case)
    record["valid_from_utc"] = "2026-02-02T10:03:00Z"
    withheld(case)
    case[kind].clear()
    withheld(case)


def test_reassignment_half_open_boundary_and_partial_conflicts(case: Row) -> None:
    links = case["assignments"]
    links.append(dict(links[0], hull_id="earlier", valid_to_utc="2026-02-02T09:59:59Z"))
    assert identity.screen(**case)["length_m"] == 30.48
    links[1]["valid_to_utc"] = "2026-02-02T09:59:59.000001Z"
    withheld(case)
    links[1]["valid_to_utc"] = "2026-02-02T10:00:02Z"
    links[1]["valid_from_utc"] = "2026-02-02T10:00:01Z"
    withheld(case)


def test_no_join_by_length_or_approximate_identity(case: Row) -> None:
    case["assignments"][0]["mmsi"] = "999999998"
    withheld(case)
    case["assignments"][0]["mmsi"] = case["mmsi"]
    case["lengths"][0]["hull_id"] = "another-hull"
    withheld(case)


@pytest.mark.parametrize(
    "change",
    [
        dict(unit="feet?"),
        dict(length=float("nan")),
        dict(length=float("inf")),
        dict(length=True),
        dict(length=0),
        dict(definition="registered"),
        dict(independently_measured=False),
        dict(source_sha256="f" * 64),
    ],
)
def test_missing_or_ambiguous_lengths(case: Row, change: Row) -> None:
    case["lengths"][0].update(change)
    withheld(case)


@pytest.mark.parametrize("key", ["a", "b"])
def test_verified_provenance_for_both_links(case: Row, key: str) -> None:
    source = case["sources"][key * 64]
    for field in ("source", "licence", "lineage_verified", "research_use_verified"):
        value = source.pop(field)
        withheld(case)
        source[field] = value
    case["sources"].clear()
    withheld(case)


def test_unknown_or_negative_time_uncertainty(case: Row) -> None:
    for update in (
        dict(line_time=T.replace(tzinfo=None)),
        dict(uncertainty=None),
        dict(uncertainty=timedelta(microseconds=-1)),
        dict(mmsi="999999999.0"),
    ):
        with pytest.raises(ValueError, match="line time"):
            identity.screen(**dict(case, **update))
