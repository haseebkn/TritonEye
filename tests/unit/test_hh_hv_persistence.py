"""Synthetic registered harbour returns. No catalogues or imagery required."""

from __future__ import annotations

import hashlib
import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_persistence as temporal
from agents.hh_hv_persistence import CoastalPass, screen

Row = dict[str, Any]
DX, DY = -7, 11
X, Y = 214, 131


def _scene(month: int) -> Row:
    ring = [[-57, 47], [-56, 47], [-56, 48], [-57, 48], [-57, 47]]
    return {
        "split": "validation",
        "acquisition_group": f"S1A_04000{month}_00550{month}",
        "acquisition_time": f"2022-{month:02d}-10T08:00:00Z",
        "geographic_group": "synthetic_harbour",
        "orbit_direction": "DESCENDING",
        "relative_orbit_number": 54,
        "polarizations": ["hh", "hv"],
        "rois": [
            {
                "regime": "coastal",
                "geometry": {"type": "Polygon", "coordinates": [ring]},
            }
        ],
    }


def _peak(x: int, y: int, route: str = "harbour_review") -> Row:
    water = route in ("open_review", "open_priority")
    return {
        "peak_pixel_xy": [x, y],
        "component_pixels": 10,
        "route": route,
        "operational_alert": False,
        "research_retained": True,
        "shoreline": {
            "physical_surface": "water" if water else "land",
            "reason": "open_water" if water else "physical_land",
            "keep": water,
            "infrastructure_proximity": route == "fixed_infrastructure",
        },
        "aid": {"nearby": route == "navigation_aid"},
    }


def _pair() -> tuple[CoastalPass, CoastalPass]:
    rng = np.random.default_rng(89)
    image = rng.uniform(-27, -12, (2, 512, 512)).astype("<f4")
    image[:, Y - 2 : Y + 3, X - 2 : X + 3] = 3
    image[:, Y, X] = 6
    prior = np.roll(image, (DY, DX), axis=(1, 2))
    prior += rng.normal(0, 0.15, prior.shape).astype("<f4")
    return (
        CoastalPass("aug", _scene(8), image, [_peak(X, Y)]),
        CoastalPass("may", _scene(5), prior, [_peak(X + DX, Y + DY)]),
    )


def _retained(current: CoastalPass, history: list[CoastalPass]) -> None:
    result = screen(current, history)
    assert result["suppressed"] == []
    assert current.peaks[0] in result["shortlist"]
    assert result["checks"] and all(
        c["reason"] and c["suppressed"] is False for c in result["checks"]
    )


def test_shifted_persistent_land_return_is_reversibly_suppressed() -> None:
    current, prior = _pair()
    current.image.flags.writeable = prior.image.flags.writeable = False
    routes = [
        "open_review",
        "open_priority",
        "navigation_aid",
        "fixed_infrastructure",
        "likely_clutter",
        "withheld",
    ]
    current.peaks.extend(
        _peak(50 + i * 25, 300, route) for i, route in enumerate(routes)
    )
    prior.peaks.extend(
        _peak(50 + i * 25 + DX, 300 + DY, route) for i, route in enumerate(routes)
    )
    before = deepcopy((current.peaks, prior.peaks))
    result = screen(current, [prior])
    assert (current.peaks, prior.peaks) == before
    assert result["shortlist"] == current.peaks[1:3]
    assert result["suppressed"] == current.peaks[:1]
    (check,) = result["checks"]
    assert check["reason"] and check["suppressed"] is True
    assert not any(p["operational_alert"] for p in result["suppressed"])


def test_no_repeat_or_byte_identical_copy_provides_no_evidence() -> None:
    current, prior = _pair()
    _retained(current, [])
    duplicate = CoastalPass(
        prior.key, prior.scene, current.image.copy(), deepcopy(current.peaks)
    )
    _retained(current, [duplicate])


@pytest.mark.parametrize(
    "field,value",
    [
        ("geographic_group", "different_harbour"),
        ("orbit_direction", "ASCENDING"),
        ("relative_orbit_number", 55),
        ("split", "test"),
        ("polarizations", ["vv", "vh"]),
        ("acquisition_time", _scene(9)["acquisition_time"]),
        ("acquisition_time", _scene(8)["acquisition_time"]),
        ("acquisition_time", "2022-08-09T23:59:00-02:30"),
        ("acquisition_group", _scene(8)["acquisition_group"]),
    ],
)
def test_unrelated_future_or_same_pass_cannot_vote(field: str, value: Any) -> None:
    current, prior = _pair()
    prior.scene[field] = value
    # An out-of-scope date must be discarded before inspecting the grid.
    inaccessible = CoastalPass(prior.key, prior.scene, np.empty(0), prior.peaks)
    _retained(current, [inaccessible])


@pytest.mark.parametrize("which", ["current", "prior"])
def test_repeated_water_peak_can_still_be_a_moored_vessel(which: str) -> None:
    current, prior = _pair()
    target = prior if which == "prior" else current
    target.peaks[0]["shoreline"].update(
        physical_surface="water", reason="coastal_buffer"
    )
    _retained(current, [prior])


@pytest.mark.parametrize("band", [0, 1, slice(None)])
def test_change_in_either_or_both_bands_stays_in_review(band: int | slice) -> None:
    current, prior = _pair()
    current.image[band, Y - 2 : Y + 3, X - 2 : X + 3] += 12
    _retained(current, [prior])


def test_moving_return_is_not_a_stable_match() -> None:
    current, prior = _pair()
    u, v = prior.peaks[0]["peak_pixel_xy"]
    prior.image[:, v - 2 : v + 3, u + 3 : u + 8] = prior.image[
        :, v - 2 : v + 3, u - 2 : u + 3
    ]
    prior.image[:, v - 2 : v + 3, u - 2 : u + 3] = -20
    prior.peaks[0]["peak_pixel_xy"] = [u + 5, v]
    _retained(current, [prior])


@pytest.mark.parametrize("which", ["current", "prior"])
def test_non_shortlisted_neighbour_also_blocks_ambiguous_pair(which: str) -> None:
    current, prior = _pair()
    target = prior if which == "prior" else current
    x, y = target.peaks[0]["peak_pixel_xy"]
    target.peaks.append(_peak(x + 2, y, "withheld"))
    _retained(current, [prior])


def test_plausible_coordinates_cannot_override_bad_registration() -> None:
    current, prior = _pair()
    prior.image.fill(-23)
    _retained(current, [prior])


@pytest.mark.parametrize("nodata", [-60.0, float("nan")])
def test_incomplete_repeat_cannot_support_suppression(nodata: float) -> None:
    current, prior = _pair()
    prior.image[0, Y + DY, X + DX] = nodata
    _retained(current, [prior])


def test_changed_footprint_or_surroundings_override_matching_peak() -> None:
    current, prior = _pair()
    current.peaks[0]["component_pixels"] *= 3
    _retained(current, [prior])
    current.peaks[0]["component_pixels"] = prior.peaks[0]["component_pixels"]
    # Preserve the whole bright 5x5 core while changing the local 17x17 structure.
    current.image[0, Y - 8 : Y + 9, X + 3 : X + 9] = 5
    _retained(current, [prior])


def test_repeat_beyond_the_evaluated_support_stays_in_review() -> None:
    current, prior = _pair()
    # The registered x is 29, just outside support. A nearby in-bounds
    # component must not supply a substitute for the missing coverage.
    current.peaks[0]["peak_pixel_xy"] = [36, Y]
    prior.peaks[0]["peak_pixel_xy"] = [30, Y + DY]
    current.image[:, Y - 2 : Y + 3, 34:39] = 4
    prior.image[:, Y + DY - 2 : Y + DY + 3, 28:33] = 4
    _retained(current, [prior])


def test_valid_dates_must_all_agree_regardless_of_input_order() -> None:
    current, prior = _pair()
    earlier = CoastalPass(
        "feb", _scene(2), prior.image + np.float32(0.1), deepcopy(prior.peaks)
    )
    assert screen(current, [prior, earlier])["suppressed"] == current.peaks
    earlier.peaks.clear()
    _retained(current, [prior, earlier])
    _retained(current, [earlier, prior])
    with pytest.raises(ValueError):
        screen(current, [prior, prior])


def test_repackaged_history_cannot_add_a_date() -> None:
    current, prior = _pair()
    alias = CoastalPass("feb", _scene(2), prior.image.copy(), prior.peaks)
    with pytest.raises(ValueError, match="repeated"):
        screen(current, [prior, alias])


def test_new_point_return_on_an_unchanged_quay_is_preserved() -> None:
    current, prior = _pair()
    # A single bright sample has little effect on a broad bright core.
    current.image[1, Y, X] += 8
    result = screen(current, [prior])
    assert result["shortlist"] == current.peaks
    assert result["checks"][0]["reason"] == "changed_peak"


def test_full_search_disk_required_at_detector_boundary() -> None:
    points = [(32, 130), (33, 130), (478, 130), (479, 130)]
    assert temporal._links(points, [(33, 130), (478, 130)], (0, 0)) == [
        [],
        [0],
        [1],
        [],
    ]


def test_registration_round_trip_must_close(monkeypatch: pytest.MonkeyPatch) -> None:
    current, prior = _pair()
    offsets = iter([(DX, DY, 0.94), (-DX + 3, -DY, 0.93)])
    monkeypatch.setattr(temporal.berth, "_offset", lambda *args: next(offsets))
    result = screen(current, [prior])
    assert result["checks"][0]["reason"] == "unregistered"
    assert not result["suppressed"]


@pytest.mark.parametrize("flag", ["aid", "fixed", "small"])
def test_existing_exclusions_and_small_components_are_protected(flag: str) -> None:
    current, prior = _pair()
    if flag == "aid":
        current.peaks[0]["aid"]["nearby"] = True
    elif flag == "fixed":
        current.peaks[0]["shoreline"]["infrastructure_proximity"] = True
    else:
        current.peaks[0]["component_pixels"] = 2
    _retained(current, [prior])


def test_replay_checks_source_hashes_before_screening(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(temporal.trial.metrics, "EVIDENCE", tmp_path)
    monkeypatch.setattr(temporal.trial, "OUTPUT", tmp_path)
    windows = {"a": [_peak(X, Y)]}
    report = {"predictions_sha256": temporal.digest(windows), "windows": {"a": {}}}
    original = temporal.digest(report)
    public = tmp_path / "hh_hv_trial_20261212.json"
    private = tmp_path / "development_v1.json"
    public.write_text(json.dumps(report))
    private.write_text(json.dumps({"windows": windows}))
    assert temporal._load("development", original) == (report, windows)
    private.write_text(json.dumps({"windows": {"a": []}}))
    with pytest.raises(ValueError, match="frozen"):
        temporal._load("development", original)
    report["predictions_sha256"] = temporal.digest({"a": []})
    public.write_text(json.dumps(report))
    with pytest.raises(ValueError, match="frozen"):
        temporal._load("development", original)


def test_replay_uses_prior_date_only_and_rejects_changed_pixels(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    current, prior = _pair()
    scenes, areas = [], []
    windows, images, meta = {}, {}, {}
    for p in (current, prior):
        scene = {**p.scene, "product_id": p.key, "name": "S1A_IW_GRDH_1SDH_fixture"}
        scenes.append(scene)
        key = p.key + "_coastal"
        areas.append(
            {
                "id": key,
                "acquisition_time": scene["acquisition_time"],
                "split": "validation",
                "product_id": p.key,
                "group": scene["geographic_group"],
            }
        )
        windows[key] = p.peaks
        images[key] = p.image
        meta[key] = {"sigma0_sha256": hashlib.sha256(p.image.tobytes()).hexdigest()}
    areas.append({"split": "train"})
    monkeypatch.setattr(
        temporal.trial.dev,
        "_release",
        lambda: ({"areas": areas}, {"scenes": scenes}, {}),
    )
    monkeypatch.setattr(temporal.trial.old, "_images", lambda: images)
    results = temporal._development({"windows": meta}, windows)
    assert results["may_coastal"]["shortlist"] == prior.peaks
    assert results["may_coastal"]["registrations"] == []
    assert results["aug_coastal"]["suppressed"] == current.peaks
    assert temporal._summary(results["aug_coastal"])["harbour_after"] == 0
    current.image[0, 0, 0] += 1.0
    with pytest.raises(ValueError, match="pixels"):
        temporal._development({"windows": meta}, windows)
