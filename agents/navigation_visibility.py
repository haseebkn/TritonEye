"""A frozen, development-only dual-band visibility screen on a native DN crop."""

import math
import struct
import zlib
from statistics import median
from typing import Any

Row = dict[str, Any]
Grid = list[list[int]]


def _components(
    support: set[tuple[int, int]],
    ratios: dict[tuple[int, int], float],
    side: int,
    rules: Row,
) -> tuple[list[Row], int]:
    """Use the weaker of the two band ratios at each co-located pixel."""
    found: list[Row] = []
    clutter = 0
    while support:
        seed = support.pop()
        pending = [seed]
        points = [seed]
        while pending:
            x, y = pending.pop()
            for i in range(x - 1, x + 2):
                for j in range(y - 1, y + 2):
                    if (i, j) in support:
                        support.remove((i, j))
                        pending.append((i, j))
                        points.append((i, j))
        peak = max(points, key=lambda p: (ratios[p], -p[1], -p[0]))
        if (
            len(points) < rules["min_component_pixels"]
            or ratios[peak] < rules["min_peak_multiple"]
        ):
            continue
        if len(points) > rules["max_component_pixels"] or any(
            x in (0, side - 1) or y in (0, side - 1) for x, y in points
        ):
            clutter += 1
            continue
        found.append(
            {
                "peak_xy": list(peak),
                "joint_ratio": ratios[peak],
                "support_pixels": len(points),
            }
        )
    # Greedy suppression is deterministic and preserves the raw component count.
    kept: list[Row] = []
    for row in sorted(found, key=lambda r: (-r["joint_ratio"], r["peak_xy"])):
        if all(
            math.dist(row["peak_xy"], k["peak_xy"]) >= rules["min_separation_px"]
            for k in kept
        ):
            kept.append(row)
    return kept, clutter


def screen(
    vv: Grid, vh: Grid, rules: Row, *, center_xy: tuple[float, float], spacing_m: float
) -> Row:
    """Screen both channels together. Zero and saturated samples abstain.

    A 'near' peak is close in native pixel coordinates at nominal spacing.
    This is neither a motion model nor an independent identification.
    """
    n = rules["window_side_px"]
    if (
        not math.isfinite(spacing_m)
        or spacing_m <= 0
        or len(center_xy) != 2
        or any(not math.isfinite(v) or abs(v - n // 2) > 0.5 for v in center_xy)
        or (n // 2 - 1) * spacing_m < rules["association_search_m"]
        or any(
            len(grid) != n or any(len(row) != n for row in grid) for grid in (vv, vh)
        )
    ):
        raise ValueError("Unexpected window geometry")
    samples: list[tuple[int, int, int, int]] = []
    total_center = valid_center = 0
    invalid = [0, 0]
    for y in range(n):
        for x in range(n):
            a, b = vv[y][x], vh[y][x]
            if any(type(v) is not int or not 0 <= v <= 65535 for v in (a, b)):
                raise ValueError("Expected unsigned native amplitude")
            inside = (
                math.dist((x, y), center_xy) * spacing_m
                <= rules["association_search_m"]
            )
            total_center += inside
            invalid[0] += a in (0, 65535)
            invalid[1] += b in (0, 65535)
            if 0 < a < 65535 and 0 < b < 65535:
                samples.append((x, y, a, b))
                valid_center += inside
    public = {
        "valid_pixels_both": len(samples),
        "invalid_by_band": dict(zip(("VV", "VH"), invalid, strict=True)),
        "window_pixels": n * n,
        "search_pixels": total_center,
        "valid_search_pixels_both": valid_center,
        "valid_support": False,
        "outcome": "insufficient_valid_pixels",
        "peaks_in_window": None,
        "peaks_near_navigation": None,
        "oversize_or_clipped_components": None,
    }
    if (
        not samples
        or not total_center
        or len(samples) / (n * n) < rules["min_window_valid_fraction"]
        or valid_center / total_center < rules["min_center_valid_fraction"]
    ):
        return {"public": public, "peaks": []}
    ma, mb = (median(s[i] for s in samples) for i in (2, 3))
    ratios = {
        (x, y): min(a / ma, b / mb)
        for x, y, a, b in samples
        if min(a / ma, b / mb) >= rules["min_support_multiple"]
    }
    peaks, clutter = _components(set(ratios), ratios, n, rules)
    near = 0
    for peak in peaks:
        d = math.dist(center_xy, peak["peak_xy"]) * spacing_m
        peak["nominal_offset_m"] = round(d, 1)
        peak["inside_search"] = d <= rules["association_search_m"]
        peak["joint_ratio"] = round(peak["joint_ratio"], 3)
        near += peak["inside_search"]
    if clutter:
        outcome = "confounded_window"
    elif not near:
        outcome = "no_joint_peak_in_search"
    elif near > 1:
        outcome = "competing_returns"
    else:
        outcome = "single_candidate_unverified"
    public.update(
        valid_support=True,
        outcome=outcome,
        peaks_in_window=len(peaks),
        peaks_near_navigation=near,
        oversize_or_clipped_components=clutter,
    )
    return {"public": public, "median_dn": [ma, mb], "peaks": peaks}


def preview(vv: Grid, vh: Grid, medians: list[float]) -> bytes:
    """Local unmarked VV | VH diagnostic, linear in log2 amplitude ratio."""

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data))
        )

    def scale(value: int, reference: float) -> int:
        if value in (0, 65535):
            return 0
        return max(1, min(255, round(85 + 55 * math.log2(value / reference))))

    raw = bytearray()
    for left, right in zip(vv, vh, strict=True):
        raw.append(0)
        raw.extend(scale(v, medians[0]) for v in left)
        raw.extend(scale(v, medians[1]) for v in right)
    header = struct.pack(">2I5B", 2 * len(vv[0]), len(vv), 8, 0, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )
