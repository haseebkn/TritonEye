"""Offline checks of geographic reservations and content-addressed snapshots."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase5 as p

Row = dict[str, Any]

ANCHORS = {"west": [-59, 45], "central": [-55, 45], "east": [-52, 45]}


def rows() -> list[Row]:
    return [
        {"site": "central", "date": "2023-10-31", "group": "A"},
        {"site": "west", "date": "2024-06-20", "group": "B"},
        {"site": "east", "date": "2025-10-15", "group": "C"},
        {"site": "west", "date": "2023-10-20", "group": "D"},
    ]


def test_reserved_sites_are_disjoint_and_exclusions_never_backfill() -> None:
    survey = rows()
    policy = p.reserve(survey, ANCHORS)
    assert {k: v["reservation"] for k, v in policy["reservations"].items()} == {
        "A": "train",
        "B": "validation",
        "C": "test",
        "D": "excluded",
    }
    assert min(policy["temporal_gaps_days"]) > 90
    assert not policy["training_approved"]
    assert not policy["evaluation_approved"]
    reverse = p.reserve(survey[::-1], ANCHORS)
    assert reverse["reservations"] == policy["reservations"]


def test_insufficient_space_or_time_and_repeated_datatakes_fail_closed() -> None:
    survey = rows()
    with pytest.raises(ValueError, match="too close"):
        p.reserve(survey, {**ANCHORS, "east": [-55.01, 45]})
    with pytest.raises(ValueError, match="Duplicate"):
        p.reserve(survey + [dict(survey[0], site="west")], ANCHORS)
    with pytest.raises(ValueError, match="Missing"):
        p.reserve(survey[:2], ANCHORS)
    survey[1]["date"] = "2024-01-01"
    with pytest.raises(ValueError, match="temporal"):
        p.reserve(survey, ANCHORS)


def test_changed_schedule_fails_before_any_input_reads(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(p.vv, "plan", rows)
    with pytest.raises(ValueError, match="drift"):
        p.plan()


def test_array_shape_hash_finiteness_and_dtype(tmp_path: Path) -> None:
    path = tmp_path / "window.npy"
    values = np.ones((2, 512, 512), dtype="<f4")
    np.save(path, values, allow_pickle=False)
    sha = hashlib.sha256(values.tobytes()).hexdigest()
    assert p._image(path, sha) == hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        p._image(path, "0" * 64)
    for data in (values[0], values.astype("<f8"), values * np.inf):
        np.save(path, data, allow_pickle=False)
        with pytest.raises(ValueError):
            p._image(path, hashlib.sha256(data.tobytes()).hexdigest())


@pytest.fixture()
def cache(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[set[str], Row]:
    monkeypatch.setattr(p, "OUTPUT", tmp_path)
    survey = rows()
    policy = p.reserve(survey, ANCHORS)
    monkeypatch.setattr(p, "plan", lambda: (survey, policy))
    monkeypatch.setattr(p, "_observations", lambda run_id: {"status": "partial"})
    context = {"bands": ["HH", "HV"], "group": "X", "sigma0_sha256": "ctx"}
    monkeypatch.setattr(p, "_hh", lambda: ({"acquisitions_reused": 1}, [context]))
    available = {"A"}

    def offshore(row: Row, reservation: Row, batch: Any) -> Row | None:
        if row["group"] not in available:
            return None
        return {
            **row,
            **reservation,
            "bands": ["VV", "VH"],
            "sigma0_sha256": row["group"],
            "verification": "conditional_ranges",
            "source_bytes": 30,
            "retained_tiff_bytes": 15,
        }

    monkeypatch.setattr(p, "_offshore", offshore)
    return available, context


def test_snapshot_replays_subsets_after_new_intake(
    cache: tuple[set[str], Row], tmp_path: Path
) -> None:
    available, _ = cache
    assert p.main(["--plan"]) == 0
    assert p.main(["--snapshot"]) == 2
    first = p.run()
    saved = tmp_path / "receipt.json"
    saved.write_bytes(p._json(first))
    assert first["vv_vh"]["pending"] == 3
    assert first["vv_vh"]["available_reservations"]["test"] == 0
    assert "windows" not in first
    available.update(("B", "C", "D"))
    second = p.run()
    assert second["survey_status"] == "calibrated"
    assert second["observations_status"] == "partial"
    assert second["vv_vh"]["calibrated"] == 4
    assert second["vv_vh"]["available_reservations"]["excluded"] == 1
    assert second["private_sha256"] != first["private_sha256"]
    assert not second["training_approved"] and not second["evaluation_approved"]
    assert p.run(verify=saved) == first
    available.remove("A")
    with pytest.raises(ValueError, match="missing"):
        p.run(verify=saved)


def test_mutated_source_or_reservation_refused(
    cache: tuple[set[str], Row], tmp_path: Path
) -> None:
    first = p.run()
    folder = tmp_path / "runs" / p.digest(first)
    saved = folder / "public_summary.json"
    private = folder / "private.json"
    changed = json.loads(private.read_bytes())
    changed["windows"][1]["reservation"] = "test"
    private.write_bytes(p._json(changed))
    assert p.main(["--verify", str(saved)]) == 1
    (tmp_path / "reservations_v1.json").write_text("{}")
    with pytest.raises(ValueError, match="reservations"):
        p.run(verify=saved)


def test_prior_acquisition_and_duplicate_array_cannot_leak(
    cache: tuple[set[str], Row],
) -> None:
    _, context = cache
    context["group"] = "D"
    with pytest.raises(ValueError, match="Exposed"):
        p.run()
    context["group"] = "X"
    context["sigma0_sha256"] = "A"
    with pytest.raises(ValueError, match="Duplicate"):
        p.run()


def test_symlinked_paths_rejected_without_read(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fake = tmp_path / "test.json"
    fake.write_text("{}")
    monkeypatch.setattr(p.Path, "resolve", lambda self: tmp_path / "different")
    with pytest.raises(ValueError, match="Indirect"):
        p._read(fake)


def test_redirected_output_rejected_before_lock_publication(
    cache: tuple[set[str], Row], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(p.Path, "resolve", lambda self: tmp_path / "different")
    with pytest.raises(ValueError, match="Unsafe"):
        p.run(plan_only=True)
    assert not (tmp_path / "reservations_v1.json").exists()


def test_explicit_observation_run_requires_matching_source_and_scope(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(p, "OUTPUT", tmp_path)
    with pytest.raises(ValueError, match="digest"):
        p._observations("../unexpected")
    for permitted in [True, False]:
        data = {
            "private_evidence_sha256": p.digest({}),
            "survey_run": p.archive.VV,
            "schema": "tritoneye.phase5_observations.v1",
            "labels_admitted": 0,
            "training_approved": not permitted,
            "evaluation_approved": False,
            "imagery_cleared": False,
        }
        key = p.digest(data)
        folder = tmp_path / "observations/runs" / key
        folder.mkdir(parents=True)
        (folder / "public_summary.json").write_bytes(p._json(data))
        (folder / "private.json").write_bytes(p._json({}))
        if permitted:
            assert p._observations(key) == data
            (folder / "private.json").write_bytes(p._json({"different": True}))
            with pytest.raises(ValueError, match="Changed"):
                p._observations(key)
        else:
            with pytest.raises(ValueError, match="incompatible"):
                p._observations(key)


def test_vv_incomplete_coverage_or_dependency(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(p, "OUTPUT", tmp_path)
    monkeypatch.setattr(p.vv, "OUTPUT", tmp_path / "vv")
    row = rows()[0]
    policy = p.reserve(rows(), ANCHORS)["reservations"]["A"]
    batch = p.vv.SurveyBatch()
    assert p._offshore(row, policy, batch) is None
    folder = tmp_path / "vv/A"
    folder.mkdir(parents=True)
    (folder / "public_summary.json").write_text("{}")
    private: Row = {"dependent_groups": []}
    public: Row = {
        "guard": {
            "water": {"water_eligible": True},
            "read_bound_m": 15300,
            "storage_to_protected_m_floor": 11000,
        },
        "site": "central",
        "bands": ["VV", "VH"],
        "labels_admitted": 0,
        "training_approved": False,
        "split_assigned": False,
        "operational_alerts": 0,
        "measurement_verification": "whole_objects",
        "source_bytes": 350,
        "retained_tiff_bytes": 120,
        "sigma0_sha256": "example",
        "calibration": {
            "VV": {"valid_pixels": 512**2},
            "VH": {"valid_pixels": 512**2 - 1},
        },
    }
    monkeypatch.setattr(p.vv, "verify", lambda *a, **kw: (public, private))
    monkeypatch.setattr(p, "_image", lambda *a: "file")
    assert p._offshore(row, policy, batch)["reason"] == "incomplete_pixels"  # type: ignore[index]
    public["calibration"]["VH"]["valid_pixels"] += 1
    assert p._offshore(row, policy, batch)["reservation"] == "train"  # type: ignore[index]
    private["dependent_groups"] = ["other"]
    with pytest.raises(ValueError, match="dependency"):
        p._offshore(row, policy, batch)


@pytest.mark.parametrize(
    "radar_exit,all_radar,observations,expected",
    [
        (0, True, "screened", 0),
        (0, True, "partial", 2),
        (0, False, "screened", 2),
        (1, True, "screened", 1),
        (2, True, "screened", 2),
    ],
)
def test_resume_audits_new_snapshot_and_preserves_errors(
    cache: tuple[set[str], Row],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    radar_exit: int,
    all_radar: bool,
    observations: str,
    expected: int,
) -> None:
    available, _ = cache
    calls = []
    public = {"status": observations}

    def radar(args: list[str]) -> int:
        assert (tmp_path / "reservations_v1.json").is_file()
        assert args == ["--all", "--range-download"]
        if all_radar:
            available.update(("B", "C", "D"))
        calls.append("radar")
        return radar_exit

    def optical(area: str, *, download: bool) -> None:
        assert area == "region" and download
        calls.append("optical")

    def navigation(*inputs: str, download: bool) -> Row:
        assert inputs == ("region",) and download
        calls.append("navigation")
        return public

    def observe(key: str) -> Row:
        assert key == p.digest(public)
        calls.append("audit")
        return public

    monkeypatch.setattr(p.vv, "main", radar)
    monkeypatch.setattr(p.obs, "_inputs", lambda: ("region",))
    monkeypatch.setattr(p.obs, "_context", optical)
    monkeypatch.setattr(p.obs, "run", navigation)
    monkeypatch.setattr(p, "_observations", observe)
    assert p.main(["--resume-download"]) == expected
    assert calls == ["radar", "optical", "navigation", "audit"]
    (receipt,) = (tmp_path / "runs").glob("*/public_summary.json")
    assert p.run(verify=receipt)["observation_run"] == p.digest(public)
    assert calls[-2:] == ["audit", "audit"]


def test_resume_invalid_lock_aborts_before_network(
    cache: tuple[set[str], Row], tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    (tmp_path / "reservations_v1.json").write_text("{}")
    monkeypatch.setattr(p.vv, "main", lambda *_: pytest.fail("Unexpected download"))
    assert p.main(["--resume-download"]) == 1
    with pytest.raises(ValueError, match="offline"):
        p.obs.run({}, {}, {}, [], [], download=True, verify=tmp_path / "receipt")


@pytest.mark.parametrize(
    "fault,code",
    [
        ("radar", 2),
        ("navigation", 2),
        ("optical", 2),
        ("hh", 1),
        ("changed", 1),
        ("ok", 0),
    ],
)
def test_finalization_exports_only_a_complete_offline_run(
    cache: tuple[set[str], Row],
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    fault: str,
    code: int,
) -> None:
    available, _ = cache
    monkeypatch.setattr(p, "EVIDENCE", tmp_path)
    monkeypatch.setattr(p.vv, "OUTPUT", tmp_path / "vv")
    for row in rows():
        group = row["group"]
        if fault == "radar" and group == "D":
            continue
        directory = p.vv.OUTPUT / group
        directory.mkdir(parents=True)
        (directory / "public_summary.json").write_text("{}")
        if fault != "changed" or group != "D":
            available.add(group)
    observations = {
        "status": "partial" if fault == "navigation" else "screened",
        "missing_inputs": ["day.csv"] if fault == "navigation" else [],
        "amundsen": {
            "intervals_screened": 5 if fault == "navigation" else 6,
            "intervals_planned": 6,
        },
        "survey_context": {
            "optical_queries_executed": 47 if fault == "optical" else 48,
            "optical_queries_prepared": 48,
        },
    }
    monkeypatch.setattr(p.obs, "_inputs", lambda: ())
    monkeypatch.setattr(p.obs, "run", lambda: observations)
    monkeypatch.setattr(p, "_observations", lambda key: observations)
    monkeypatch.setattr(p, "HH_SHA", p.digest({"acquisitions_reused": 1}))

    def replay(*, verify: bool) -> Row:
        assert verify and code != 2
        return {} if fault == "hh" else {"acquisitions_reused": 1}

    monkeypatch.setattr(p.hh, "run", replay)
    assert p.main(["--finalize"]) == code
    receipt = tmp_path / "phase5_complete.json"
    observation_file = tmp_path / "phase5_observations_complete.json"
    assert receipt.exists() == observation_file.exists() == (code == 0)
    if code == 0:
        assert p.run(verify=receipt)["observation_run"] == p.digest(observations)
        assert p.main(["--finalize"]) == 0
        receipt.write_bytes(b"existing")
        assert p.main(["--finalize"]) == 1
        assert receipt.read_bytes() == b"existing"
