"""Synthetic tests only. No held-out imagery required."""

import json
from copy import deepcopy
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase6 as p
from agents.public_tracks import Fix

Row = dict[str, Any]


def rows() -> list[Row]:
    return [
        dict(
            reservation="validation",
            group=str(i),
            date="2024-06-12",
            site="west",
            sha256=str(i) * 64,
            reason=None,
            bands=["VV", "VH"],
            source_selection="survey",
        )
        for i in range(3)
    ]


@pytest.mark.parametrize(
    "field,value",
    [
        ("reservation", "test"),
        ("bands", ["HH", "HV"]),
        ("date", "2023-06-12"),
        ("reason", "incomplete_pixels"),
        ("site", "east"),
        ("group", "1"),
        ("sha256", "1" * 64),
    ],
)
def test_invalid_cohort(field: str, value: object) -> None:
    data = rows()
    data[0][field] = value
    with pytest.raises(ValueError):
        p.select(data)


def test_selection_uses_validation_only() -> None:
    assert p.select(
        rows()[::-1] + [{"reservation": "test"}, {"reservation": "train"}]
    ) == p.select(rows())


def test_contrast_and_support() -> None:
    a = np.full((2, 512, 512), -20, dtype="<f4")
    a[0, 100:106, 100:106] = 3
    a[:, 300, 300] = 3
    a[:, 12:19, 12:19] = 5
    assert p.scoring.detect(a) == []
    a[1, 100:106, 100:106] = 3
    a[:, 104, 101] = 6
    assert p.scoring.detect(a) == [(101, 104)]
    a[0, 0, 0] = -60
    with pytest.raises(ValueError):
        p.scoring.detect(a)


def test_track_gaps_and_proximity() -> None:
    t = datetime(2024, 6, 12, tzinfo=UTC)
    interval = t, t + timedelta(seconds=1)
    hit = {"lon": 0, "lat": 0}
    sample = {t: Fix(t, 0, 0)}
    assert p.screen(sample, interval, hit) == "navigation_gap"
    sample[interval[1]] = Fix(interval[1], 0, 1)
    assert p.screen(sample, interval, hit) == "within_15km_review_only"
    sample[t] = Fix(t, 0, 1)
    assert p.screen(sample, interval, hit) == "outside_15km"


def fixture() -> tuple[Row, Row, dict[str, list[Any]]]:
    details = {
        k: {"window": w, "candidate": {"start_utc": "2024-06-12T12:00:00Z"}}
        for k, w in p.select(rows()).items()
    }
    template = p.template(details)
    truth = deepcopy(template)
    truth.update(
        annotator="a",
        reviewer="b",
        source="synthetic",
        licence="fixture",
        qualifications="test",
        independent_review=True,
        blind_to_predictions=True,
        accuracy_truth_admitted=True,
    )
    for w in truth["windows"]:
        w.update(annotation_complete=True, verified_empty=True, unresolved_count=0)
    return template, truth, {k: [] for k in details}


def test_metrics_and_one_to_one() -> None:
    template, truth, pred = fixture()
    pred["A01"] = [(100, 100), (110, 100), (200, 100)]
    truth["windows"][0].update(
        verified_empty=False, vessels=[[100, 100], [200, 110], [300, 300]]
    )
    result = p.scoring.score(pred, truth, template)
    assert (result["tp"], result["fp"], result["fn"]) == (2, 1, 1)
    assert result["f1"] == result["precision"] == result["recall"] == 2 / 3
    assert result["false_alarms_per_km2"] == pytest.approx(1 / (3 * 4.52**2))
    for k in ("precision", "recall", "f1", "false_alarms_per_km2"):
        lo, hi = result[k + "_ci95_conditional"]
        assert lo < result[k] < hi


def test_no_denominators() -> None:
    template, truth, pred = fixture()
    result = p.scoring.score(pred, truth, template)
    assert result["precision"] is result["recall"] is result["f1"] is None
    assert result["false_alarms_per_km2_ci95_conditional"][1] > 0
    truth["windows"][0].update(verified_empty=False, vessels=[[100, 100]])
    result = p.scoring.score(pred, truth, template)
    assert result["precision"] is None and result["recall"] == result["f1"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        {"unresolved_count": 1},
        {"annotation_complete": False},
        {"verified_empty": None},
        {"split": "test"},
        {"vessels": [[20, 20]], "verified_empty": False},
    ],
)
def test_ineligible_reference(bad: Row) -> None:
    template, truth, pred = fixture()
    truth["windows"][0].update(bad)
    with pytest.raises(ValueError):
        p.scoring.score(pred, truth, template)


def test_self_attestation_is_insufficient(tmp_path: Path) -> None:
    template, truth, pred = fixture()
    path = tmp_path / "claim.json"
    path.write_bytes(p._json(truth))
    assert p.assess(pred, template, None)["metrics"] is None
    with pytest.raises(ValueError, match="admission"):
        p.assess(pred, template, path)


def test_provisional_counts_keep_borders_and_uncertainty_separate() -> None:
    def obj(label: str, x: int, inside: bool = True) -> Row:
        return dict(classification=label, center_xy=[x, 100], in_support=inside)

    review = {
        "A01": dict(
            review_sha256="a" * 64,
            coverage="full",
            verified_empty=None,
            objects=[
                obj("Possible vessel", 29, False),
                obj("Probable vessel", 30),
                obj("Possible vessel", 31),
                obj("Uncertain", 200),
                obj("Speckle or imaging artifact", 400),
            ],
        )
    }
    report = p.compare(review, {"A01": [(30, 100), (200, 100), (400, 100)]})
    assert (report["objects"], report["objects_in_support"]) == (5, 4)
    assert report["classes"]["Possible vessel"] == {"all": 2, "in_support": 1}
    assert report["classes"]["Uncertain"]["in_support"] == 1
    assert report["agreement_only"] == dict(
        full=1, empty_status_unknown=1, provisional_centres=2, paired_centres=1
    )
    assert not report["independent_review"] and not report["accuracy_truth_admitted"]
    with pytest.raises(ValueError, match="windows differ"):
        p.compare(review, {"A01": [], "A02": []})


def test_no_mixed_truth_and_review(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        p.run(review=tmp_path, truth=tmp_path)
    with pytest.raises(ValueError):
        p.run(folder=tmp_path, verify=tmp_path)


def test_blind_roundtrip_and_tamper(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "pack"
    images = {
        k: np.full((2, 512, 512), -20 + i, dtype="<f4")
        for i, k in enumerate(p.select(rows()))
    }
    details = {}
    for k, w in p.select(rows()).items():
        buf = p.io.BytesIO()
        np.save(buf, images[k], allow_pickle=False)
        w["sha256"] = p.hashlib.sha256(buf.getvalue()).hexdigest()
        details[k] = {"window": w, "candidate": {"start_utc": "2024-06-12T12:00:00Z"}}
    monkeypatch.setattr(p, "inputs", lambda: (images, details))
    monkeypatch.setattr(p, "OUTPUT", tmp_path / "local")
    monkeypatch.setattr(p.p5, "EVIDENCE", tmp_path)
    monkeypatch.setattr(
        p,
        "crosscheck",
        lambda _: {
            "windows": {
                k: dict(
                    merian="navigation_gap",
                    amundsen="navigation_gap",
                    optical_items=0,
                    ais_file=False,
                )
                for k in details
            }
        },
    )
    report = p.run(folder=folder)
    assert p.run(verify=tmp_path / "phase6_validation.json") == report
    manifest = json.loads((folder / "manifest.json").read_bytes())
    assert manifest["bands"] == ["VV", "VH"]
    assert len(list(folder.iterdir())) == 8
    assert "HH" not in (folder / "REVIEW.md").read_text()
    review = dict(
        schema="blind_sar_review.v1",
        manifest_sha256=report["manifest_sha256"],
        method="test",
        blind_to_predictions=True,
        accuracy_truth_admitted=False,
        independent_review=False,
        windows=[
            dict(
                id=k,
                source_sha256=w["window"]["sha256"],
                verified_empty=None,
                coverage="full",
                limitations="",
                objects=[],
            )
            for k, w in details.items()
        ],
    )
    (folder / "review.json").write_bytes(p._json(review))
    result = p.run(review=folder)
    assert (
        result["metrics"] is None
        and result["provisional"]["agreement_only"]["full"] == 3
    )
    assert result["provisional"]["agreement_only"]["empty_status_unknown"] == 3
    receipt = tmp_path / "review_receipt.json"
    receipt.write_bytes(p._json(result))
    assert p.run(review=folder, verify=receipt) == result
    # Identical object counts do not excuse a change to the review bytes.
    (folder / "review.json").write_bytes(p._json({**review, "method": "changed"}))
    with pytest.raises(ValueError, match="replay mismatch"):
        p.run(review=folder, verify=receipt)
    (folder / "review.json").write_bytes(p._json(review))
    with pytest.raises(ValueError):
        p.blind.load_review(folder, report["manifest_sha256"])
    (folder / "A02.png").write_bytes(b"modified")
    with pytest.raises(ValueError, match="Modified"):
        p.run(review=folder)
