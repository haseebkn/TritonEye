"""Feasibility limits, public commitments and synthetic catalogue responses."""

from __future__ import annotations

import json
import re
from hashlib import sha256
from pathlib import Path
from typing import Any

import pytest
from shapely.geometry import box, mapping

from agents import phase8ga, phase8gc_size
from agents import phase8gj as study
from agents import phase8gj_pool as pool
from agents.baseline_statistics import binomial_interval, poisson_interval

Row = dict[str, Any]
DAY = "2026-07-01"
TARGETS: Row = dict(
    min_independent_blocks=5,
    min_vessels=30,
    min_coverage=0.9,
    min_recall=0.7,
    max_false_alarms_per_km2=0.1,
    family_alpha=0.05,
)
PASSING: Row = dict(blocks=5, entries=30, measured=0.9, processed=0.9)


@pytest.fixture(scope="module")
def inputs() -> dict[str, Row]:
    return phase8ga._inventory()


@pytest.mark.parametrize(
    ("change", "reason"),
    [
        ({}, None),
        ({"blocks": 4}, "independent_blocks"),
        ({"entries": 29}, "labelled_vessels"),
        ({"measured": 0.8999}, "measured_water"),
        ({"processed": 0.8999}, "processed_water"),
    ],
)
def test_each_target_can_block_alone(change: Row, reason: str | None) -> None:
    assert study.unmet(TARGETS, **(PASSING | change)) == ([reason] if reason else [])


def test_margins_are_the_tightest_passing_counts() -> None:
    result = study.margins(TARGETS, {"small": 60.0, "packet": 157.6466})
    alpha = TARGETS["family_alpha"] / 18
    assert result["adjusted_alpha"] == round(alpha, 8)
    for total, hits in result["detections_needed_by_vessels"].items():
        now = binomial_interval(hits, int(total), alpha)
        fewer = binomial_interval(hits - 1, int(total), alpha)
        assert now and fewer and fewer[0] < 0.7 <= now[0]
    allowed = result["most_false_alarms_by_water"]
    # Sixty km2 cannot satisfy the bound even with zero false alarms.
    assert allowed["small"] == -1
    now = poisson_interval(allowed["packet"], 157.6466, alpha)
    more = poisson_interval(allowed["packet"] + 1, 157.6466, alpha)
    assert now and more and now[1] <= 0.1 < more[1]


def test_best_cases_never_overstate_the_pool(inputs: dict[str, Row]) -> None:
    result = study.feasibility(inputs, pool.areas(inputs))
    cases = result["best_case"]
    assert all(case["unmet"] for case in cases.values())
    assert cases["records_alone"]["independent_blocks"] == 0
    assert cases["packet_of_eight_read"]["independent_blocks"] == 2
    assert cases["all_eighteen_read"]["unmet"] == ["processed_water"]
    assert result["flight_inquiry"]["days_shared_with_pool"] == 0
    assert (
        cases["packet_of_eight_read"]["entries_that_could_be_vessels"]
        + cases["benchmark_ten_read"]["entries_that_could_be_vessels"]
        == cases["all_eighteen_read"]["entries_that_could_be_vessels"]
        == 32
    )


def test_shared_survey_date_forces_reassessment(
    monkeypatch: pytest.MonkeyPatch, inputs: dict[str, Row]
) -> None:
    rows = pool.areas(inputs)
    monkeypatch.setattr(study, "SURVEY_DAYS", (rows[0]["first_row_utc"][:10],))
    with pytest.raises(ValueError, match="survey dates"):
        study.feasibility(inputs, rows)


def test_pool_excludes_training_and_test(inputs: dict[str, Row]) -> None:
    rows = pool.areas(inputs)
    other = {r["id"] for r in phase8ga._benchmark(inputs)[1] if r["split"] == "test"}
    assert len(rows) == len({r["id"] for r in rows}) == 18
    assert other and not other & {r["id"] for r in rows}
    assert "2026-02-09" not in pool.days(rows)


def test_product_interval_covers_the_truncated_end() -> None:
    name = "S1C_IW_GRDH_1SDH_20260701T101153_20260701T101218_008421_010A93_7EC7.SAFE"
    start, end = pool._interval(name)
    assert (end - start).total_seconds() == 26
    for bad in (
        name.replace("IW", "EW"),
        name.replace("T101218", "T101153", 1).replace("T101153_", "T101453_", 1),
    ):
        with pytest.raises(ValueError):
            pool._interval(bad)


def item(first: str = "12:00:00", last: str = "12:00:10", **change: Any) -> Row:
    return (
        dict(
            id="one",
            collection=pool.RADAR[0],
            geometry=mapping(box(-59, 50, -57, 52)),
            properties=dict(
                datetime=f"{DAY}T{first}Z",
                start_datetime=f"{DAY}T{first}Z",
                end_datetime=f"{DAY}T{last}Z",
                spatial_resolution=50,
            ),
        )
        | change
    )


def area(first: str, last: str, shape: Any = None) -> Row:
    return dict(
        id="area",
        first_row_utc=f"{DAY}T{first}Z",
        last_row_utc=f"{DAY}T{last}Z",
        footprint=mapping(shape or box(-58.5, 50.5, -58, 51)),
    )


@pytest.mark.parametrize(
    ("first", "last", "gap"),
    [
        ("12:00:10", "12:00:30", 0.0),
        ("12:00:11", "12:00:30", 1.0),
        ("11:59:00", "11:59:59", 1.0),
    ],
)
def test_closed_time_gap(first: str, last: str, gap: float) -> None:
    result = pool.compare([area(first, last)], [item()])
    assert result["closest_gap_s"] == gap
    assert result["simultaneous_pairs"] == int(gap == 0)
    assert result["areas_enclosed"] == 1


def test_no_overlap_is_unknown_not_zero() -> None:
    edge = area("12:00:00", "12:00:20", box(-57, 50, -56, 51))
    other_day = item()
    other_day["properties"] = {
        k: v.replace(DAY, "2026-07-02") if isinstance(v, str) else v
        for k, v in other_day["properties"].items()
    }
    for rows, items in (
        ([edge], [item()]),
        ([area("12:00:00", "12:00:20")], [other_day]),
    ):
        result = pool.compare(rows, items)
        assert result["areas_touched"] == 0
        assert result["closest_gap_s"] is None


def test_near_needs_full_enclosure_and_the_time_limit() -> None:
    inside = area("12:15:10", "12:15:30")
    late = area("12:15:11", "12:15:30")
    partial = area("12:00:11", "12:00:30", box(-57.5, 50, -56.5, 51))
    assert pool.near([inside], [item()])["areas_by_product"] == {"RCM 50 m": 1}
    assert pool.near([late], [item()])["areas"] == 0
    assert pool.near([partial], [item()])["areas"] == 0
    raw = item(collection=pool.RADAR[2])
    assert pool.near([inside], [raw])["areas_by_product"] == {"RADARSAT-2 raw": 1}


def chain(url: str) -> list[Row]:
    cursor = url + "&page_token=dGVzdA"
    return [
        dict(
            type="FeatureCollection",
            features=[item()],
            numberReturned=1,
            links=[dict(rel="self", href=url), dict(rel="next", href=cursor)],
        ),
        dict(
            type="FeatureCollection",
            features=[],
            numberReturned=0,
            links=[dict(rel="self", href=cursor)],
        ),
    ]


def test_complete_radar_and_optical_searches() -> None:
    radar = pool.queries([DAY])[f"{DAY}-{pool.RADAR[0]}"]
    assert len(pool._complete(radar, chain(radar))) == 1
    optical = pool.queries([DAY])[f"{DAY}-{pool.OPTICAL[0]}"]
    page = dict(
        type="FeatureCollection",
        features=[item()],
        numberReturned=1,
        numberMatched=1,
        links=[],
    )
    assert len(pool._complete(optical, [page])) == 1
    with pytest.raises(ValueError, match="Truncated"):
        pool._complete(optical, [page | {"numberMatched": 2}])


@pytest.mark.parametrize(
    "change", ["none", "truncated", "count", "scope", "repeated", "extra", "query"]
)
def test_incomplete_radar_search(change: str) -> None:
    url = pool.queries([DAY])[f"{DAY}-{pool.RADAR[0]}"]
    pages = chain(url)
    if change == "none":
        pages = []
    elif change == "truncated":
        pages.pop()
    elif change == "count":
        pages[0]["numberReturned"] = 2
    elif change == "scope":
        pages[0]["links"][1]["href"] = pages[1]["links"][0]["href"] = "https://x.test/"
    elif change == "repeated":
        pages[0].update(features=[item(), item()], numberReturned=2)
    elif change == "extra":
        pages.append(pages[-1])
    else:
        pages[0]["links"][0]["href"] = url + "0"
    with pytest.raises(ValueError):
        pool._complete(url, pages)


def test_changed_catalogue_and_listing(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    (tmp_path / "x.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="Changed catalogue"):
        pool.catalogue(tmp_path, [DAY])
    with pytest.raises(ValueError, match="year listing"):
        study._uploads(b"<EnumerationResults/>")
    raw = (
        b"<EnumerationResults><Blobs><Blob><Name>csv2/csv2026/ais-2026-09-30.csv.zst"
        b"</Name><Properties><Last-Modified>Mon, 07 Dec 2026 20:29:52 GMT"
        b"</Last-Modified></Properties></Blob></Blobs><NextMarker/>"
        b"</EnumerationResults>"
    )
    monkeypatch.setattr(study, "YEAR", sha256(raw).hexdigest())
    assert study._uploads(raw)[0]["days_after_last"] == 68
    partial = raw.replace(b"<NextMarker/>", b"<NextMarker>more</NextMarker>")
    monkeypatch.setattr(study, "YEAR", sha256(partial).hexdigest())
    with pytest.raises(ValueError, match="Incomplete"):
        study._uploads(partial)


def test_contacts_return_counts_only(
    monkeypatch: pytest.MonkeyPatch, inputs: dict[str, Row]
) -> None:
    target = next(
        r for r in phase8ga._benchmark(inputs)[1] if r["split"] == "validation"
    )
    lon, lat = target["center"]
    fake: Row = dict(
        mmsi="316999999",
        group=target["acquisition_group"],
        lon=lon,
        lat=lat,
        moving=True,
        spans=True,
        displacement_moving=True,
    )
    still = fake | dict(mmsi="999999999", moving=False)
    away = fake | dict(mmsi="999999998", lon=lon + 5)
    monkeypatch.setattr(phase8gc_size, "_supports", lambda: [fake, still, away])
    result = study.contacts(inputs)
    assert result["inside_validation"]["all"]["contacts"] == 2
    assert result["inside_validation"]["moving"]["contacts"] == 1
    assert result["motion_identities_with_canadian_prefix"] == 1
    assert not re.search(r"\d{7}", json.dumps(result))


def test_public_verification_needs_no_private_data(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(study, "local", lambda: pytest.fail("Unexpected local access"))
    result = study.report()
    study.verify(result)
    for key in (
        "new_reference_labels",
        "independent_water_km2",
        "external_inquiries_sent",
        "new_split_assignments",
        "reinstated_passes",
        "test_access",
        "detector_run",
        "regional_scoring",
    ):
        assert not result["public"][key]
    result["public"]["new_reference_labels"] = 1
    with pytest.raises(ValueError, match="inputs or results"):
        study.verify(result)
    altered = tmp_path / "receipt.json"
    altered.write_text(json.dumps(result), encoding="utf8")
    monkeypatch.setattr(study, "RECEIPT", altered)
    with pytest.raises(ValueError, match="frozen"):
        study.verify(result)


def test_frozen_receipt_keeps_unknowns_and_hides_identities() -> None:
    receipt = phase8ga._read(study.RECEIPT)
    study.verify(receipt)
    local = receipt["local"]
    assert local["october"]["october_matching_brackets"] is None
    assert local["pool_search"]["radar"]["benchmark"]["simultaneous_pairs"] == 0
    assert local["pool_search"]["verified_visibility_masks"] == 0
    assert local["contacts"]["inside_validation"]["moving"]["contacts"] == 0
    assert not re.search(r'(?<![0-9a-f."])\d{9}(?![0-9a-f])', json.dumps(receipt))
