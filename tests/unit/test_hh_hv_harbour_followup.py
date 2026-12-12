"""Synthetic retrospective checks without private A01 images or reviews."""

from __future__ import annotations

import copy
import hashlib
import json
from dataclasses import replace
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_harbour_followup as follow
from agents.hh_hv_persistence import CoastalPass

Row = dict[str, Any]
Inputs = tuple[CoastalPass, CoastalPass, dict[str, Row]]


def _peak(x: int, y: int, route: str = "harbour_review") -> Row:
    return {"route": route, "peak_pixel_xy": [x, y]}


@pytest.fixture
def inputs(monkeypatch: pytest.MonkeyPatch) -> Inputs:
    scene = {
        "split": "unassigned",
        "geographic_group": "site",
        "acquisition_group": "old",
        "acquisition_time": "2022-08-23T09:42:23Z",
        "relative_orbit_number": 11,
        "orbit_direction": "DESCENDING",
        "polarizations": ["hh", "hv"],
        "rois": [{"regime": "coastal", "geometry": [1, 2]}],
    }
    image = np.zeros((2, 512, 512), dtype="<f4")
    peaks = [
        _peak(36, 50, "withheld"),
        _peak(100, 100, "open_review"),
        _peak(160, 112),
        _peak(295, 480),
    ]
    original = CoastalPass("A01", scene, image, peaks)
    later = CoastalPass(
        "summer_2023",
        {**scene, "acquisition_group": "new", "acquisition_time": "2023-07-02T12:00Z"},
        image + 1,
        [_peak(107, 95, "withheld"), _peak(164, 107), _peak(299, 475)],
    )
    objects = [
        {
            "object_id": k,
            "center_xy": p["peak_pixel_xy"],
            "in_support": True,
            "classification": "Possible vessel" if i == 0 else "Fixed infrastructure",
        }
        for i, (k, p) in enumerate(zip(follow.CASES, peaks[1:], strict=True))
    ]
    body = json.dumps({"windows": [{"id": "A01", "objects": objects}]}).encode()
    monkeypatch.setattr(follow, "REVIEW_SHA256", hashlib.sha256(body).hexdigest())
    monkeypatch.setattr(follow, "read_metadata", lambda _: body)
    source = {"start_utc": scene["acquisition_time"], "acquisition_group": "old"}
    report = {
        "source_receipt": {"windows": {"A01": source}},
        "windows": {
            "A01": {"sigma0_sha256": hashlib.sha256(image.tobytes()).hexdigest()}
        },
    }
    frozen = {"A01": copy.deepcopy(peaks)}
    monkeypatch.setattr(follow.persistence, "_load", lambda *_: (report, frozen))
    registration = {
        "status": "aligned",
        "source": "A01",
        "date": "2022-08-23",
        "shift_xy": [-4, 5],
        "reverse_shift_xy": [4, -5],
    }
    return original, later, {later.key: {"registrations": [registration]}}


def test_shift_sign_full_radius_edge_and_redaction(inputs: Inputs) -> None:
    original, later, results = inputs
    before = copy.deepcopy((original.peaks, later.peaks, results))
    summary, private = follow.trace(original, [later], results)
    assert summary["totals"] == {"repeated_peak": 2, "incomplete_support": 1}
    assert summary["windows"][later.key]["by_class"]["Possible vessel"] == {
        "repeated_peak": 1
    }
    assert (
        not summary["identity_established"] and not summary["accuracy_truth_admitted"]
    )
    for token in (*follow.CASES, "peak_pixel", "original_xy", "index", "withheld"):
        assert token not in json.dumps(summary)
    first, second, third = private["windows"][later.key]
    assert first["original_index"] == 1 and first["route"] == "withheld"
    assert second["peak_pixel_xy"] == [164, 107]
    assert third["status"] == "incomplete_support"
    assert before == (original.peaks, later.peaks, results)


def test_competition_and_absence_are_separate(inputs: Inputs) -> None:
    original, later, results = inputs
    later.peaks[1] = _peak(103, 95, "likely_clutter")
    summary, _ = follow.trace(original, [later], results)
    assert summary["totals"] == {
        "ambiguous_match": 1,
        "no_repeat": 1,
        "incomplete_support": 1,
    }


def test_reverse_competitor_including_withheld_peak(inputs: Inputs) -> None:
    original, later, results = inputs
    anchors = follow._anchors(original)
    original.peaks.append(_peak(104, 100, "withheld"))
    registration = results[later.key]["registrations"][0]
    first = follow._checks(original, later, anchors, registration)[0]
    assert first["status"] == "ambiguous_match" and first["reverse_indices"] == [1, 4]


def test_incomplete_projected_support_is_not_a_miss(inputs: Inputs) -> None:
    original, later, results = inputs
    anchors = follow._anchors(original)
    original.peaks[1] = _peak(477, 100)
    registration = results[later.key]["registrations"][0]
    first = follow._checks(original, later, anchors, registration)[0]
    assert first["status"] == "incomplete_support"


def test_multiple_passes_compare_directly_to_original(inputs: Inputs) -> None:
    original, later, results = inputs
    second = replace(
        later,
        key="december_2023",
        scene={
            **later.scene,
            "acquisition_time": "2023-12-01T12:00Z",
            "acquisition_group": "third",
        },
    )
    results[second.key] = {
        "registrations": [
            {"source": later.key, "status": "aligned"},
            {"source": "A01", "date": "2022-08-23", "status": "unregistered"},
        ]
    }
    summary, _ = follow.trace(original, [second, later], results)
    assert list(summary["windows"]) == [later.key, second.key]
    assert summary["totals"]["unregistered"] == 3
    assert sum(summary["totals"].values()) == 6


@pytest.mark.parametrize("field", ["date", "shift_xy", "source"])
def test_bad_registration_fails(inputs: Inputs, field: str) -> None:
    original, later, results = inputs
    results[later.key]["registrations"][0][field] = (
        [4, 5] if field == "shift_xy" else "other"
    )
    with pytest.raises(ValueError):
        follow.trace(original, [later], results)


def test_changed_source_or_review_rejected(
    inputs: Inputs, monkeypatch: pytest.MonkeyPatch
) -> None:
    original, later, results = inputs
    with pytest.raises(ValueError, match="frozen"):
        follow.trace(replace(original, image=original.image + 1), [later], results)
    with pytest.raises(ValueError, match="frozen"):
        follow.trace(replace(original, peaks=original.peaks[1:]), [later], results)
    monkeypatch.setattr(follow, "read_metadata", lambda _: b"{}")
    with pytest.raises(ValueError, match="blind"):
        follow.trace(original, [later], results)


def test_wrong_view_or_duplicate_date_rejected(inputs: Inputs) -> None:
    original, later, results = inputs
    with pytest.raises(ValueError, match="distinct"):
        follow.trace(original, [later, later], results)
    later.scene["relative_orbit_number"] += 1
    with pytest.raises(ValueError, match="same view"):
        follow.trace(original, [later], results)
