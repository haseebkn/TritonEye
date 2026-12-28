"""Exercise real TIFF decoding, dual-band screening and PNG output as a pair."""

import hashlib
import struct
from pathlib import Path
from typing import NamedTuple
from unittest.mock import MagicMock

import pytest

from agents import navigation_review as review
from agents.artifacts import sha256_file
from tests.unit.test_navigation_raster import _tiff


class Pair(NamedTuple):
    paths: dict[str, Path]
    measurements: MagicMock
    plan: MagicMock
    water: MagicMock


def _band(path: Path, background: int, *, missing: bool = False) -> None:
    """Place a three-pixel peak across the four-tile junction at (16, 16)."""
    starts = _tiff(path)
    data = bytearray(path.read_bytes())
    for i, offset in enumerate(starts):
        for j in range(256):
            x, y = (i % 2) * 16 + j % 16, (i // 2) * 16 + j // 16
            sample = background
            if (x, y) in {(15, 15), (16, 15)}:
                sample *= 3
            if (x, y) == (16, 16):
                sample = 0 if missing else background * 7
            struct.pack_into("<H", data, offset + 2 * j, sample)
    path.write_bytes(data)


@pytest.fixture
def pair(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Pair:
    paths = {band: tmp_path / f"{band}.tiff" for band in ("VV", "VH")}
    _band(paths["VV"], 20)
    _band(paths["VH"], 8)

    def local(band: str, folder: Path, *, offline: bool) -> tuple[Path, str]:
        assert folder == review.ROOT / "radar"
        return paths[band], sha256_file(paths[band])

    measurements = MagicMock(side_effect=local)
    plan = MagicMock(
        return_value={
            "window": [12, 12, 8, 8],
            "tile_indices": [[0, 0], [0, 1], [1, 0], [1, 1]],
            "public": {
                "review_size_pixels": 8,
                "review_envelope_m": 60,
                "read_envelope_m": 230,
            },
        }
    )
    water = MagicMock(return_value={"water_eligible": True})
    monkeypatch.setattr(review, "ensure_measurement", measurements)
    monkeypatch.setattr(review, "plan_window", plan)
    monkeypatch.setattr(review, "check_water", water)
    return Pair(paths, measurements, plan, water)


def _read(*, download: bool = False) -> tuple[review.Row, review.Row, bytes | None]:
    annotation = {
        "timing": {
            "numberOfSamples": "27",
            "numberOfLines": "25",
            "rangePixelSpacing": "10",
            "azimuthPixelSpacing": "10",
            "productFirstLineUtcTime": "2024-01-01T00:00:00Z",
            "azimuthTimeInterval": "0.01",
        },
        "points": [
            [y, x, 45, -50, f"2024-01-01T00:00:00.{y:02d}Z"]
            for y in range(0, 25, 8)
            for x in range(0, 25, 8)
        ],
    }
    rules = {
        "polarization": ["VV", "VH"],
        "window_side_px": 8,
        "review_radius_m": 60,
        "association_search_m": 20,
        "min_center_valid_fraction": 1.0,
        "min_window_valid_fraction": 0.95,
        "min_support_multiple": 2.5,
        "min_peak_multiple": 4,
        "min_component_pixels": 3,
        "max_component_pixels": 12,
        "min_separation_px": 2,
    }
    return review._read_pair(
        {"lon": 1.5, "lat": 2.5},
        {"pixel": 16.0, "line": 16.0, "estimated_utc": "2024-01-01T00:00:00.16Z"},
        annotation,
        rules,
        download=download,
    )


@pytest.mark.parametrize("download", [False, True])
def test_read_both_bands(pair: Pair, download: bool) -> None:
    public, private, png = _read(download=download)
    assert [c.args[0] for c in pair.measurements.call_args_list] == ["VV", "VH"]
    assert all(
        c.kwargs["offline"] is not download for c in pair.measurements.call_args_list
    )
    assert pair.plan.call_args.kwargs == {"block_width": 16, "block_height": 16}
    pair.water.assert_called_once_with(1.5, 2.5, 230)
    hashes = {band: sha256_file(path) for band, path in pair.paths.items()}
    assert public["measurements_sha256"] == private["measurements_sha256"] == hashes
    assert public["screen"]["outcome"] == "single_candidate_unverified"
    assert public["single_peak_diagnostics"]["grid_minus_line_ms"] == 0.0
    assert "grid_utc" in private["peak_clock"]
    assert "grid_utc" not in public["single_peak_diagnostics"]
    assert public["screen"]["valid_pixels_both"] == 64
    assert public["screen"]["peaks_near_navigation"] == 1
    assert "peaks" not in public["screen"]
    assert private["screen"]["median_dn"] == [20, 8]
    (peak,) = private["screen"]["peaks"]
    assert peak["peak_xy"] == [4, 4] and peak["nominal_offset_m"] == 0
    assert png and png.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack_from(">II", png, 16) == (16, 8)
    assert hashlib.sha256(png).hexdigest() == private["preview_sha256"]


def test_compressed_pair(pair: Pair) -> None:
    _tiff(pair.paths["VV"], compression=8, predictor=2)
    _tiff(pair.paths["VH"], compression=5, predictor=2)
    public, private, png = _read()
    assert public["screen"]["valid_pixels_both"] == 64
    # Encodings differ, but the generated amplitudes in each band are identical.
    assert len(set(private["measurements_sha256"].values())) == 2
    assert len(set(private["screen"]["median_dn"])) == 1
    assert png and png.startswith(b"\x89PNG")


def test_water_gate_precedes_pixel_decode(pair: Pair) -> None:
    # Keep the directory valid and poison the first Deflate stream. If pixels
    # are decoded before water eligibility, the first assertion fails.
    vv = pair.paths["VV"]
    offset = _tiff(vv, compression=8)[0]
    with vv.open("r+b") as stream:
        stream.seek(offset)
        stream.write(b"\0\0")
    pair.water.return_value = {"water_eligible": False}
    with pytest.raises(ValueError, match="Water eligibility"):
        _read()
    pair.water.return_value = {"water_eligible": True}
    with pytest.raises(ValueError, match="Deflate"):
        _read()


@pytest.mark.parametrize("override", [{256: 26}, {257: 24}, {322: 15}])
def test_mismatched_geometry(pair: Pair, override: dict[int, int]) -> None:
    _tiff(pair.paths["VH"], overrides=override)
    with pytest.raises(ValueError, match="Mismatched native raster geometry"):
        _read()
    pair.plan.assert_not_called()
    pair.water.assert_not_called()


def test_partial_tile_authorization(pair: Pair) -> None:
    pair.plan.return_value["tile_indices"].pop()
    with pytest.raises(ValueError, match="Unauthorized"):
        _read()


def test_missing_center_suppresses_preview(pair: Pair) -> None:
    _band(pair.paths["VH"], 8, missing=True)
    public, private, png = _read()
    assert public["screen"]["invalid_by_band"] == {"VV": 0, "VH": 1}
    assert public["screen"]["outcome"] == "insufficient_valid_pixels"
    assert private["preview_sha256"] is None and png is None
