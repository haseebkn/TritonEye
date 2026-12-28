"""Phase 4 integration checks with synthetic inputs and no external imagery."""

from __future__ import annotations

import hashlib
import json
import math
from copy import deepcopy
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_aids as aids
from agents import hh_hv_harbour_followup as followup
from agents import hh_hv_persistence as temporal
from agents import hh_hv_phase4 as phase
from agents import hh_hv_trial as trial
from agents.artifacts import digest

Row = dict[str, Any]
XML = b"private-annotation"


def _visit(month: int) -> tuple[Row, trial.Image]:
    image = np.full((2, 512, 512), -month, dtype="<f4")
    return {
        "acquisition_group": f"group-{month}",
        "start_utc": f"2023-{month:02d}-10T09:30:00Z",
        "window": [500, 600, 512, 512],
        "center_lon_lat": list(phase.fresh.ARGENTIA),
        "orbit_direction": "DESCENDING",
        "relative_orbit_number": 156,
        "bands": ["HH", "HV"],
        "labels_admitted": 0,
        "training_approved": False,
        "annotation": "private-source.xml",
        "source_sha256": {"annotation/iw-hh.xml": hashlib.sha256(XML).hexdigest()},
        "sigma0_sha256": hashlib.sha256(image.tobytes()).hexdigest(),
    }, image


def _pass(month: int, split: str) -> temporal.CoastalPass:
    meta, image = _visit(month)
    scene = {**phase._argentia(meta), "split": split}
    return temporal.CoastalPass(f"month-{month}", scene, image, [])


@pytest.mark.parametrize("split", ["train", "unassigned"])
def test_development_controls_require_opt_in_and_isolate_history(split: str) -> None:
    now = _pass(8, split)
    with pytest.raises(ValueError):
        temporal.screen(now, [])
    history = [_pass(1, "validation"), _pass(3, "test"), _pass(5, split)]
    result = temporal.screen(now, history, split=split)
    (prior,) = result["registrations"]
    assert prior["source"] == "month-5"
    assert prior["status"] == "unregistered"
    assert not temporal.screen(_pass(9, "validation"), [now])["registrations"]


def test_no_explicit_permission_can_admit_a_test_scene() -> None:
    case = _pass(1, "test")
    with pytest.raises(ValueError):
        temporal.screen(case, [], split="test")
    with pytest.raises(ValueError):
        phase._screen({"id": (case.image, XML, 0, 0)}, {"id": case.scene}, {"id": []})


@pytest.mark.parametrize(
    "field,value",
    [
        ("bands", ["HV", "HH"]),
        ("window", [500, 600, 511, 512]),
        ("window", [-1, 600, 512, 512]),
        ("window", [500, True, 512, 512]),
        ("center_lon_lat", [-55.0, 49.0]),
        ("relative_orbit_number", 155),
        ("relative_orbit_number", 156.0),
        ("orbit_direction", "ASCENDING"),
        ("labels_admitted", 1),
        ("training_approved", True),
    ],
)
def test_reject_noncomparable_or_reassigned_visits(field: str, value: Any) -> None:
    meta, _ = _visit(8)
    with pytest.raises(ValueError):
        phase._argentia({**meta, field: value})


@pytest.mark.parametrize("change", ["annotation", "grid"])
def test_derived_scene_still_binds_both_hashes(
    monkeypatch: pytest.MonkeyPatch, change: str
) -> None:
    meta, image = _visit(8)
    monkeypatch.setattr(phase, "read_metadata", lambda _: XML)
    assert phase._visit(meta, image)[1:] == (XML, 500, 600)
    if change == "annotation":
        monkeypatch.setattr(phase, "read_metadata", lambda _: XML + b" ")
    else:
        image[0, 0, 0] += 1
    with pytest.raises(ValueError, match="changed"):
        phase._visit(meta, image)


def test_conservation_includes_duplicate_multiplicity_and_all_alert_flags() -> None:
    harbour = {"route": "harbour_review", "operational_alert": False}
    water = {**harbour, "route": "open_review"}
    peaks = [harbour, harbour.copy(), water]
    phase._check_queues(peaks, {"shortlist": [water, harbour], "suppressed": [harbour]})
    for kept, moved in [
        ([harbour, water], []),
        ([harbour, water, water], []),
        ([harbour, harbour], [water]),
        ([harbour, water], [{**harbour, "changed": True}]),
    ]:
        with pytest.raises(ValueError):
            phase._check_queues(peaks, {"shortlist": kept, "suppressed": moved})
    with pytest.raises(ValueError):
        phase._check_queues(
            [*peaks, {"route": "withheld", "operational_alert": True}],
            {"shortlist": peaks, "suppressed": []},
        )


def test_replays_score_only_additions_and_strip_local_annotation_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    meta, image = _visit(1)
    meta["product_name"] = "original"
    monkeypatch.setattr(phase, "read_metadata", lambda _: XML)
    scene = phase._visit(meta, image)
    old = {f"{i}_coastal": [{"original": i}] for i in range(4)}
    source = {k: v for k, v in meta.items() if k != "annotation"}
    dev = {"windows": {k: source for k in old}}
    fresh = {"source_receipt": {"windows": {"A01": source}}}
    original = {"A01": [{"original": 4}]}
    frozen = {"development": (dev, old), "fresh": (fresh, original)}
    monkeypatch.setattr(temporal, "_load", lambda batch, _: frozen[batch])
    monkeypatch.setattr(trial, "_development", lambda: dict.fromkeys(old, scene))
    release = {"areas": [{"id": k, "product_id": k} for k in old]}
    plan = {"scenes": [{"product_id": k, "split": "validation"} for k in old]}
    monkeypatch.setattr(trial.dev, "_release", lambda: (release, plan, {}))
    monkeypatch.setattr(phase.fresh, "prepare", lambda _: (meta, image))
    monkeypatch.setattr(phase.repeats, "_orbit", lambda *_: {})
    visits = dict(zip(phase.repeats.SITES, (_visit(8), _visit(12)), strict=True))
    monkeypatch.setattr(phase.repeats, "prepare", visits.__getitem__)
    controls = phase.controls.CONTROLS
    monkeypatch.setattr(
        phase.controls,
        "load",
        lambda: (
            dict.fromkeys(controls, scene),
            {k: {"split": "train"} for k in controls},
        ),
    )

    def score(added: dict[str, trial.Scene]) -> tuple[Row, Row]:
        assert added.keys() == controls.union(visits)
        return {k: [] for k in added}, {}

    monkeypatch.setattr(trial, "run", score)
    images, metadata, peaks, receipts = phase._replays()
    assert images.keys() == metadata.keys() == peaks.keys()
    assert all(peaks[k] == p for k, p in (old | original).items())
    assert receipts.keys() == visits.keys()
    assert "private-source.xml" not in json.dumps(receipts)
    assert all("source_sha256" in item for item in receipts.values())
    plan["scenes"][0]["split"] = "train"
    with pytest.raises(ValueError, match="validation pair"):
        phase._replays()


def test_advisory_replay_preserves_routes_and_keeps_details_private(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    buoy = aids._Aid("private-marker", -54, 47, "buoy", "year_round")
    monkeypatch.setattr(aids, "_inventory", lambda: (buoy,))
    points = {
        (680, 600): (buoy.lon, buoy.lat + math.degrees(31 / 6_371_008.8)),
        (760, 700): (buoy.lon, buoy.lat),
    }

    def locate(xml: bytes, row: int, col: int) -> tuple[float, float]:
        assert xml == XML
        return points[row, col]

    monkeypatch.setattr(trial.coast, "locate", locate)
    monkeypatch.setattr(phase, "read_metadata", lambda _: XML)
    images, scenes, peaks = {}, {}, {}
    for key, month in zip(phase.ARGENTIA, (1, 8, 12), strict=True):
        meta, image = _visit(month)
        images[key] = phase._visit(meta, image)
        scenes[key] = phase._argentia(meta)
        peaks[key] = [
            {
                "route": route,
                "peak_pixel_xy": [x - 500, y - 600],
                "operational_alert": False,
                "aid": aids.screen(*point),
                "origin": "baseline",
                "clutter": {"reason": "synthetic"},
                "shoreline": {"keep": route == "open_review"},
            }
            for route, ((y, x), point) in zip(
                ("open_review", "navigation_aid"), points.items(), strict=True
            )
        ]
    before = deepcopy(peaks)
    monkeypatch.setattr(phase, "_replays", lambda: (images, scenes, peaks, {}))

    def trace(
        original: temporal.CoastalPass, later: list[temporal.CoastalPass], results: Row
    ) -> tuple[Row, Row]:
        assert original.key == "A01" and len(later) == 2
        assert results.keys() == images.keys()
        assert all(len(w["aid_checks"]) == 2 for w in results.values())
        return {"visits": 3}, {"notes": "private-review"}

    monkeypatch.setattr(followup, "trace", trace)
    public, private = phase.assess()
    assert peaks == before
    assert public["private_sha256"] == digest(private)
    assert public["precision"] is public["recall"] is None
    assert public["labels_admitted"] == public["operational_alerts"] == 0
    assert not public["promotion_eligible"] and not public["accuracy_truth_admitted"]
    assert "private-review" in json.dumps(private)
    for token in ("private-", "peak_pixel_xy", "aid_checks", '"shortlist"', "matches"):
        assert token not in json.dumps(public)
    for key in images:
        row = private["windows"][key]
        assert row["shortlist"] == peaks[key][:1] and not row["suppressed"]
        assert [c["status"] for c in row["aid_checks"]] == ["advisory", "within_20m"]
        summary = public["windows"][key]["aids"]
        assert summary["advisory"] == summary["within_20m"] == 1
        assert summary["additional_by_buoy_swing_m"] == {
            "0": 0,
            "10": 1,
            "20": 1,
            "30": 1,
        }


def test_repeat_publication_of_a_large_private_record(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    """The private record exceeds the 8 MiB limit shared by small metadata."""
    folder = tmp_path.resolve()
    summary: Row = {"schema": "synthetic"}
    private: Row = {"padding": "x" * 11_751_000}
    monkeypatch.setattr(phase, "PRIVATE", folder / "private.json")
    monkeypatch.setattr(phase, "SUMMARY", folder / "summary.json")
    monkeypatch.setattr(phase, "assess", lambda: (summary, private))
    for mode in ("--publish", "--publish", "--verify"):
        monkeypatch.setattr("sys.argv", ["phase4", mode])
        phase.main()
        assert json.loads(capsys.readouterr().out) == summary
    before = {p.name: p.read_bytes() for p in folder.iterdir()}
    assert sorted(before) == ["private.json", "summary.json"]
    for changed in (private, summary):
        changed["extra"] = 1
        monkeypatch.setattr("sys.argv", ["phase4", "--publish"])
        with pytest.raises(ValueError, match="Conflicting"):
            phase.main()
        del changed["extra"]
    assert {p.name: p.read_bytes() for p in folder.iterdir()} == before
