"""Reference-only checks for the native shoreline research screen."""

import hashlib
import json
import struct
from pathlib import Path

import numpy as np
import pytest

from agents import hh_hv_shoreline as shore


def _xml() -> bytes:
    points = "".join(
        f"<geolocationGridPoint><line>{i}</line><pixel>{j}</pixel>"
        f"<longitude>{-56 + j / 100}</longitude><latitude>{50 - i / 100}</latitude>"
        "</geolocationGridPoint>"
        for i in (0, 10)
        for j in (0, 20)
    )
    return (
        "<product><imageAnnotation><imageInformation>"
        "<numberOfLines>11</numberOfLines><numberOfSamples>21</numberOfSamples>"
        "</imageInformation></imageAnnotation><geolocationGrid>"
        f'<geolocationGridPointList count="4">{points}</geolocationGridPointList>'
        "</geolocationGrid></product>"
    ).encode()


def test_native_sample_xy_order_and_endpoint() -> None:
    assert shore.locate(_xml(), 2, 15) == pytest.approx((-55.85, 49.98))
    assert shore.locate(_xml(), 10, 20) == pytest.approx((-55.80, 49.90))
    assert shore.locate(_xml(), 0, 0) == pytest.approx((-56, 50))


@pytest.mark.parametrize("r,c", [(-1, 0), (1, 21), (11, 5), (False, 0)])
def test_native_samples_cannot_extrapolate(r: int, c: int) -> None:
    with pytest.raises(ValueError):
        shore.locate(_xml(), r, c)


@pytest.mark.parametrize(
    "old,new",
    [
        (b'count="4"', b'count="5"'),
        (b"<line>10", b"<line>0"),
        (b"-56.0", b"nan"),
        (b"-56.0", b"-55.8"),
        (b"-56.0", b"0"),
        (b"<product>", b"<!DOCTYPE product><product>"),
        (b"<numberOfLines>11", b"<numberOfLines>10"),
    ],
)
def test_reject_bad_geolocation(old: bytes, new: bytes) -> None:
    with pytest.raises(ValueError):
        shore.locate(_xml().replace(old, new), 0, 0)


def _square(size: float) -> list[shore.Point]:
    return [
        (-55 + x * size, 50 + y * size)
        for x, y in ((-1, -1), (-1, 1), (1, 1), (1, -1), (-1, -1))
    ]


@pytest.fixture
def reference(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """One island with a hole, and a second overlapping the hole."""
    shp = tmp_path.resolve() / "land.shp"
    source = bytearray(100)
    for index, rings in enumerate(
        ([_square(0.04), _square(0.02)], [_square(0.005)]), 1
    ):
        pts = np.array([p for ring in rings for p in ring], dtype="<f8")
        record = struct.pack(
            "<i4d2i", 5, *pts.min(axis=0), *pts.max(axis=0), len(rings), len(pts)
        )
        record += np.arange(0, len(pts), 5, dtype="<i4").tobytes() + pts.tobytes()
        source += struct.pack(">2i", index, len(record) // 2) + record
    shp.write_bytes(source)
    shp.with_suffix(".prj").write_bytes(b"fixture")
    monkeypatch.setattr(shore.water, "_LAND", shp)
    monkeypatch.setattr(shore.water, "_POLYGONS", 2)
    monkeypatch.setattr(shore.water, "_PRJ_SHA", hashlib.sha256(b"fixture").hexdigest())
    monkeypatch.setattr(shore.water, "_LAND_SHA", hashlib.sha256(source).hexdigest())
    monkeypatch.setattr(
        shore, "_control_points", lambda: [((-55, 50), "land"), ((-55, 50.01), "water")]
    )
    return shp


def test_hole_union_boundary_clearance_and_fixed_site(reference: Path) -> None:
    fixed = shore.INSTALLATIONS[0]
    points = [
        (-55, 50),
        (-55, 50.01),
        (-55, 50.02),
        (-55, 50.03),
        (-55, 50.041),
        (-55, 50.044),
        (-55, 50.05),
        (fixed["lon"], fixed["lat"]),
    ]
    result = shore.screen_points(points)
    assert [p["reason"] for p in result] == [
        "physical_land",
        "open_water",
        "physical_land",
        "physical_land",
        "coastal_buffer",
        "open_water",
        "open_water",
        "infrastructure_proximity",
    ]
    assert result[4]["physical_surface"] == "water"
    assert result[4]["clearance_lower_bound_m"] == 109
    assert result[6]["clearance_lower_bound_m"] == 500
    assert result[-1]["infrastructure_proximity"]
    assert all(r["keep"] == (r["reason"] == "open_water") for r in result)
    assert not any(r["operational_alert"] for r in result)


def test_diagonal_projection_onto_segment_interior() -> None:
    tri = np.array([[-55.01, 50], [-55, 50.01], [-55.01, 50.01], [-55.01, 50]])
    land, dist = shore._measure(-55.004, 50.004, tri[:-1], tri[1:])
    assert not land
    assert 115 < dist < 121


def test_buffer_boundary_is_exclusive(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(shore, "_control_points", lambda: [])
    monkeypatch.setattr(
        shore,
        "_mask",
        lambda points: (np.array([False, False]), np.array([300.0, 300.1])),
    )
    result = shore.screen_points([(-55, 50), (-55, 50.1)])
    assert [r["keep"] for r in result] == [False, True]


def test_unverified_references_fail_closed(
    reference: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(shore, "_control_points", lambda: [((-55, 50), "water")])
    with pytest.raises(ValueError, match="control mismatch"):
        shore.screen_points([(-55, 50.5)])
    reference.write_bytes(b"tamper")
    with pytest.raises(ValueError, match="Unverified"):
        shore.screen_points([(-55, 50.5)])
    reference.with_suffix(".prj").write_bytes(b"bad")
    with pytest.raises(ValueError, match="CRS"):
        shore.screen_points([(-55, 50.5)])


@pytest.mark.parametrize("p", [(0.0, 0.0), (-55.0, float("nan")), (50.0, -55.0)])
def test_fail_closed_outside_study(p: shore.Point) -> None:
    with pytest.raises(ValueError):
        shore.screen_points([p])


def test_frozen_public_accounting_without_local_data() -> None:
    report = json.loads(
        (shore.REPO_ROOT / "docs/evidence/hh_hv_shoreline_20261212.json").read_bytes()
    )
    assert report["development_run"] == shore.DEVELOPMENT
    assert report["totals"]["windows"] == 16
    assert report["totals"]["kept"] == 142
    assert (
        report["shoreline"]["regional_controls_passed"]
        == len(shore._control_points())
        == 33
    )
    assert not report["promotion_eligible"]
    assert (
        report["test_windows_read"]
        == report["labels_admitted"]
        == report["operational_alerts"]
        == 0
    )
    for group in ("by_split", "by_regime"):
        for metric in ("kept", "excluded", "candidates", "windows"):
            assert (
                sum(r[metric] for r in report[group].values())
                == report["totals"][metric]
            )
        for r in report[group].values():
            assert (
                sum(r["reasons"].values())
                == r["candidates"]
                == r["kept"] + r["excluded"]
            )
