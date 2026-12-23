"""Synthetic truth and public-only eligibility checks. No private imagery."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import pytest

from agents import hh_hv_metrics as metrics

Row = dict[str, Any]


def test_public_abstention_replays() -> None:
    report = metrics.assess()
    assert report["status"] == "independent_review_required"
    assert report["validation_windows"] == 8
    assert report["validation_acquisitions"] == 4
    assert report["raw_candidates"] == 1581
    assert report["independently_reviewed_windows"] == 0
    assert report["paired"] is report["strata"] is None
    assert report["promotion_eligible"] is False
    path = metrics.EVIDENCE / "hh_hv_metrics_20261212.json"
    assert metrics.main(["--verify", str(path)]) == 0


def test_maximum_cardinality_before_distance() -> None:
    # Greedy nearest-first would leave the second vessel unmatched.
    points = [(40, 40), (30, 40)]
    truth = [(40, 40), (50, 40)]
    result = metrics._match(points, truth)
    assert result == {"tp": 2, "fn": 0, "fp": 0, "contested_candidates": 2}
    assert result == metrics._match(points[::-1], truth[::-1])
    assert metrics._match([(40, 51)], [(40, 40)])["tp"] == 0
    assert metrics._match([(46, 48)], [(40, 40)])["tp"] == 1


def test_one_label_cannot_explain_duplicate_returns() -> None:
    pairs = metrics._match([(130, 200), (129, 200)], [(130, 200)])
    assert pairs == {"tp": 1, "fp": 1, "fn": 0, "contested_candidates": 2}
    assert metrics._summary([pairs])["precision"] == 0.5


def test_empty_denominators_and_pooling() -> None:
    empty = metrics._summary([metrics._match([], [])])
    assert empty["precision"] is empty["recall"] is None
    assert empty["precision_ci95_conditional"] is None
    vessel = [(72, 70)]
    missed = metrics._match([], vessel)
    false_alarm = metrics._match(vessel, [])
    assert metrics._summary([missed])["precision"] is None
    assert metrics._summary([missed])["recall"] == 0
    assert metrics._summary([false_alarm])["precision"] == 0
    assert metrics._summary([false_alarm])["recall"] is None
    pooled = metrics._summary([missed, false_alarm, metrics._match(vessel, vessel)])
    assert pooled["precision"] == pooled["recall"] == 0.5
    assert 0 < pooled["recall_ci95_conditional"][0] < 0.5


@pytest.fixture
def review() -> Row:
    result = metrics.review_template()
    result.update(
        reviewer="Second",
        annotator="First",
        qualifications="synthetic fixture",
        independent_review=True,
        blind_to_predictions=True,
        accuracy_truth_admitted=True,
        source="fixture",
        licence="fixture",
    )
    for w in result["windows"]:
        w.update(annotation_complete=True, unresolved_count=0, verified_empty=True)
    result["windows"][0].update(vessels=[[30, 481]], verified_empty=False)
    return result


def test_template_excludes_scores_and_training(tmp_path: Path) -> None:
    path = tmp_path / "blind.json"
    assert metrics.main(["--template", str(path)]) == 0
    template = json.loads(path.read_bytes())
    assert len(template["windows"]) == 8
    assert all(
        w["split"] == "validation" and w["vessels"] == [] and "candidates" not in w
        for w in template["windows"]
    )
    with pytest.raises(ValueError):
        metrics._truth(template, template)


@pytest.mark.parametrize(
    ("k", "value"),
    [
        ("source_kind", "AIS"),
        ("source", " "),
        ("reviewer", " first "),
        ("blind_to_predictions", False),
        ("accuracy_truth_admitted", False),
        ("independent_review", 1),
        ("collection_seal_sha256", "tamper"),
    ],
)
def test_reject_nonindependent_review(review: Row, k: str, value: Any) -> None:
    review[k] = value
    with pytest.raises(ValueError):
        metrics._truth(review, metrics.review_template())


@pytest.mark.parametrize(
    ("k", "value"),
    [
        ("split", "test"),
        ("split", "train"),
        ("source_chip_sha256", "changed"),
        ("product_id", "different"),
        ("acquisition_time", "different"),
        ("support_xyxy", [0, 0, 512, 512]),
        ("annotation_complete", False),
        ("unresolved_count", 1),
        ("unresolved_count", False),
        ("vessels", [[30, 481], [30, 481]]),
        ("vessels", [[30, 482]]),
        ("vessels", [[29, 470]]),
        ("vessels", [[30.1, 80]]),
        ("vessels", []),
        ("verified_empty", True),
    ],
)
def test_reject_unscorable_window(review: Row, k: str, value: Any) -> None:
    review["windows"][0][k] = value
    with pytest.raises(ValueError):
        metrics._truth(review, metrics.review_template())


def test_require_complete_validation_cohort(review: Row) -> None:
    labels = metrics._truth(review, metrics.review_template())
    assert len(labels) == 8 and sum(map(len, labels.values())) == 1
    review["windows"].pop()
    with pytest.raises(ValueError, match="all validation"):
        metrics._truth(review, metrics.review_template())
    review["windows"].append(review["windows"][0])
    with pytest.raises(ValueError, match="Duplicate"):
        metrics._truth(review, metrics.review_template())


def test_pin_input_and_reject_edited_public_report(tmp_path: Path, review: Row) -> None:
    path = tmp_path / "review.json"
    path.write_text(json.dumps(review), encoding="utf-8")
    with pytest.raises(ValueError, match="together"):
        metrics.assess(path)
    with pytest.raises(ValueError, match="review digest"):
        metrics.assess(path, "0" * 64)
    assert metrics.main(["--verify", str(path)]) == 1


def test_paired_denominator_and_arm_integrity(
    review: Row, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Test-only documents. Do not fabricate observations for the real inventory.
    path = tmp_path / "fixture.json"
    path.write_text(json.dumps(review), encoding="utf-8")
    sha = hashlib.sha256(path.read_bytes()).hexdigest()
    collection, reservation, hashes = metrics._release()
    groups = {s["product_id"]: s["acquisition_group"] for s in reservation["scenes"]}
    before = []
    for area in collection["areas"]:
        key = area["id"]
        before.append(
            {
                "id": key,
                "sigma0_sha256": hashes[key],
                "split": area["split"],
                "window": area["window"],
                "acquisition_group": groups[area["product_id"]],
                "regime": "coastal",
                "support": {"evaluated_pixels": 452**2, "candidate_count": 1},
                "candidates": [{"component": 1, "peak_pixel_xy": [30, 480]}],
            }
        )
    after = deepcopy(before)
    for item in after:
        item["candidates"][0]["shoreline"] = {"keep": False}
    monkeypatch.setattr(
        metrics,
        "_private",
        lambda name, _: before if name == "hh_development" else after,
    )
    dev = {"by_split": {"validation": {"candidate_count": 8}}}
    shore = {"by_split": {"validation": {"kept": 0}}}
    labels = metrics._truth(json.loads(path.read_bytes()), metrics.review_template())
    result = metrics._evaluate(dev, shore, labels)
    paired = result["paired"]
    assert paired["raw"]["precision"] == 1 / 8
    assert paired["raw"]["recall"] == 1
    assert paired["filtered"]["precision"] is None
    assert paired["filtered"]["recall"] == 0
    assert paired["net_added_misses"] == 1
    assert len(result["strata"]["epoch"]) == 2
    assert len(result["strata"]["geographic_group"]) == 2
    with pytest.raises(ValueError, match="Validation counts"):
        metrics.assess(path, sha)
    target = next(w for w in after if w["split"] == "validation")
    target["candidates"][0]["peak_pixel_xy"] = [31, 480]
    with pytest.raises(ValueError, match="identical peaks"):
        metrics._evaluate(dev, shore, labels)
