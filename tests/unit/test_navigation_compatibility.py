"""Use synthetic navigation and priors with the public release contracts."""

import json
from datetime import UTC, datetime, timedelta
from typing import Any
from uuid import UUID

import pytest

from agents import navigation_compatibility as compatibility
from agents import navigation_exposure
from agents.ais_validation import utc_string
from agents.mastertrack import bracket, refine
from agents.public_tracks import SOURCES

Row = dict[str, Any]
Voyages = dict[str, list[Row]]


def _box(x: float, d: float) -> Row:
    ring = [[x - d, 48], [x + d, 48], [x + d, 50], [x - d, 50], [x - d, 48]]
    return {"type": "Polygon", "coordinates": [ring]}


def _item(voyage: str, i: int, x: float) -> tuple[Row, Row]:
    t = datetime.combine(SOURCES[voyage].start, datetime.min.time(), UTC)
    start = t + timedelta(days=i)
    end = start + timedelta(seconds=20)
    mode = "1SDH" if i else "1SDV"
    name = (
        f"S1A_IW_GRDH_{mode}_{start:%Y%m%dT%H%M%S}_{end:%Y%m%dT%H%M%S}"
        f"_051812_{i:06X}_ADDE.SAFE"
    )
    uid = str(UUID(int=i + 1))
    footprint = _box(x, 1)
    item = {
        "classification": "interior",
        "acquisition_group": f"S1A_051812_{i:06X}",
        "product_name": name,
        "product_id": uid,
        "polarization": "HH/HV" if i else "VV/VH",
        "lat": 49.0,
        "lon": x,
        "movement_buffer_m": 1000,
        "start_utc": utc_string(start),
        "end_utc": utc_string(end),
        "midpoint_utc": utc_string(start + (end - start) / 2),
        "catalogue_record": {
            "Id": uid,
            "Name": name,
            "ContentDate": {"Start": utc_string(start), "End": utc_string(end)},
            "GeoFootprint": footprint,
        },
    }
    fixes = {t: {"lon": x, "lat": 49.0, "flag": "1"} for t in bracket(item)}
    return item, refine(item, fixes, footprint)


@pytest.fixture
def evidence(monkeypatch: pytest.MonkeyPatch) -> tuple[Voyages, Voyages]:
    priors = [{"geometry": _box(-51, 0.01), "split": "quarantine"}]
    monkeypatch.setattr(
        navigation_exposure,
        "_inventory",
        lambda ids: (
            priors,
            [_box(-46, 0.1)],
            set(),
            {"prior_metadata_uuid_match": False},
        ),
    )
    candidates: Voyages = {}
    windows: Voyages = {}
    i = 0
    for voyage, count in (("MSM123", 6), ("M212", 2), ("M213", 1)):
        for _ in range(count):
            item, row = _item(voyage, i, -56.95 if i == 2 else -58.0 + i)
            candidates.setdefault(voyage, []).append(item)
            windows.setdefault(voyage, []).append(row)
            i += 1
    return candidates, windows


def test_compatibility_preserves_quarantine_and_band_contracts(
    evidence: tuple[Voyages, Voyages],
) -> None:
    report = compatibility.assess_compatibility(*evidence)
    assert report["research_mode_and_band_matches"] == report["native_groups"] == 8
    assert report["by_voyage"] == {"MSM123": 5, "M212": 2, "M213": 1}
    contracts = report["contracts"]
    assert contracts["detector_bands"] == ["VV", "VH"]
    assert contracts["research_bands"] == ["HH", "HV"]
    assert contracts["units"] == "sigma0_db"
    assert contracts["separate_classifier_chip_px"] == 75
    assert report["detector_eligible"] == report["labels_admitted"] == 0
    assert report["transfer_compatibility_established"] is False
    assert report["training_approved"] is report["imagery_cleared"] is False
    assert report["split_assigned"] is False
    assert report["navigation_roi_pairs_within_guard"] == [["MSM123/2", "MSM123/3"]]
    conflicts = [r for r in report["by_candidate"] if r["prior_roi_conflict"]]
    assert len(conflicts) == report["prior_roi_conflicts"] == 1
    assert conflicts[0]["prior_gap_km_floor"]["quarantine"] == 0
    assert conflicts[0]["candidate"] == "M212/2"
    for sensitive in ("-56.95", ".SAFE", "product_id", "2023-", "fixes", "/data/"):
        assert sensitive not in json.dumps(report)


@pytest.mark.parametrize("problem", ["missing", "reordered", "gap", "band", "reused"])
def test_inconsistent_evidence_aborts(
    evidence: tuple[Voyages, Voyages], problem: str
) -> None:
    hits, rows = evidence
    if problem == "missing":
        rows["M212"].pop()
    elif problem == "reordered":
        rows["M212"].reverse()
    elif problem == "gap":
        rows["M212"][0]["fixes"][1]["flag"] = "GAP"
    elif problem == "band":
        hits["M212"][0]["product_name"] = hits["M212"][0]["product_name"].replace(
            "1SDH", "1SDV"
        )
    else:
        hits["M212"][1] = hits["M212"][0]
        rows["M212"][1] = rows["M212"][0]
    with pytest.raises(ValueError):
        compatibility.assess_compatibility(hits, rows)


def test_changed_configuration_requires_review(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(compatibility, "_MODEL", "")
    with pytest.raises(ValueError, match="detector configuration"):
        compatibility._contracts()
