"""Provisional review comparisons with synthetic cases only."""

import json
from typing import Any

import pytest

from agents import hh_hv_trial_comparison as trial

Row = dict[str, Any]


def _peak(
    x: int, route: str = "open_review", origin: str = "baseline", keep: bool = True
) -> Row:
    return dict(
        peak_pixel_xy=[x, 100],
        route=route,
        origin=origin,
        shoreline={"keep": keep},
        aid={"id": None},
        clutter={"reason": "test"},
    )


def _obj(x: int, label: str = "Possible vessel") -> Row:
    return dict(
        object_id=f"case-{x}",
        center_xy=[x, 100],
        classification=label,
        confidence="low",
        in_support=30 <= x < 482,
        evidence="test",
        alternative="buoy",
    )


def _review(*objects: Row, key: str = "A01", coverage: str = "full") -> Row:
    return {
        "objects": list(objects),
        "id": key,
        "coverage": coverage,
        "provisional": True,
        "independent_review": False,
        "accuracy_truth_admitted": False,
        "blind_to_predictions": True,
        "verified_empty": None,
        "manifest_sha256": "a" * 64,
        "review_sha256": "b" * 64,
    }


def test_four_arms_and_two_radii() -> None:
    review = {
        "A01": _review(
            _obj(50, "Probable vessel"),
            _obj(80),
            _obj(150, "Uncertain"),
            _obj(220, "Coastal clutter"),
            _obj(29),
        )
    }
    windows = {
        "A01": [
            _peak(51, "harbour_review", keep=False),
            _peak(90, "open_priority", "adaptive"),
            _peak(150, "navigation_aid"),
            _peak(218, "withheld", keep=False),
            _peak(300),
        ]
    }
    result = trial.compare(windows, review)
    summary = result["summary"]
    assert summary["review_outside_support"] == 1
    assert "case-" not in json.dumps(summary)
    assert "precision" not in summary and "recall" not in summary
    assert not summary["accuracy_truth_admitted"]
    ten = summary["by_radius"]["10"]
    three = summary["by_radius"]["3"]
    assert [ten[k]["candidates"] for k in trial.ARMS] == [4, 2, 5, 3]
    assert [ten[k]["paired"] for k in trial.ARMS] == [3, 1, 4, 2]
    assert [three[k]["paired"] for k in trial.ARMS] == [3, 1, 3, 1]
    assert ten["shortlist"]["unpaired_by_class"] == {
        "Uncertain": 1,
        "Coastal clutter": 1,
    }
    assert ten["shortlist"]["paired_by_route"] == {
        "harbour_review": 1,
        "open_priority": 1,
    }
    assert ten["shortlist"]["unpaired_by_route"] == {"open_review": 1}
    changes = [r["by_radius"]["10"]["change"] for r in result["cases"]]
    assert changes == ["new_pair", "new_pair", "lost_pair"]
    assert result["cases"][1]["by_radius"]["3"]["change"] == "unpaired_both"


def test_new_assignment_competes_with_all_classes() -> None:
    # A single peak closer to clutter cannot also explain a possible vessel.
    row = _review(_obj(39), _obj(35, "Coastal clutter"))
    result = trial.compare({"A01": [_peak(36)]}, {"A01": row})
    assert result["cases"][0]["by_radius"]["10"]["shortlist"] is None
    result = trial.compare(
        {"A01": [_peak(36), _peak(42, origin="adaptive")]}, {"A01": row}
    )
    detail = result["cases"][0]["by_radius"]["10"]
    assert detail["shortlist"]["origin"] == "adaptive"
    assert detail["shortlist"]["distance_px"] == 3


def test_radius_and_peak_reassignment() -> None:
    row = _review(_obj(100))
    peaks = [
        _peak(90, "likely_clutter"),
        _peak(100, "harbour_review", "adaptive", False),
    ]
    detail = trial.compare({"A01": peaks}, {"A01": row})["cases"][0]["by_radius"]
    assert detail["10"]["change"] == "reassigned"
    assert detail["10"]["shift_px"] == 10
    assert detail["3"]["change"] == "new_pair"


def test_windows_never_cross_and_incomplete_windows_do_not_count() -> None:
    review = {
        "A01": _review(_obj(100)),
        "A02": _review(key="A02"),
        "A03": _review(_obj(120), key="A03", coverage="partial"),
        "A04": _review(key="A04", coverage="unreadable"),
    }
    windows = {"A01": [], "A02": [_peak(100)], "A03": [_peak(120)], "A04": [_peak(180)]}
    summary = trial.compare(windows, review)["summary"]
    assert summary["excluded_candidates"] == 2
    assert summary["review_in_support"] == {"Possible vessel": 1}
    assert summary["by_radius"]["10"]["union"]["paired"] == 0
    assert summary["by_radius"]["10"]["union"]["unpaired"] == 1
    with pytest.raises(ValueError, match="entire"):
        trial.compare({"A01": []}, review)
    review["A02"]["review_sha256"] = "c" * 64
    with pytest.raises(ValueError, match="Mixed"):
        trial.compare(windows, review)


@pytest.mark.parametrize(
    "key", ["accuracy_truth_admitted", "independent_review", "verified_empty"]
)
def test_refuse_upgraded_or_empty_claim(key: str) -> None:
    row = _review()
    row[key] = True
    with pytest.raises(ValueError):
        trial.compare({"A01": []}, {"A01": row})


def test_default_review_verified_before_matching(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    verified = []
    review = {"windows": [{"id": "original"}]}
    rows = [
        dict(
            x="100",
            y="100",
            in_support="True",
            object_id="first",
            image_id="original",
            final_class="Uncertain",
            confidence="low",
        )
    ]
    monkeypatch.setattr(trial.audit, "_read", lambda: (review, rows, []))
    monkeypatch.setattr(
        trial.audit, "_verify_review", lambda *args: verified.append(args)
    )
    result = trial.compare({"original": [_peak(100)]})
    assert verified == [(review, rows, [])]
    assert result["cases"][0]["by_radius"]["10"]["change"] == "same_peak"
