"""Synthetic Gate 2 controls. No external archives or private rosters needed."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from agents import phase9a, phase9d
from agents import phase9d_acquire as acq
from agents import phase9d_counts as stats
from agents import phase9d_run as run
from agents import phase9d_windows as windows
from agents.artifacts import digest
from agents.navigation_measurements import Measurement
from agents.public_navigation import _json

Row = dict[str, Any]
ENTRY = dict(
    token="anonymous", window=[10, 20, 512, 512], forecast=dict(target=[266.25, 276])
)
REQ = ("prefix", Measurement("measurement/iw-hh.tiff", 100, "a" * 32), 12, 4)


def peak(x: int, reason: str = "dual", hh: float = 10.0) -> Row:
    return dict(
        xy=[x, 256],
        reason=reason,
        hh_contrast_3_db=hh,
        strict=reason == "dual" and hh > phase9a.HH_CUTOFF_DB,
    )


def ranking(*peaks: Row) -> Row:
    ref = [
        dict(
            xy=p["xy"],
            reason=p["reason"],
            hv_margin_db=2,
            hv_threshold_db=-12,
            hv_background_db=-21,
        )
        for p in peaks
    ]
    return dict(
        rule=phase9a.RULE,
        hh_cutoff_db=phase9a.HH_CUTOFF_DB,
        reference=dict(rows=ref),
        rows=list(peaks),
        strict_xy=[p["xy"] for p in peaks if p["strict"]],
        priority_xy=[p["xy"] for p in peaks if p["reason"] != "defer"],
    )


def case(i: int, *peaks: Row) -> Row:
    return dict(
        ship=f"synthetic{i}",
        orbit=str(i % 5),
        size_bin="5to14",
        transceiver="B",
        season="apr_sep",
        permit_corroborated="uncorroborated",
        subregion="other_in_box",
        failure=None,
        result=windows.compare(ENTRY, ranking(*peaks)),
    )


def test_inclusive_fractional_target_and_ambiguity() -> None:
    at_boundary = dict(ENTRY, forecast=dict(target=[266, 276]))
    match = windows.compare(at_boundary, ranking(peak(266)))
    assert match["strict"]["100"] == 1
    assert case(1, peak(246))["result"]["strict"]["100"] == 0
    group = stats.group([case(1, peak(256), peak(266), peak(250, "hh_only"))])
    assert group["primary"]["hits"]["strict"] == 1
    assert group["primary"]["ambiguous"]["strict"] == 1
    assert group["contrasts"]["retained"]["hv_peak_db"] == [11] * 5


def test_loss_attribution_and_failures() -> None:
    one = case(1, peak(256, "dual", phase9a.HH_CUTOFF_DB), peak(255, "hh_only"))
    two = case(2, peak(252, "strong_hv"), peak(253, "hh_only"))
    three = case(3, peak(256, "defer"))
    bad = dict(case(4), result=None, failure="short_read")
    out = stats.aggregate([one, two, three, bad])
    group = out["bins"]["under25"]
    assert group["trigger_combinations"] == {"hh_only+strong_hv": 1}
    assert group["losses"] == dict(contrast=1, dual_trigger=1)
    assert group["primary"]["hits"] == dict(raw=3, priority=2, strict=0)
    assert group["scored"] == 3 and group["planned"] == 4
    assert out["bins"]["50plus"]["primary"]["retention"] is None
    assert out["diagnostics"]["season"]["oct_mar"]["scored"] == 0
    assert "synthetic" not in _json(out).decode()
    with pytest.raises(ValueError, match="Repeated"):
        stats.aggregate([one, one])


def test_cluster_bootstrap_and_leave_out() -> None:
    good = case(1, peak(256))
    lost = case(2, peak(256, "hh_only"))
    rows = [
        dict(good if i % 5 else lost, orbit=str(i % 5), ship=str(i)) for i in range(20)
    ]
    m = stats.metric(rows, "retention")
    assert m["rate"] == 0.8 and m["passes"] == 5
    assert m["leave_one_pass_out"] == [0.75, 1.0]
    assert m["bootstrap_lower_95"] == 0.4
    assert stats.decision(m, 0.01) == "material_loss"
    assert stats.metric(rows[1:5], "strict")["bootstrap_95"] is None
    assert stats.metric(rows, "raw")["bootstrap_95"] is None
    assert stats.metric(rows, "retention") == m
    assert stats.decision(stats.metric(rows[:-1], "retention"), 0.01) == "underpowered"


def test_power_counts_only_priority_bearing_passes() -> None:
    rows = [dict(case(1, peak(256)), orbit=str(i % 4)) for i in range(20)] + [case(4)]
    m = stats.metric(rows, "retention")
    assert m["passes"] == 4
    assert stats.decision(m, 0.01) == "underpowered"
    m.update(
        passes=5, rate=0.85, bootstrap_lower_95=0.75, leave_one_pass_out=[0.75, 1.0]
    )
    assert stats.decision(m, 0.05) == "high_retention"
    assert stats.decision(m, 0.051) == "inconclusive"
    assert stats.decision(dict(m, bootstrap_lower_95=None), 0.01) == "inconclusive"
    assert (
        stats.decision(dict(m, leave_one_pass_out=[0.74, 1]), 0.01) == "material_loss"
    )


def test_changed_order_or_threshold_is_rejected() -> None:
    ranked = ranking(peak(255), peak(257))
    ranked["strict_xy"].reverse()
    with pytest.raises(ValueError, match="order"):
        windows.compare(ENTRY, ranked)
    fake = dict(peak(256, "hh_only"), strict=True)
    with pytest.raises(ValueError, match="subset"):
        windows.compare(ENTRY, ranking(fake))


def test_reserve_refused_even_with_consistent_counts(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(phase9d, "outline", lambda entries: {})
    private = dict(
        entries=[dict(orbit="held")],
        selected_orbits=["selected"],
        reserve_orbits=["held"],
    )
    public = dict(
        roster_sha256=digest(private),
        layout={},
        clearance=dict(
            selected_orbits=1,
            unopened_reserve_orbits=1,
            unopened_reserve_sha256=digest(["held"]),
        ),
    )
    with pytest.raises(ValueError, match="reserve"):
        acq.validate(private, public)


def test_mark_before_read_and_detect_tampering(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    root = tmp_path / "run"
    monkeypatch.setattr(acq, "RUN", root)
    monkeypatch.setattr(acq, "MANIFEST", root / "acquisition.json")
    monkeypatch.setattr(acq, "START", root / "start.json")
    monkeypatch.setattr(acq, "plan", lambda: dict(registered_utc="2000"))
    monkeypatch.setattr(phase9d, "verify", lambda **kwargs: acq.APPROVED)
    monkeypatch.setattr(phase9d, "requests", lambda _: dict(a=REQ))
    entry = dict(
        candidate=dict(product_id="scene", acquisition_group="group"),
        token="first",
        lon=0,
        lat=0,
        orbit="pass",
        plan=dict(HH=dict(bound_m=3, storage_xywh=[0, 0, 2, 2])),
    )
    entries = [entry, dict(entry, token="second")]
    monkeypatch.setattr(acq, "roster", lambda: entries)
    calls = []

    def fake(*args: Any) -> bytes:
        assert len(phase9d._load(root / "exposed/scene.json")["windows"]) == 2
        calls.append(args)
        return b"tile"

    monkeypatch.setattr(acq, "_range", fake)
    with pytest.raises(ValueError, match="approved"):
        acq.acquire("wrong")
    acq.acquire(acq.APPROVED)
    with pytest.raises(ValueError, match="unopened"):
        acq.acquire(acq.APPROVED)
    assert calls == [REQ]
    (root / "tiles/a.bin").write_bytes(b"edit")
    with pytest.raises(ValueError, match="Changed cached tile"):
        acq.check(entries)


def test_integrity_mismatch_halts(monkeypatch: pytest.MonkeyPatch) -> None:
    def transport(*args: Any) -> bytes:
        raise OSError

    def drift(*args: Any) -> bytes:
        raise ValueError("Changed ETag")

    monkeypatch.setattr(acq, "_range", transport)
    assert acq._fetch("a", REQ) == dict(failure="transport")
    monkeypatch.setattr(acq, "_range", drift)
    with pytest.raises(ValueError, match="ETag"):
        acq._fetch("a", REQ)


def test_replay_never_reranks(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(run, "SCORES", tmp_path)
    monkeypatch.setattr(windows, "decode", lambda *_: (None, {}))
    monkeypatch.setattr(run, "rank", lambda _: ranking(peak(256)))
    saved = run.visit(ENTRY, {}, score=True)
    monkeypatch.setattr(run, "rank", lambda _: pytest.fail("redetection"))
    assert run.visit(ENTRY, {}, score=False) == saved
    monkeypatch.setattr(windows, "decode", lambda *_: (None, {"changed": True}))
    with pytest.raises(ValueError, match="differs"):
        run.visit(ENTRY, {}, score=False)


def test_published_gate2_bound_to_approved_plan_and_private_keys_absent() -> None:
    report = run.verify()
    assert (
        digest(report)
        == "dee7bf1aee6c4a6e1b74e63e7b67e1d5d0090c0d5b0c67ff9b4cd920e33faf42"
    )
    assert report["plan_sha256"] == acq.APPROVED
    assert report["acquired_bytes"] == 312_512_460
    assert report["attempted_ranges"] == report["acquired_ranges"] == 372
    assert report["exposed_orbits"] == 11
    assert report["exposed_products"] == 21
    groups = report["bins"]
    assert groups["all"]["planned"] == report["exposed_windows"] == 88
    for group in groups.values():
        for mode, metric in group["metrics"].items():
            num = metric["hits"]
            den = metric["denominator"]
            assert metric["rate"] == (num / den if den else None)
            if metric["passes"] < 5 or num in (0, den):
                assert metric["bootstrap_95"] is None
                assert metric["bootstrap_lower_95"] is None
            if mode != "retention":
                assert den == group["scored"]
                assert num == group["primary"]["hits"][mode]
        eligible = group["metrics"]["retention"]
        assert (group["adequacy"] == "adequately_powered") == (
            eligible["passes"] >= 5 and eligible["denominator"] >= 20
        )
    for band, parts in (
        ("all", ("5to14", "15to24", "25to49", "50plus")),
        ("under25", ("5to14", "15to24")),
    ):
        for mode in stats.MODES:
            for radius in stats.RADII:
                hits = sum(
                    groups[k]["by_radius_m"][radius]["hits"][mode] for k in parts
                )
                assert groups[band]["by_radius_m"][radius]["hits"][mode] == hits
    for groups_for_key in report["diagnostics"].values():
        assert sum(v["planned"] for v in groups_for_key.values()) == 88
        for key in ("dual_trigger", "contrast"):
            assert (
                sum(v["losses"][key] for v in groups_for_key.values())
                == groups["all"]["losses"][key]
            )
    body = run.REPORT.read_text(encoding="utf8")
    for key in (
        "mmsi",
        "ship",
        "token",
        "vessel_name",
        "product_id",
        "product_name",
        "lon",
        "lat",
        "orbit",
        "xy",
        "start_utc",
        "storage_xywh",
        "ranking",
    ):
        assert f'"{key}":' not in body


def test_changed_published_results_refused(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    changed = phase9d._load(run.REPORT)
    changed["report"]["automatic_promotion"] = True
    file = tmp_path / "edited.json"
    file.write_bytes(_json(changed))
    monkeypatch.setattr(run, "REPORT", file)
    with pytest.raises(ValueError, match="digest"):
        run.verify()
    changed["report_sha256"] = digest(changed["report"])
    file.write_bytes(_json(changed))
    with pytest.raises(ValueError, match="scope"):
        run.verify()
