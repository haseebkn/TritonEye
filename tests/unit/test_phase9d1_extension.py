"""Synthetic extension controls. Public evidence checks need no private inputs."""

from __future__ import annotations

from datetime import date, timedelta
from pathlib import Path
from typing import Any

import pytest

from agents import phase9d, phase9d_acquire, phase9d_run, phase9d_sources
from agents import phase9d1_extension as ext
from agents import phase9d1_extension_freeze as freeze
from agents import phase9d1_extension_run as run
from agents import phase9d1_margin as margin
from agents.artifacts import REPO_ROOT, digest
from agents.navigation_measurements import Measurement

Row = dict[str, Any]


def test_partition_replays_original_hash_order() -> None:
    names = [f"synthetic-{i}" for i in range(89)]
    days = {
        n: (date(2000, 4, 1) + timedelta(days=i if i < 56 else 200 + i)).isoformat()
        for i, n in enumerate(names)
    }
    reserve, old = names[:69], names[69:]
    split = ext.partition(reserve, old, days)
    expected = sorted(
        names[:56], key=lambda o: digest(["phase9d.v1", "pass", "apr_sep", o])
    )
    assert split["development"] == expected[:16]
    assert split["sealed_apr_sep"] == expected[16:]
    assert set(split["sealed_oct_mar"]) == set(names[56:69])
    assert ext.partition(reserve[::-1], old, days) == split
    with pytest.raises(ValueError, match="overlap"):
        ext.partition(old[:1] + reserve[1:], old, days)
    with pytest.raises(ValueError, match="day"):
        ext.partition(reserve, old, {**days, names[1]: days[names[0]]})
    with pytest.raises(ValueError, match="season|Season"):
        ext.partition(reserve, old, {**days, names[1]: "2002-02-01"})


def test_public_partition() -> None:
    info = phase9d._load(ext.PUBLIC)
    assert digest(info) == freeze.ALLOCATION
    original = phase9d._load(phase9d.PUBLIC)["plan"]["clearance"]
    assert info["original_reserve_sha256"] == original["unopened_reserve_sha256"]
    assert info["development_orbits"] == 16
    assert info["sealed_apr_sep"] == 40 and info["sealed_oct_mar"] == 13
    assert info["unopened_reserve_orbits"] == 53


def test_roster_rejects_contamination(monkeypatch: pytest.MonkeyPatch) -> None:
    previous = [dict(orbit="old", ship="old")]
    with pytest.raises(ValueError):
        freeze.check_entries([dict(orbit="open", ship="old")], previous, {"open"})
    with pytest.raises(ValueError):
        freeze.check_entries([dict(orbit="sealed", ship="fresh")], previous, {"open"})
    monkeypatch.setattr(phase9d, "requests", lambda rows: {"repeated": None})
    with pytest.raises(ValueError):
        freeze.check_entries([dict(orbit="open", ship="fresh")], previous, {"open"})


def test_cache_restores_original_paths(monkeypatch: pytest.MonkeyPatch) -> None:
    before = phase9d_sources.ROOT, phase9d_run.SCORES
    monkeypatch.setattr(ext, "ROOT", REPO_ROOT / "absent-synthetic-root")
    monkeypatch.setattr(ext, "META", ext.ROOT / "metadata")
    with pytest.raises(RuntimeError), run.cache():
        assert phase9d_sources.ROOT == ext.META and phase9d_run.SCORES == run.SCORES
        raise RuntimeError
    assert (phase9d_sources.ROOT, phase9d_run.SCORES) == before


def test_fractional_boundary_multiple_peaks(monkeypatch: pytest.MonkeyPatch) -> None:
    entry: Row = dict(
        orbit="a",
        size_bin="5to14",
        forecast=dict(target=[21.5, 34]),
        window=[12, 22, 512, 512],
    )
    item: Row = dict(failure=None, ranking={}, result={"priority": {"100": 2}})
    peak = margin.Peak(False, frozenset({"85", "single"}), "hv", 2.0)
    hh = margin.Peak(False, peak.starts, "hh", -3.0)
    base = margin.Peak(True, peak.starts, "dual", 0.0)
    monkeypatch.setattr(
        margin,
        "ranked_peaks",
        lambda ranked: [((20, 12), base), ((10, 12), peak), ((9, 12), hh)],
    )
    row = run.case(entry, item)
    assert row["hits"] == [False, True, True]
    assert run.subset([row])["retained"] == {"0": 0, "2": 1, "20": 1}
    entry["forecast"]["target"][0] = 22
    with pytest.raises(ValueError, match="proximity"):
        run.case(entry, item)
    item["result"]["priority"]["100"] = 3
    assert run.case(entry, item)["hits"] == [True, True, True]


def test_small_forecasts_and_cluster_screen() -> None:
    rows = [
        dict(
            orbit=orbit,
            size="5to14",
            failure=None,
            priority=True,
            hits=[False, True, True],
            families={"hv"},
        )
        for orbit in ("a", "b", "c", "c")
    ]
    failed = dict(orbit="d", size="15to24", failure="transport")
    unmatched = dict(
        orbit="e", size="15to24", failure=None, priority=False, hits=[False] * 3
    )
    big = dict(rows[0], size="50plus")
    counts = run.aggregate([*rows, failed, unmatched, big])
    assert counts["under25"] == dict(
        planned=6, failed=1, scored=5, priority=4, retained={"0": 0, "2": 4, "20": 4}
    )
    assert counts["overall"]["priority"] == 5
    assert counts["retention"]["2"]["passes"] == 3
    assert counts["retention"]["2"]["fewer_than_20"]
    assert counts["gains"]["hv_over_base"]["verdict"] == "repeats"
    assert run.gain([*rows, rows[-1]], 1, "hv")["verdict"] == "did_not_repeat"
    assert run.gain(rows[:2], 1, "hv")["verdict"] == "untested"


def test_no_reference_matches() -> None:
    summary = run.aggregate([])
    assert summary["retention"]["2"]["rate"] is None
    assert summary["retention"]["2"]["bounds_unavailable"]
    assert summary["gains"]["hh_over_hv"]["verdict"] == "untested"


def test_ranges_marked_before_read_and_verified(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "synthetic"
    monkeypatch.setattr(run, "RUN", root)
    monkeypatch.setattr(run, "START", root / "start.json")
    monkeypatch.setattr(run, "MANIFEST", root / "acquisition.json")
    monkeypatch.setattr(run, "SCORES", root / "scores")
    monkeypatch.setattr(phase9d_acquire, "RUN", root)
    entry = dict(
        orbit="a",
        token="b",
        lon=0,
        lat=0,
        candidate=dict(product_id="p", acquisition_group="a"),
        plan={"HH": dict(storage_xywh=[1, 2, 3, 4], bound_m=5)},
    )
    request = ("test", Measurement("data", 100, "etag"), 7, 3)
    monkeypatch.setattr(phase9d, "requests", lambda entries: {"key": request})
    reads = []

    def read(*args: Any) -> bytes:
        assert args == request
        marker = phase9d._load(root / "exposed/p.json")
        assert marker["plan_sha256"] == "synthetic" and marker["exposed"]
        reads.append(args)
        return b"abc"

    monkeypatch.setattr(phase9d_acquire, "_range", read)
    run.acquire([entry], "synthetic")
    run.fetch("key", request)
    assert len(reads) == 1
    with pytest.raises(ValueError, match="closed"):
        run.acquire([entry], "synthetic")
    with pytest.raises(ValueError, match="exposure"):
        run.check([entry], "other")
    (root / "tiles/key.bin").write_bytes(b"abd")
    with pytest.raises(ValueError, match="tile"):
        run.check([entry], "synthetic")


def test_public_report_and_changed_conclusions() -> None:
    report = run.verify()
    frozen = phase9d._load(freeze.PUBLIC)["plan"]
    assert report["overall"]["planned"] == 78
    assert report["under25"]["planned"] == 31
    assert frozen["layout"]["distinct_orbits"] == 9
    assert frozen["layout"]["ranges"] == 346
    assert frozen["binding"]["allocation_sha256"] == freeze.ALLOCATION
    assert (
        report["plan_sha256"]
        == "146563aa94248235104d1c564416ef0bd820f5d0a875635c72c88d3955396dc7"
    )
    assert (
        digest(report)
        == "ded909f364c7ff20c36221636df5b718050a76f9be91a6f2df467e8e19c5b09b"
    )
    with pytest.raises(ValueError, match="scope"):
        run.validate(dict(report, independent_testing=True), frozen)
    report["retention"]["2"]["fewer_than_20"] = not report["retention"]["2"][
        "fewer_than_20"
    ]
    with pytest.raises(ValueError, match="Retention"):
        run.validate(report, frozen)
