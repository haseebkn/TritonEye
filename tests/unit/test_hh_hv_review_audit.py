"""Synthetic checks for the provisional review. No private data required."""

import json
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_metrics as metrics
from agents import hh_hv_review_audit as audit

Row = dict[str, Any]


def test_assignment_radius_preserves_primary_policy() -> None:
    assert metrics._assignment([(30, 30)], [(36, 38)])[0] == {0: 0}
    assert metrics._assignment([(30, 30)], [(36, 38)], 3)[0] == {}
    assert metrics._assignment([(40, 40), (30, 40)], [(40, 40), (50, 40)])[0] == {
        0: 1,
        1: 0,
    }
    with pytest.raises(ValueError):
        metrics._assignment([], [], -1)


def test_assignment_uses_every_class_and_excludes_outer_border() -> None:
    def obj(x: int, role: str) -> Row:
        return dict(
            object_id=str(x),
            image_id="study",
            xy=[x, 50],
            bbox=[x, 50, x + 1, 51],
            final_class=role,
            confidence="low",
            in_support=str(x >= 30),
            alternative_explanations="unknown",
            priority="high",
        )

    def peak(x: int, keep: bool) -> Row:
        return dict(
            peak_pixel_xy=[x, 50],
            shoreline=dict(keep=keep, reason="open_water" if keep else "physical_land"),
        )

    rows = [obj(29, "Uncertain"), obj(34, "Coastal clutter"), obj(40, "Uncertain")]
    totals, cases = audit._window(
        rows, [peak(31, True), peak(40, False)], rows, "2026-07-01"
    )
    assert totals["raw"] == {"Uncertain": 1, "Coastal clutter": 1, "unpaired": 0}
    assert totals["filtered"] == {"Coastal clutter": 1, "unpaired": 0}
    assert len(cases) == 2 and cases[1]["filtered"] is None
    assert cases[1]["raw"]["distance_px"] == 0
    assert cases[1]["raw_neighbors"] == 2


def test_peak_and_box_validation() -> None:
    image = np.zeros((2, 512, 512), dtype=np.float32)
    image[:, 50, 51] = [10, 7]
    r: Row = dict(
        x="50",
        y="50",
        bbox_x0="50",
        bbox_y0="50",
        bbox_x1="51",
        bbox_y1="51",
        in_support="True",
        hh_peak_db="10",
        hv_peak_db="7",
        final_class="Possible vessel",
    )
    audit._pixels(r, image)
    assert r["bbox"] == [50, 50, 52, 52]
    assert audit._contrast(r, image)["HH"]["contrast_db"] == 10
    for change in (
        {"in_support": "False"},
        {"hv_peak_db": "6"},
        {"x": "51", "bbox_x1": "50"},
    ):
        with pytest.raises(ValueError):
            audit._pixels({**r, **change}, image)


def test_ai_review_cannot_claim_ground_truth() -> None:
    template = metrics.review_template()
    template["blind_to_predictions"] = True
    for w in template["windows"]:
        w["unresolved_count"] = 0
        w["claude_provisional"] = {
            "counts_in_support_by_class": {},
            "uncertain_in_support": [],
        }
    audit._verify_review(template, [], [])
    for k in ("accuracy_truth_admitted", "independent_review"):
        with pytest.raises(ValueError):
            audit._verify_review({**template, k: True}, [], [])
    with pytest.raises(ValueError):
        metrics._truth(template, metrics.review_template())


def test_buoy_distance_uses_west_longitude() -> None:
    assert (
        audit._buoys(-(55 + 41 / 60 + 4.5 / 3600), 52 + 21 / 60 + 55 / 3600)["NF3"] == 0
    )
    assert audit._buoys(-55.6972766, 52.3603137)["NF1"] == pytest.approx(11.4, abs=0.1)


def test_public_aggregate_has_no_truth_or_locations() -> None:
    evidence = metrics.EVIDENCE / "hh_hv_review_audit_20261212.json"
    info = json.loads(evidence.read_bytes())
    assert info["precision"] is info["recall"] is None
    assert info["accuracy_truth_admitted"] is info["promotion_eligible"] is False
    assert info["source_sha256"] == audit.FILES
    assert info["windows"] == 8
    assert sum(info["review_in_support"].values()) == 545
    groups = info["paired_by_review_class"]
    assert sum(groups["raw"].values()) == 1581
    assert sum(groups["filtered"].values()) == 91
    assert groups["filtered"]["unpaired"] == 11
    assert groups["raw"]["Probable vessel"] == 2
    assert groups["filtered"].get("Probable vessel", 0) == 0
    assert groups["filtered"]["Possible vessel"] == 3
    assert "object_id" not in json.dumps(info)
