"""Synthetic controls for a location-blind, local dual-amplitude screen."""

import json

import numpy as np
import pytest

from agents.independent_radar import analyze


def _panel(level: int = 10) -> list[list[int]]:
    return [[level] * 80 for _ in range(64)]


def _spot(panel: list[list[int]], x: int, y: int) -> None:
    for row in panel[y : y + 2]:
        for col in (x, x + 1):
            row[col] *= 8


def test_per_band_and_paired_centers() -> None:
    a, b = _panel(), _panel(90)
    _spot(a, 12, 17)
    _spot(b, 14, 18)
    _spot(a, 62, 40)
    result = analyze(a, b)
    assert result["status"] == "ok"
    assert (result["vv_count"], result["vh_count"]) == (2, 1)
    (peak,) = result["peaks"]
    assert (peak["x"], peak["y"]) == (13.5, 18.0)
    assert peak["separation_px"] == pytest.approx(5**0.5)
    assert not peak["ambiguous"]
    assert result["vv"][peak["vv_index"]]["peak_multiple"] == 8
    assert result["vh"][peak["vh_index"]]["core_pixels"] == 4
    json.dumps(result, allow_nan=False)


def test_all_competitors_in_distinct_backgrounds() -> None:
    a = [[12 if x < 40 else 140 for x in range(80)] for _ in range(64)]
    b = _panel(25)
    for image in a, b:
        for x, y in [(10, 11), (65, 28), (17, 52)]:
            _spot(image, x, y)
    result = analyze(a, b)
    assert result["status"] == "ok"
    assert {(p["x"], p["y"]) for p in result["peaks"]} == {
        (10.5, 11.5),
        (65.5, 28.5),
        (17.5, 52.5),
    }


def test_pairing_tolerance_and_alternatives() -> None:
    a, b = _panel(), _panel()
    _spot(a, 20, 20)
    _spot(b, 17, 20)
    _spot(b, 23, 20)
    _spot(a, 60, 40)
    _spot(b, 63, 41)
    result = analyze(a, b)
    assert (result["vv_count"], result["vh_count"]) == (2, 3)
    assert len(result["peaks"]) == 2
    assert all(p["ambiguous"] and p["separation_px"] == 3 for p in result["peaks"])


def test_single_band_support_never_suffices() -> None:
    a, b = _panel(), _panel()
    _spot(a, 17, 15)
    assert analyze(a, b)["peaks"] == []
    _spot(b, 40, 30)
    assert analyze(b, a)["peaks"] == []


def test_impulses_and_thin_sidelobes() -> None:
    a = _panel()
    a[10][12] = 30000
    a[22][13:24] = [90] * 11
    for i in range(15):
        a[34 + i][10 + i] = 700
    _spot(a, 62, 41)
    result = analyze(a, a)
    assert result["vv_count"] == result["vh_count"] == 1
    (peak,) = result["peaks"]
    assert (peak["x"], peak["y"]) == (62.5, 41.5)


def test_extended_and_clipped_structures() -> None:
    a = _panel()
    a[24][12:49] = [150] * 37
    a[25][12:49] = [150] * 37
    _spot(a, 78, 30)
    result = analyze(a, a)
    assert result["peaks"] == []
    assert result["vv_extended_count"] == 2


def test_distributed_texture() -> None:
    # Bright distributed samples occupy half the local reference in both bands.
    values = np.indices((64, 80)).sum(axis=0) % 2
    a = (10 + 190 * values).tolist()
    result = analyze(a, a)
    assert result["status"] == "ok" and result["peaks"] == []


@pytest.mark.parametrize("invalid", [0, 65535])
def test_missing_support_abstains(invalid: int) -> None:
    a, b = _panel(), _panel(invalid)
    result = analyze(a, b)
    assert result["status"] == "insufficient_support" and not result["peaks"]
    b = _panel()
    for row in b[:11]:
        row[:11] = [invalid] * 11
    result = analyze(a, b)
    assert result["reason"] == "incomplete_local_reference"
    assert result["status"] == "insufficient_support" and not result["peaks"]


def test_invalid_inputs() -> None:
    assert analyze([[1]], [[2]])["status"] == "insufficient_support"
    for other in (_panel(-1), _panel(65536), _panel()[:-1], [[1, 2], [3]]):
        with pytest.raises(ValueError):
            analyze(_panel(), other)
