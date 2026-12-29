"""Entirely synthetic corrected tracks and interval histories."""

from __future__ import annotations

import hashlib
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from shapely import STRtree
from shapely.geometry import box, mapping

from agents import phase8gb
from agents import phase8gf_intake as intake
from agents import phase8gf_survey as survey
from agents import phase8gh_references as refs
from agents.artifacts import digest

Row = dict[str, Any]
AREA = box(0.02, 0.2, 0.03, 0.21)
DAY = "2026-02-01T"
START = datetime(2026, 9, 1, 12, tzinfo=UTC)
TOKEN = "999999999"
FILE = b"fabricated test fixture"
KEY = hashlib.sha256(FILE).hexdigest()


@pytest.fixture
def visits(monkeypatch: pytest.MonkeyPatch) -> list[Row]:
    windows = [
        dict(
            id=f"sample{d}",
            group=f"scene{d}",
            cohort="labrador",
            footprint=mapping(AREA),
            first_row_utc=f"2026-02-0{d}T10:00:00Z",
            last_row_utc=f"2026-02-0{d}T10:00:01Z",
        )
        for d in range(1, 5)
    ]
    monkeypatch.setattr(survey, "WINDOWS", digest(windows))
    monkeypatch.setattr(survey, "WATER_KM2", round(4 * phase8gb._area(AREA) / 1e6, 4))
    return windows


@pytest.fixture
def leads() -> list[Row]:
    return [
        dict(
            token=TOKEN,
            start=START + timedelta(days=d),
            end=START + timedelta(days=d, seconds=30),
        )
        for d in (0, 1)
    ]


@pytest.fixture
def bundle() -> Row:
    track = dict(
        flight="synthetic",
        revision="final",
        corrections_verified=True,
        start_utc=DAY + "09:59:00Z",
        end_utc=DAY + "10:02:00Z",
        from_lon_lat=[0, 0],
        to_lon_lat=[0, 1],
        visual_nm=[None, 4],
        radar_nm=[0, 10],
        conditions="clear",
    )
    row = dict(
        source="synthetic",
        source_sha256=KEY,
        licence="mock",
        permitted=True,
        independent=True,
        lineage=["mock log"],
        independence_basis="synthetic",
        start_utc=DAY + "09:59:59Z",
        end_utc=DAY + "10:00:02Z",
        uncertainty_s=1,
        footprint=mapping(AREA),
        visible=mapping(AREA),
        visibility_limits="full",
        flight_leg=track,
        method="visual",
        side="right",
        documented_mask=True,
        mask_source_sha256=KEY,
    )
    valid = dict(
        source_sha256=KEY,
        hull_id="private",
        valid_from_utc="2026-09-01T11:59:59Z",
        valid_to_utc="2026-09-01T12:00:31Z",
    )
    return dict(
        schema=intake.SCHEMA,
        sources={
            KEY: dict(
                source="synthetic",
                licence="mock",
                lineage_verified=True,
                research_use_verified=True,
            )
        },
        surveys=[row],
        observations=[],
        assignments=[dict(valid, mmsi=TOKEN)],
        lengths=[
            dict(
                valid,
                length=12,
                unit="m",
                definition="length_overall",
                independently_measured=True,
            )
        ],
    )


def test_commitments_and_aggregate(
    tmp_path: Path, visits: list[Row], leads: list[Row], bundle: Row
) -> None:
    folder = tmp_path / "files"
    folder.mkdir()
    (folder / KEY).write_bytes(FILE)
    path = tmp_path / "manifest.json"
    raw = json.dumps(bundle).encode()
    path.write_bytes(raw)
    checksum = hashlib.sha256(raw).hexdigest()
    doc = intake.load(path, checksum)
    doc["surveys"] *= 2
    report = refs.screen(doc, visits, STRtree([]), leads, 1)
    assert report["scope"]["distinct_radio_identities"] == 1
    flights = report["flight_evidence"]
    assert flights["distinct_legs"] == 1
    assert flights["coverage"]["candidate_fraction"] == 0.25
    assert flights["coverage"]["independently_measured_water_km2"] == 0
    assert report["hull_evidence"]["candidate_intervals"] == 1
    assert report["hull_evidence"]["verified_lengths"] == 0
    assert not report["labels_admitted"] and not report["regional_scoring"]
    for needle in [TOKEN, "coordinates", "synthetic", "private", KEY, "2026-09"]:
        assert needle not in json.dumps(report)
    with pytest.raises(ValueError):
        intake.load(path, "0" * 64)
    (folder / KEY).write_bytes(b"changed")
    with pytest.raises(ValueError):
        intake.load(path, checksum)


@pytest.mark.parametrize(
    "key,value",
    [
        ("method", "model"),
        ("side", "both"),
        ("mask_source_sha256", "f" * 64),
        ("side", "left"),
        ("documented_mask", 1),
        ("lineage", []),
        ("start_utc", DAY + "09:58:59Z"),
        ("end_utc", DAY + "10:02:01Z"),
        ("end_utc", DAY + "10:00:02"),
        ("visible", mapping(box(-0.03, 0.2, -0.02, 0.21))),
        ("visible", mapping(box(0.1, 0.2, 0.11, 0.21))),
        ("visible", mapping(box(0.01, 1.1, 0.02, 1.2))),
    ],
)
def test_reject_unsubstantiated_masks(
    visits: list[Row], bundle: Row, key: str, value: Any
) -> None:
    bundle["surveys"][0][key] = value
    with pytest.raises(ValueError):
        refs.flights(bundle, visits, STRtree([]))


@pytest.mark.parametrize(
    "key,value",
    [
        ("revision", "unknown"),
        ("corrections_verified", False),
        ("conditions", ""),
        ("visual_nm", [1, -1]),
        ("radar_nm", [float("nan"), 0]),
        ("visual_nm", [1, False]),
        ("visual_nm", [None, None]),
        ("visual_nm", [5]),
        ("from_lon_lat", [0, 100]),
        ("to_lon_lat", [None, 1]),
        ("to_lon_lat", [0, 0]),
        ("end_utc", DAY + "09:59:00Z"),
    ],
)
def test_reject_invalid_tracks(
    visits: list[Row], bundle: Row, key: str, value: Any
) -> None:
    bundle["surveys"][0]["flight_leg"][key] = value
    with pytest.raises(ValueError):
        refs.flights(bundle, visits, STRtree([]))


def test_obscured_or_unverified_masks(visits: list[Row], bundle: Row) -> None:
    row = bundle["surveys"][0]
    row["lineage"] = ["scene1"]
    assert refs.flights(bundle, visits, STRtree([]))["coverage"]["usable_masks"] == 0
    row["lineage"] = ["independent"]
    row["uncertainty_s"] = 1.000001
    assert (
        refs.flights(bundle, visits, STRtree([]))["coverage"]["candidate_water_km2"]
        == 0
    )


def test_positions_do_not_prove_area(visits: list[Row], bundle: Row) -> None:
    row = bundle["surveys"][0]
    del row["visible"]
    leg = row["flight_leg"]
    next_leg = dict(
        leg,
        start_utc=leg["end_utc"],
        end_utc=DAY + "10:05:00Z",
        from_lon_lat=leg["to_lon_lat"],
        to_lon_lat=[0, 2],
    )
    bundle["surveys"].insert(0, dict(row, flight_leg=next_leg))
    report = refs.flights(bundle, visits, STRtree([]))
    assert report["coverage"]["candidate_water_km2"] == 0
    assert report["distinct_legs"] == 2 and not report["unbridged_gaps"]
    next_leg["start_utc"] = DAY + "10:03:00Z"
    assert refs.flights(bundle, visits, STRtree([]))["unbridged_gaps"] == 1
    next_leg["revision"] = "earlier"
    with pytest.raises(ValueError):
        refs.flights(bundle, visits, STRtree([]))
    next_leg.update(revision="final", start_utc=leg["end_utc"], from_lon_lat=[0, 0])
    with pytest.raises(ValueError):
        refs.flights(bundle, visits, STRtree([]))
    next_leg.update(start_utc=leg["start_utc"])
    with pytest.raises(ValueError):
        refs.flights(bundle, visits, STRtree([]))


def test_full_span_and_conflicts(bundle: Row, leads: list[Row]) -> None:
    assert refs.histories(bundle, leads, 999999)["candidate_intervals"] == 1
    assert refs.histories(bundle, leads, 1000000)["candidate_intervals"] == 0
    record = bundle["assignments"][0]
    # A conflicting assignment at the very end invalidates this interval.
    bundle["assignments"].append(
        dict(record, hull_id="other", valid_from_utc="2026-09-01T12:00:30Z")
    )
    assert refs.histories(bundle, leads, 0)["candidate_intervals"] == 0
    bundle["assignments"].pop()
    bundle["lengths"][0]["independently_measured"] = False
    assert refs.histories(bundle, leads, 0)["candidate_intervals"] == 0
    bundle["lengths"][0].update(
        independently_measured=True, valid_to_utc="2026-09-01T12:00:29Z"
    )
    assert refs.histories(bundle, leads, 0)["candidate_intervals"] == 0


@pytest.mark.parametrize("uncertainty", [None, False, -1])
def test_explicit_uncertainty(
    bundle: Row, leads: list[Row], uncertainty: int | None
) -> None:
    with pytest.raises(ValueError):
        refs.histories(bundle, leads, uncertainty)


def test_odd_microseconds_and_incompatible_rosters(
    bundle: Row, visits: list[Row], leads: list[Row]
) -> None:
    leads[0]["end"] += timedelta(microseconds=1)
    bundle["lengths"][0]["valid_to_utc"] = "2026-09-01T12:00:30.000002Z"
    assert refs.histories(bundle, leads, 0)["candidate_intervals"] == 0
    bundle["lengths"][0]["valid_to_utc"] = "2026-09-01T12:00:30.000003Z"
    assert refs.histories(bundle, leads, 0)["candidate_intervals"] == 1
    bundle["observations"] = [{}]
    with pytest.raises(ValueError, match="8G-F"):
        refs.screen(bundle, visits, STRtree([]), leads, 0)
    visits[0]["last_row_utc"] = "2026-09-01T12:00:00Z"
    with pytest.raises(ValueError, match="Reassess"):
        refs.scope(visits, leads)
