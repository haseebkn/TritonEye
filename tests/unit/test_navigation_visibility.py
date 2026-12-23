"""Known signals, distractors and abstentions for the frozen visibility screen."""

import json
import struct
import zlib
from typing import Any

import pytest

from agents.navigation_review import CONFIG
from agents.navigation_visibility import Grid, Row, preview, screen

RULES = {
    **json.loads(CONFIG.read_text()),
    "window_side_px": 48,
    "association_search_m": 150,
}


def grids() -> tuple[Grid, Grid]:
    return [[10] * 48 for _ in range(48)], [[20] * 48 for _ in range(48)]


def run(a: Grid, b: Grid, **override: Any) -> Row:
    return screen(a, b, RULES, **{"center_xy": (24, 24), "spacing_m": 10, **override})


def signal(a: Grid, b: Grid, x: int, y: int) -> None:
    for grid, scale in [(a, 1), (b, 2)]:
        grid[y][x] = 40 * scale
        grid[y + 1][x + 1] = 25 * scale
        grid[y + 2][x + 2] = 25 * scale


def test_joint_thresholds_and_native_offsets() -> None:
    a, b = grids()
    signal(a, b, 24, 24)
    result = run(a, b, center_xy=(24.3, 23.6))
    assert result["public"]["outcome"] == "single_candidate_unverified"
    assert result["public"]["valid_pixels_both"] == 48**2
    assert "peak_xy" not in json.dumps(result["public"])
    assert result["peaks"] == [
        dict(
            peak_xy=[24, 24],
            joint_ratio=4.0,
            nominal_offset_m=5.0,
            support_pixels=3,
            inside_search=True,
        )
    ]
    b[24][24] = 79
    assert run(a, b)["public"]["peaks_in_window"] == 0
    b[24][24] = 80
    a[26][26] = 24
    assert run(a, b)["public"]["peaks_in_window"] == 0


def test_multiple_and_outside() -> None:
    a, b = grids()
    signal(a, b, 5, 5)
    assert run(a, b)["public"]["outcome"] == "no_joint_peak_in_search"
    signal(a, b, 9, 24)
    signal(a, b, 19, 24)
    signal(a, b, 24, 24)
    s = run(a, b)
    assert s["public"]["peaks_in_window"] == 3
    assert s["public"]["peaks_near_navigation"] == 2
    assert s["public"]["outcome"] == "competing_returns"
    assert s["peaks"][1]["nominal_offset_m"] == 150


@pytest.mark.parametrize("invalid", [0, 65535])
def test_nodata_center_and_margins(invalid: int) -> None:
    a, b = grids()
    a[0][0] = invalid
    assert run(a, b)["public"]["valid_support"]
    b[24][24] = invalid
    result = run(a, b)
    assert result["public"]["peaks_in_window"] is None
    assert result["public"]["outcome"] == "insufficient_valid_pixels"
    assert "median_dn" not in result
    b[24][24] = 20
    a[0] = [invalid] * 48
    assert not run(a, b)["public"]["valid_support"]


def test_truncated_or_excessive_return() -> None:
    a, b = grids()
    signal(a, b, 0, 0)
    signal(a, b, 25, 25)
    assert run(a, b)["public"]["outcome"] == "confounded_window"
    for i in range(10, 33):
        for j in range(10, 33):
            a[i][j] = b[i][j] = 100
    assert run(a, b)["public"]["oversize_or_clipped_components"] == 2


def test_geometry_and_types() -> None:
    a, b = grids()
    for vals in (
        dict(spacing_m=1),
        dict(center_xy=(22, 24)),
        dict(spacing_m=float("nan")),
    ):
        with pytest.raises(ValueError, match="geometry"):
            run(a, b, **vals)
    a[12][0] = -1
    with pytest.raises(ValueError, match="unsigned"):
        run(a, b)
    with pytest.raises(ValueError, match="geometry"):
        run(b[:-1], b)


def test_local_png_panels() -> None:
    a, b = grids()
    a[0][0], b[0][0] = 0, 40
    image = preview(a, b, [10, 20])
    assert image.startswith(b"\x89PNG\r\n\x1a\n")
    assert struct.unpack(">II", image[16:24]) == (96, 48)
    pixels = zlib.decompress(image[41:-16])
    assert len(pixels) == 97 * 48
    assert pixels[1:3] == bytes((0, 85))
    assert pixels[49:51] == bytes((140, 85))
