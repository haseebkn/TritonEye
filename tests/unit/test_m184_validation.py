"""Synthetic gate tests plus public receipts, with no private observations required."""

import json
from typing import Any

import pytest

from agents import m184_validation as m
from agents import navigation_intake as intake
from agents.artifacts import REPO_ROOT, digest

WINDOW = [125, 300, 512, 512]
Row = dict[str, Any]


def protocol(shift: float = 0.0) -> Row:
    return {
        "timing": {"pixel": 381, "line": 556},
        "prediction": {
            "primary_half_window_s": 5,
            "models": [{"velocity_half_window_s": 5, "shift_rows": shift}],
        },
        "primary_radius_m": 100,
        "sensitivity_radii_m": [50, 150, 250],
    }


def peak(x: int = 256, y: int = 256, keep: bool = True) -> Row:
    return {"peak_pixel_xy": [x, y], "shoreline": {"keep": keep}}


def test_exact_inclusive_and_sensitivity() -> None:
    r = m.evaluate(protocol(), WINDOW, [peak(266), peak(271), peak(281)])
    assert r["open_water_peaks_by_radius_m"] == {"50": 0, "100": 1, "150": 2, "250": 3}
    assert r["unique_peak_offset"]["compensated_m"] == 100


def test_gate_does_not_use_display_rounding() -> None:
    r = m.evaluate(protocol(-0.0009), WINDOW, [peak(y=266)])
    assert r["nearest_open_water_m"] == 100
    assert r["decision"] == "no_peak_in_gate"


def test_shift_sign_and_offsets() -> None:
    r = m.evaluate(protocol(-12), WINDOW, [peak(y=244)])
    assert r["unique_peak_offset"]["uncorrected_m"] == 120
    assert r["unique_peak_offset"]["compensated_m"] == 0


def test_competitors_abstain_even_when_one_is_closer() -> None:
    r = m.evaluate(protocol(), WINDOW, [peak(), peak(260)])
    assert r["decision"] == "ambiguous"
    assert r["unique_peak_offset"] is None


@pytest.mark.parametrize("rows", [[], [peak(keep=False)]])
def test_missing_and_excluded_are_unscored(rows: list[Row]) -> None:
    r = m.evaluate(protocol(), WINDOW, rows)
    assert r["decision"] == "no_peak_in_gate"
    assert r["nearest_open_water_m"] is None
    assert r["excluded_inside_primary"] == len(rows)


@pytest.mark.parametrize("shift", [float("nan"), 230, -210])
def test_uncovered_prediction_refused(shift: float) -> None:
    with pytest.raises(ValueError, match="support"):
        m.evaluate(protocol(shift), WINDOW, [])


@pytest.mark.parametrize("x", [29, 482, True])
def test_bad_peak_refused(x: int) -> None:
    with pytest.raises(ValueError, match="peak"):
        m.evaluate(protocol(), WINDOW, [peak(x)])


def test_no_implicit_boolean() -> None:
    bad = peak()
    bad["shoreline"]["keep"] = "false"
    with pytest.raises(ValueError, match="shoreline"):
        m.evaluate(protocol(), WINDOW, [bad])


def test_forecast_must_equal_precomputed_evidence(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(m.m184_motion, "preflight", lambda: ({}, {}))
    with pytest.raises(ValueError, match="Changed"):
        m.plan()


def test_no_decode_during_acquisition(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(intake, "_manifest", lambda site: ("M184/", {}))
    monkeypatch.setattr(intake, "audit", lambda site: {"missing": []})
    monkeypatch.setattr(
        intake, "process", lambda site: pytest.fail("decoded before prediction")
    )
    assert intake.main(["--site", "M184", "--download", "--stage-only"]) == 0
    with pytest.raises(SystemExit):
        intake.main(["--site", "M184", "--stage-only"])


def test_public_results_are_one_check_and_two_verified_intakes() -> None:
    folder = REPO_ROOT / "docs/evidence"

    def result(key: str) -> Row:
        value: Row = json.loads((folder / f"{key}_20261212.json").read_bytes())
        return value

    hh = result("navigation_intake_m184")
    vv = result("navigation_intake_central")
    case = result("m184_validation")
    assert (
        digest(case)
        == "56c50d255b85bae82cf0ce61e1935e01d609653c3a1b404bc66347c5b3f0ffac"
    )
    assert case["intake"] == digest(hh) == m.SOURCE
    assert (
        digest(vv) == "c75cf088e5be8da36f36e4832c89613fd66203968369e46fcd946e370996a3ec"
    )
    assert case["protocol_sha256"] == m.PLAN
    assert case["comparison"]["decision"] == "unique_peak_in_gate"
    assert case["precision"] is case["recall"] is None
    assert case["operational_alerts"] == case["labels_admitted"] == 0
    for pub, bands in [(hh, ["HH", "HV"]), (vv, ["VV", "VH"])]:
        assert pub["bands"] == bands and pub["verified_objects"] == 6
        assert pub["shape"] == [2, 512, 512]
        assert pub["guard"]["storage_to_protected_m_floor"] > 10000
        assert not pub["training_approved"] and not pub["split_assigned"]
        for band in bands:
            stats = pub["calibration"][band]
            assert stats["valid_pixels"] == 512**2 and stats["max_difference_db"] < 1e-4
