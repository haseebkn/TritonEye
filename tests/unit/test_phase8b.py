"""Synthetic protocol checks. Do not open any real review, array or prediction."""

import json
from collections import Counter
from pathlib import Path
from typing import Any

import pytest

from agents import phase8b as run
from agents import phase8b_score as score

Row = dict[str, Any]


def peak(x: int, reason: str = "dual", keep: object = True) -> Row:
    return dict(xy=[x, 100], reason=reason, priority=keep)


def observation(x: int, label: str = score.PRIMARY[0]) -> Row:
    return dict(
        object_id=str(x),
        center_xy=[x, 100],
        in_support=30 <= x <= 481,
        classification=label,
        confidence="low",
        evidence="3 dB",
        alternative="fixture",
    )


def review(*obs: Row) -> Row:
    return dict(coverage="full", verified_empty=None, objects=list(obs), limitations="")


def test_closed_gate_border_and_class_competition() -> None:
    rows = [peak(30), peak(200), peak(481)]
    c, objects = score.compare_window(
        rows,
        review(
            observation(29),
            observation(40),
            observation(190),
            observation(201, "Uncertain"),
            observation(470),
        ),
    )
    assert c["outside_support"] == 1
    assert c["priority_contested"] == 1
    assert [bool(o["matched"]) for o in objects] == [True, False, True, False]
    assert c["eligible"] == c["near_changed"] == 0


def test_swaps_are_paired_across_all_classes() -> None:
    rows = [peak(100, "supported_hv", False), peak(200, "defer"), peak(300)]
    c, _ = score.compare_window(
        rows,
        review(
            observation(100, score.ARTIFACT),
            observation(200, score.PRIMARY[1]),
            observation(300, "Uncertain"),
        ),
    )
    assert c["promoted"] == c["demoted"] == c["gains"] == 1
    assert c["eligible"] == c["near_eligible"] == c["assigned_changed"] == 2
    assert c["previous"] == c["priority"] == 2 and c["baseline"] == 3
    assert c["artifact_delta"] == -1 and c["losses"] == 0
    assert c["previous_to_priority/both/Uncertain"] == 1
    assert c["baseline_to_previous/loss/Possible vessel"] == 1
    c, _ = score.compare_window(
        rows, review(observation(100), observation(200, "Uncertain"))
    )
    assert c["probable_losses"] == c["losses"] == 1 and c["gains"] == 0


@pytest.mark.parametrize(
    "rows",
    [
        [peak(29)],
        [peak(482)],
        [peak(100), peak(100)],
        [peak(100, "defer")],
        [peak(100, "hh_only", False)],
        [peak(100, "unsupported")],
        [peak(100, keep=1)],
    ],
)
def test_invalid_queue(rows: list[Row]) -> None:
    with pytest.raises(ValueError):
        score.compare_window(rows, review())


def test_no_opportunity_when_budget_is_zero() -> None:
    c, _ = score.compare_window([peak(120, "defer", False)], review(observation(120)))
    assert c["pool"] == c["near_pool"] == 1 and c["eligible"] == c["near_eligible"] == 0
    assert c["priority_deferred"] == 1 and c["gains"] == 0


def passes(values: list[int]) -> list[Row]:
    return [
        dict(
            vessel=str(i),
            voyage="a",
            counts=Counter(gains=max(v, 0), losses=max(-v, 0)),
        )
        for i, v in enumerate(values)
    ]


def test_exact_sign_flip_and_no_automatic_promotion() -> None:
    r = score.paired(passes([2] * 5 + [0, 0]))
    assert r["decision"] == "eligible_for_independent_replication"
    assert r["one_sided_sign_flip"] == dict(tail=4, assignments=128, p=1 / 32)
    assert r["informative_passes"] == r["informative_voyages"] == 5


@pytest.mark.parametrize("values", [[0] * 7, [3] * 4 + [0] * 3, [2] * 4 + [1, 0, 0]])
def test_insufficient_discordance(values: list[int]) -> None:
    assert score.paired(passes(values))["decision"] == "inconclusive"


@pytest.mark.parametrize("key", ["track_losses", "artifact_delta", "probable_losses"])
def test_guard_veto(key: str) -> None:
    data = passes([4] * 7)
    data[0]["counts"][key] = 1
    assert score.paired(data)["decision"] == "retain_reference"


def test_equal_vessel_weight_and_leave_one_out() -> None:
    data = passes([2, -1, 0])
    r = score.paired(data + [data[0]] * 7)
    assert r["vessel_balanced_net_per_pass"] == pytest.approx(1 / 3)
    assert r["leave_one_vessel_out"]["0"] == -0.5
    assert not r["guards"]["positive_each_omission"]


def forecast() -> Row:
    return dict(
        primary_radius_m=100,
        sensitivity_radii_m=[50, 150, 250],
        timing=dict(pixel=100, line=95),
        prediction=dict(
            primary_half_window_s=5,
            models=[dict(velocity_half_window_s=5, shift_rows=5)],
        ),
    )


@pytest.fixture
def shore(monkeypatch: pytest.MonkeyPatch) -> None:
    module = score.previous.hh.shore
    monkeypatch.setattr(module, "locate", lambda xml, y, x: (x, y))
    monkeypatch.setattr(
        module, "screen_points", lambda points: [dict(keep=x != 99) for x, y in points]
    )


def test_motion_shoreline_ambiguity_and_track_swap(shore: None) -> None:
    rows = [peak(99), peak(90, "supported_hv", False), peak(110, "defer"), peak(111)]
    track = score.track_gate(dict(forecast=forecast()), [0, 0, 512, 512], rows, b"stub")
    assert track["baseline"]["decision"] == "ambiguous"
    assert track["previous"]["unique"] == (90, 100)
    assert track["priority"]["unique"] == (110, 100)
    assert track["priority"]["by_radius"]["100"] == 1
    windows = [
        dict(
            vessel=str(i),
            voyage="a",
            group=str(i),
            counts=Counter(),
            role="track",
            stratum="track",
            track=track,
        )
        for i in range(2)
    ]
    assert score.summarize(windows)["total"]["track_losses"] == 2


def store(path: Path, data: object) -> str:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(run.collection.p._json(data))
    return run.sha(path.read_bytes())  # type: ignore[no-any-return]


def test_synthetic_four_pack_round_trip(tmp_path: Path, shore: None) -> None:
    # Stub big binary inputs only. Use the real review schema, roster, joins,
    # prediction hashes, association evaluation and decision code.
    root = tmp_path / "phase8a"
    inv = "b" * 64
    folder = root / "validation" / inv
    cohort = []
    mapping = []
    source = "annotation/iw-hh.xml"
    for i in range(20):
        group = f"S1A_{i:06d}_000000"
        g: Row = dict(
            acquisition_group=group,
            vessel_group=f"V{i % 7}",
            voyage=str(i % 7),
            windows=[],
            forecast=forecast(),
            candidate=dict(product_id="test"),
            source_sha256={source: run.sha(b"xml")},
        )
        xml = root / "archive" / group / "test" / source
        xml.parent.mkdir(parents=True)
        xml.write_bytes(b"xml")
        cohort.append(g)
        for j, role in enumerate(run.collection.ROLES):
            w: Row = dict(
                role=role,
                stratum=role,
                verified_empty=None,
                water=dict(water_eligible=True),
                window=[j * 512, 0, 512, 512],
            )
            g["windows"].append(w)
            token = f"{i + 1:02d}-{j}"
            h = run.sha(token.encode())
            peaks = [peak(100)]
            store(
                folder / "predictions" / (token + ".json"),
                dict(row=dict(w, file_sha256=h), peaks=peaks),
            )
            mapping.append(
                dict(token=token, sha256=h, group=group, predictions=run.digest(peaks))
            )
    mapping.reverse()
    study = dict(entries=cohort, inventory=inv, ranking={})
    store(root / "validation" / "current.json", study)
    store(folder / "private.json", mapping)
    pins = []
    manifests = {}
    returns = tmp_path / "phase8b" / "returns"
    for i, name in enumerate(run.PACKS):
        pack = run.blind.pack
        directory = folder / "packs" / name
        directory.mkdir(parents=True)
        sources = {
            f"A{j + 1:02d}": m for j, m in enumerate(mapping[40 * i : 40 * i + 40])
        }
        (directory / "REVIEW.md").write_bytes(pack.REVIEW.encode())
        for key, entry in sources.items():
            (directory / (key + ".npy")).write_bytes(entry["token"].encode())
            (directory / (key + ".png")).write_bytes(b"synthetic preview")
        hashes = {p.name: run.sha(p.read_bytes()) for p in directory.iterdir()}
        manifest = store(
            directory / "manifest.json",
            dict(
                schema="blind_sar_pack.v1",
                ids=sorted(sources),
                bands=["HH", "HV"],
                units="sigma0_db",
                shape_chw=pack.SHAPE,
                nodata=pack.NODATA,
                preview_range_db=pack.DISPLAY,
                support_xyxy_half_open=pack.SUPPORT,
                sha256=hashes,
            ),
        )
        manifests[name] = manifest
        windows = [
            dict(review(observation(100)), id=k, source_sha256=v["sha256"])
            for k, v in sources.items()
        ]
        for w in windows:
            w["objects"][0]["object_id"] = w["id"] + "-01"
        body: Row = dict(
            schema="blind_sar_review.v1",
            manifest_sha256=manifest,
            windows=windows[::-1],
            method="fixture",
            blind_to_predictions=True,
            independent_review=False,
            accuracy_truth_admitted=False,
        )
        pins.append(store(returns / name / "review.json", body))
    plan = dict(
        roster=run.digest(study),
        inventory=inv,
        private_index=run.digest(mapping),
        counts=dict(passes=20, vessels=7, voyages=7),
        ranking={},
        manifests=manifests,
    )
    result = run.evaluate(root, plan, "a" * 64, pins)
    summary = result["summary"]
    assert summary["total"]["windows"] == 160
    assert summary["total"]["priority/Probable vessel"] == 160
    assert len(summary["by_pass"]) == 20 and len(summary["by_voyage"]) == 7
    assert summary["by_role"]["background"]["windows"] == 80
    assert summary["comparison"]["decision"] == "inconclusive"
    assert summary["precision"] is summary["recall"] is None
    assert not summary["promoted"] and not summary["verified_empty"]
    assert len({(w["manifest"], w["window"]) for w in result["windows"]}) == 160
    json.dumps(result, allow_nan=False)
    with pytest.raises(ValueError, match="Unpinned"):
        run.evaluate(root, plan, "a" * 64, pins[::-1])
    with pytest.raises(ValueError, match="four distinct"):
        run.evaluate(root, plan, "a" * 64, pins[:3])
    m = mapping[0]
    g, w = run.inputs(root, plan)[2][m["token"]]
    with pytest.raises(ValueError, match="Cross-pack"):
        run.frozen_rows(folder, m, g, w, dict(source_sha256="0" * 64))
    f = folder / "predictions" / (m["token"] + ".json")
    store(f, dict(run.read(f), peaks=[]))
    with pytest.raises(ValueError, match="Changed prediction"):
        run.evaluate(root, plan, "a" * 64, pins)
    body["windows"][0].update(coverage="partial", limitations="synthetic")
    pins[-1] = store(returns / name / "review.json", body)
    with pytest.raises(ValueError, match="Incomplete review"):
        run.evaluate(root, plan, "a" * 64, pins)
    (directory / "A01.png").write_bytes(b"altered")
    with pytest.raises(ValueError, match="Modified blind pack input"):
        run.evaluate(root, plan, "a" * 64, pins)
    store(folder / "private.json", mapping[::-1])
    with pytest.raises(ValueError, match="private index"):
        run.inputs(root, plan)


def test_freeze_is_create_only_and_detects_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(run, "LOCK", tmp_path / "lock.json")
    monkeypatch.setattr(run, "protocol", lambda: dict(version=1))
    assert run.lock(create=True) == run.lock()
    with pytest.raises(FileExistsError):
        run.lock(create=True)
    monkeypatch.setattr(run, "protocol", lambda: dict(version=2))
    with pytest.raises(ValueError, match="Protocol"):
        run.lock()


def test_published_protocol() -> None:
    plan, seal = run.lock()
    assert run.HEX.fullmatch(seal)
    assert plan["match_pixels"] == 10 and plan["track_metres"] == 100
    assert not plan["automatic_promotion"]
