"""Freeze, approval gate and a complete synthetic run. No network, no real image."""

import csv
import hashlib
import io
import json
import shutil
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import CodeType
from typing import Any

import numpy as np
import pytest

from agents import navigation_intake as intake
from agents import phase8a_r2r as r2r
from agents import phase8f as study
from agents import phase8f_score as scoring
from agents import phase8f_sources as sources
from agents.phase8f_forecast import forecast
from tests.unit.phase8f_data import DT, Scene, write

Row = dict[str, Any]
MATCHING = study.versions() == study.VERSIONS
T0 = datetime(2021, 9, 16, 10, 17, 30, tzinfo=UTC)


@pytest.mark.skipif(not MATCHING, reason="CI frozen numeric environment")
def test_committed_seal() -> None:
    seal = study.lock()
    saved = json.loads(study.SEAL.read_bytes())
    assert saved["imagery_opened"] is False
    assert saved["cohort"]["counts"]["selected"] >= scoring.RULES["minimum_passes"]
    # Aggregates only: nothing that locates or names a single pass.
    text = study.SEAL.read_text().lower()
    assert not any(k in text for k in ("s1a_", "s1b_", "s1c_", "s1d_", "midpoint"))
    assert '"lat"' not in text and '"lon"' not in text
    assert len(seal) == 64


def test_any_code_change_breaks_the_seal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    study.lock()
    body = json.loads(study.SEAL.read_bytes())
    body["analysis"]["gate_m"] = 200
    path = tmp_path / "seal.json"
    path.write_bytes(sources.encode(body))
    monkeypatch.setattr(study, "SEAL", path)
    with pytest.raises(ValueError, match="drift"):
        study.lock()


def stamps(offset: float, n: int = 8) -> list[tuple[datetime, float, float]]:
    return [
        (T0 + timedelta(seconds=i + offset), -57 + 0.001 * (i + offset), 65.0)
        for i in range(n)
    ]


def test_fractional_fixes_move_onto_whole_seconds() -> None:
    wanted = [T0 + timedelta(seconds=i) for i in range(1, 7)]
    fixes = sources.resample(stamps(0.43), wanted)
    assert list(fixes) == wanted
    for i, t in enumerate(wanted, 1):
        assert fixes[t]["lon"] == pytest.approx(-57 + 0.001 * i)
    assert sources.resample(stamps(0), wanted)[wanted[0]]["lon"] == pytest.approx(
        -56.999
    )


def test_gaps_are_never_filled() -> None:
    raw = stamps(0.43)
    del raw[3]
    wanted = [T0 + timedelta(seconds=i) for i in range(9)]
    fixes = sources.resample(raw, wanted)
    # Before the first fix, after the last, and beside the missing one.
    assert [i for i, t in enumerate(wanted) if t not in fixes] == [0, 3, 4, 8]
    with pytest.raises(ValueError, match="Unordered"):
        sources.resample(raw[::-1], wanted)


def test_r2r_reader_keeps_only_gps_quality() -> None:
    out = io.StringIO()
    out.write("#comment\n")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(r2r._HEADER_BEST)
    for i, (t, lon, lat) in enumerate(stamps(0.43)):
        quality = "0" if i == 2 else "2"
        writer.writerow(
            [t.isoformat().replace("+00:00", "Z"), lon, lat, quality, 9, 1, 20, 3, 4]
        )
    lines = out.getvalue().splitlines()
    rows = list(sources.r2r_rows(lines, [T0 + timedelta(seconds=3)]))
    assert [round((r[0] - T0).total_seconds(), 2) for r in rows] == [
        1.43,
        3.43,
        4.43,
        5.43,
    ]
    with pytest.raises(ValueError, match="columns"):
        list(sources.r2r_rows(lines[2:], [T0]))


def lead(i: int, ship: str, voyage: str, lat: float) -> Row:
    return {"product": f"p{i}", "ship": ship, "voyage": voyage, "lon": 0.0, "lat": lat}


def test_selection_rule() -> None:
    rows = [lead(i, "a", f"a{i % 2}", 64 + i) for i in range(20)]
    rows += [lead(20 + i, "b", "b0", 64.5 + i) for i in range(3)]
    kept = sources.choose(rows)
    assert kept == sources.choose(rows[::-1])
    assert sum(r["ship"] == "a" for r in kept) == sources.RULES["ship_cap"]
    assert sum(r["ship"] == "b" for r in kept) == 3
    assert {r["ship"] for r in kept[:2]} == {"a", "b"}
    voyages = [r["voyage"] for r in kept if r["ship"] == "a"]
    assert voyages.count("a0") == voyages.count("a1") == 6
    near = [lead(1, "a", "a0", 70), lead(2, "b", "b0", 70.3), lead(3, "c", "c0", 71)]
    assert len(sources.choose(near)) == 2
    assert sources.choose([]) == []


def pass_row(folder: Path, i: int, miss: bool = False) -> Row:
    """One synthetic pass: archive files on disk and its frozen roster row."""
    scene = Scene(-20 + i, 70 + 3 * i, 200 if i % 2 else -20, 3073, 1024)
    spot = 1500.0, 1540.0
    p = scene.ground(spot[1], spot[0])
    epoch = spot[1] * DT
    fixes = scene.fixes(p, np.zeros(3), epoch)
    hit = scene.hit() | {
        "acquisition_group": f"S1A_055090_06B6A{i}",
        "product_id": f"00000000-0000-4000-8000-00000000000{i}",
    }
    source = folder / hit["acquisition_group"]
    write(source, scene, (spot[0] + (90 if miss else 0), spot[1]), i)
    files = {
        f.relative_to(source).as_posix(): f.read_bytes()
        for f in source.rglob("*")
        if f.is_file()
    }
    xml = [files[f"annotation/iw-{b}.xml"] for b in ("hh", "hv")]
    result = forecast(hit, fixes, (xml[0], xml[1]), 0.0)
    x, y = (round(v) - 256 for v in result["target"])
    return {
        "ship": f"ship{i}",
        "voyage": f"v{i}",
        "product": f"p{i}",
        "candidate": hit,
        "forecast": result | {"window": [x, y, 512, 512]},
        "archive": {
            "prefix": hit["acquisition_group"] + "/",
            "listing": {
                k: [len(v), hashlib.md5(v, usedforsecurity=False).hexdigest()]
                for k, v in files.items()
            },
            "annotation_sha256": {
                k: study.sha(v) for k, v in files.items() if k.startswith("annotation/")
            },
        },
        "source": {"sha256": "0" * 64},
        "shore_m": 20000,
        "ice": False,
    }


@pytest.fixture
def frozen(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Row:
    """A sealed three-pass study: two ships in place, one 900 m away."""
    remote, root, cache = (tmp_path / k for k in ("remote", "root", "cache"))
    root.mkdir()
    rows = [pass_row(remote, i, miss=i == 2) for i in range(3)]
    for r in rows:
        r |= {"selected": True, "status": "eligible"}
    sources.save(root / "roster.json", study.roster(rows))
    monkeypatch.setattr(study, "SEAL", tmp_path / "seal.json")
    monkeypatch.setattr(study, "VERSIONS", study.versions())
    seal = study.lock(rows)

    def stage(folder: Path, prefix: str, item: Any, source: None) -> None:
        path = folder / item.filename
        path.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(remote / prefix / item.filename, path)

    monkeypatch.setattr(intake, "_stage", stage)
    monkeypatch.setattr(study, "MIN_FREE", 0)
    return {"root": root, "cache": cache, "seal": seal, "remote": remote}


def approve(frozen: Row, seal: str | None = None) -> None:
    (frozen["root"] / "approval.json").write_text(
        json.dumps({"protocol": seal or frozen["seal"], "imagery_approved": True})
    )


def test_no_imagery_without_exact_approval(
    frozen: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: object, **kwargs: object) -> None:
        raise AssertionError("imagery touched")

    monkeypatch.setattr(intake, "_stage", forbidden)
    monkeypatch.setattr(study, "decode", forbidden)
    for step in (study.fetch, study.score):
        with pytest.raises(ValueError, match="not approved"):
            step(frozen["root"], frozen["cache"])
    approve(frozen, "0" * 64)
    for step in (study.fetch, study.score):
        with pytest.raises(ValueError, match="different protocol"):
            step(frozen["root"], frozen["cache"])
    assert not frozen["cache"].exists()


def test_run_finds_ships_and_reports_the_miss(
    frozen: Row, capsys: pytest.CaptureFixture[str]
) -> None:
    root, cache = frozen["root"], frozen["cache"]
    approve(frozen)
    used: set[str] = set()
    monitor, tool = sys.monitoring, sys.monitoring.PROFILER_ID

    def start(code: CodeType, offset: int) -> object:
        path = Path(code.co_filename)
        if path.parent.name == "agents" and code.co_name != "<module>":
            used.add(path.stem)
        return monitor.DISABLE

    monitor.use_tool_id(tool, "modules")
    monitor.register_callback(tool, monitor.events.PY_START, start)
    monitor.set_events(tool, monitor.events.PY_START)
    try:
        study.fetch(root, cache, keep=False)
        summary = study.score(root, cache)
    finally:
        monitor.set_events(tool, 0)
        monitor.free_tool_id(tool)
    assert not list(cache.rglob("*.tiff"))
    assert "listed" not in capsys.readouterr().out
    assert summary["decision"] == "inconclusive" and summary["scored"] == 3
    assert (summary["listed"], summary["technical_failures"]) == (2, 0)
    private = json.loads((root / "result.json").read_bytes())["cases"]
    found = {c["product"]: c["result"]["ranked"]["nearest_m"] for c in private}
    assert found["p0"] < 20 and found["p1"] < 20 and found["p2"] > 500
    assert {"phase75", "phase8f_score"} <= used <= set(study.MODULES)
    with pytest.raises(ValueError, match="Already scored"):
        study.fetch(root, cache)


def test_score_needs_every_pass_and_unchanged_crops(frozen: Row) -> None:
    root, cache = frozen["root"], frozen["cache"]
    approve(frozen)
    with pytest.raises(ValueError, match="Every pass"):
        study.score(root, cache)
    study.fetch(root, cache)
    crop = next((root / "crops").glob("*.npy"))
    crop.write_bytes(crop.read_bytes()[:-4] + b"\0\0\0\0")
    with pytest.raises(ValueError, match="Changed crop"):
        study.score(root, cache)
    assert not (root / "result.json").exists()


def test_unavailable_source_stops_unless_closed(
    frozen: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, cache = frozen["root"], frozen["cache"]
    approve(frozen)
    path = frozen["remote"] / "S1A_055090_06B6A1/measurement/iw-hv.tiff"
    path.write_bytes(path.read_bytes()[:-2] + b"\1\1")
    with pytest.raises(ValueError, match="MD5"):
        study.fetch(root, cache)
    assert len(list((root / "crops").glob("*.json"))) == 1
    with pytest.raises(ValueError, match="Unknown pass"):
        study.fetch(root, cache, close="S1A")
    # Closing another pass, or a full disk, never records this one as failed.
    with pytest.raises(ValueError, match="MD5"):
        study.fetch(root, cache, close="S1A_055090_06B6A2")
    with monkeypatch.context() as m:
        m.setattr(study, "MIN_FREE", 1 << 60)
        with pytest.raises(ValueError, match="low disk space"):
            study.fetch(root, cache, close="S1A_055090_06B6A1")
    assert len(list((root / "crops").glob("*.json"))) == 1
    study.fetch(root, cache, close="S1A_055090_06B6A1")
    summary = study.score(root, cache)
    assert (summary["passes"], summary["technical_failures"]) == (3, 1)


def test_changed_roster_is_refused(frozen: Row) -> None:
    path = frozen["root"] / "roster.json"
    rows = json.loads(path.read_bytes())
    rows[0]["forecast"]["target"][0] += 5
    path.write_bytes(sources.encode(rows))
    approve(frozen)
    with pytest.raises(ValueError, match="Changed roster"):
        study.fetch(frozen["root"], frozen["cache"])


def test_published_summary() -> None:
    path = study.SEAL.with_name("phase8f_summary.json")
    text = path.read_text(encoding="utf-8").lower()
    assert not any(
        k in text for k in ("s1a_", "s1b_", "s1c_", "s1d_", "midpoint", "http", ":/")
    )
    assert '"lat"' not in text and '"lon"' not in text and ":\\" not in text
    summary = json.loads(path.read_bytes())
    counts = json.loads(study.SEAL.read_bytes())["cohort"]["counts"]
    assert summary["schema"] == "phase8f.summary.v1"
    assert summary["protocol"] == study.lock()
    assert summary["automatic_promotion"] is False
    assert summary["labels_admitted"] == 0
    assert summary["passes"] == counts["selected"] == 29
    assert summary["scored"] + summary["technical_failures"] == summary["passes"]
    assert summary["technical_failures"] == 0
    assert summary["decision"] == "supported"
    assert summary["enough_data"] is True and all(summary["tests"].values())
    assert summary["listed"] == summary["detected"] == summary["scored"]
    assert summary["dropped_by_ranking"] == 0
    assert summary["lower_bound_95"] == scoring.lower_bound(
        summary["scored"], summary["listed"]
    )
    assert {r["ship"]: r["scored"] for r in summary["by_ship"]} == counts["by_ship"]
    assert {r["voyage"]: r["scored"] for r in summary["by_voyage"]} == counts[
        "by_voyage"
    ]
    assert {r["pass"]: r["scored"] for r in summary["by_pass"]} == counts["by_pass"]
    assert next(r["scored"] for r in summary["by_ice"] if r["ice"]) == counts["ice"]
    assert (
        next(r["scored"] for r in summary["by_near_shore"] if r["near_shore"])
        == counts["near_shore"]
    )
    assert (
        next(r["scored"] for r in summary["by_under_way"] if r["under_way"])
        == counts["under_way"]
    )
    for key in (
        "by_ship",
        "by_voyage",
        "by_ice",
        "by_near_shore",
        "by_under_way",
        "by_ship_in_v7_v8",
        "by_pass",
    ):
        rows = summary[key]
        assert sum(r["scored"] for r in rows) == summary["scored"]
        assert sum(r["listed"] for r in rows) == summary["listed"]
        assert sum(r["detected"] for r in rows) == summary["detected"]
