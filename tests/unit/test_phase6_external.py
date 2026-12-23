"""Controlled external-grid regressions. No real imagery or held-out data."""

import numpy as np
import pytest

from agents import phase6_external as e


def test_publisher_integrity_and_layout() -> None:
    with pytest.raises(ValueError, match="checksum"):
        e.checked(b"changed", e.HASHES[0])
    with pytest.raises(ValueError, match="layout"):
        e.decode({}, b"broken")
    assert len(set(e.HASHES)) == 14
    assert e.utm(-81, 30, 17) == pytest.approx((500000, 3318785.353), abs=0.01)
    with pytest.raises(ValueError):
        e.utm(-81, 30, 16)


def test_support_and_frozen_grid() -> None:
    a = np.full((2, 264, 264), -20.0)
    with pytest.raises(ValueError):
        e.scoring.detect(a)
    for x in (29, 30, 233, 234):
        a[:, 60:63, x] = 0
    assert e.scoring._detect_grid(a, 264) == [(30, 60), (233, 60)]
    b = np.full((2, 512, 512), -20.0)
    b[:, :264, :264] = a
    assert e.scoring.detect(b) == [(30, 60), (233, 60)]


@pytest.mark.parametrize(
    "state", ["speckle", "swell", "single_band_spikes", "dual_band_spike"]
)
def test_synthetic_vessel_free_controls(state: str) -> None:
    rng = np.random.default_rng(613)
    power = rng.gamma(4, 0.25, (2, 264, 264))
    if state == "swell":
        power *= np.exp(0.8 * np.sin(np.arange(264) * 0.2))
    if state == "single_band_spikes":
        power[0, 80:95, 80] = 500
    if state == "dual_band_spike":
        # Force a compact non-vessel artifact to expose a false detection.
        power[:, 80:83, 80] = 500
    peaks = e.scoring._detect_grid(10 * np.log10(power), 264)
    assert len(peaks) == int(state == "dual_band_spike")


def test_misalignment_duplicate_and_incomplete(monkeypatch: pytest.MonkeyPatch) -> None:
    with pytest.raises(ValueError, match="Incomplete"):
        e.analyse([])
    monkeypatch.setattr(e, "decode", lambda *_: (None, (90, 90), 1, 17))
    with pytest.raises(ValueError, match="Unaligned"):
        e.analyse([({}, b"")])
    image = np.full((2, 264, 264), -20.0)
    monkeypatch.setattr(e, "decode", lambda *_: (image, (90, 90), 0, 17))
    item = ({"timestamp_s1": "1600000000", "vessel_mmsi": "sample"}, b"")
    with pytest.raises(ValueError, match="Repeated"):
        e.analyse([item, item])
