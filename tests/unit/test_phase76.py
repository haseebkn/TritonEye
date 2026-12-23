"""Fixed workload, support, integrity and isolation checks for Phase 7.6."""

import hashlib
import json
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import navigation_intake as intake
from agents import phase76 as model
from agents import phase76_audit as audit
from agents import phase76_collect as collect
from agents import phase76_review as review

Row = dict[str, Any]
Array = np.ndarray[Any, Any]

OFFSETS = dict.fromkeys(collect.GROUPS, [100, 0])


def blank() -> Array:
    return np.full((2, 512, 512), -24, dtype=np.float32)


def scene() -> Array:
    a = blank()
    a[0, 30, 481] += 9
    a[1, 481, 30] += 12
    a[1, 100:103, 100:103] += 5
    a[1, 101, 101] += 3
    a[1, 250, 250] += 7
    return a


def test_spatial_offset_and_dual_support() -> None:
    patch = np.full((2, 61, 61), -25.0)
    patch[1, 29:32, 29:32] += 6
    single = model.evidence(patch)
    patch[0, 29:32, 29:32] += 6
    aligned = model.evidence(patch)
    patch[0] = np.roll(patch[0], 3, axis=0)
    shifted = model.evidence(patch)
    assert aligned["score"] > shifted["score"] > single["score"]
    assert [s["size"] for s in aligned["scales"]] == [1, 3, 5]


@pytest.mark.parametrize("bad", [-60, np.nan, np.inf])
def test_bad_support(bad: float) -> None:
    a = np.full((2, 61, 61), -25.0)
    a[0, 0, 0] = bad
    with pytest.raises(ValueError):
        model.evidence(a)


@pytest.mark.parametrize("bad", [-60, np.nan])
def test_rerank_rejects_invalid_radar_support(bad: float) -> None:
    a = scene()
    a[1, 400, 7] = bad
    with pytest.raises(ValueError, match="support"):
        model.rerank(a)


def test_fixed_budget_and_protected_peaks() -> None:
    a = scene()
    rows = model.rerank(a)
    assert len(rows) == 4
    assert sum(r["priority"] for r in rows) == 3
    assert all(r["priority"] for r in rows if r["reason"] in ("hh_only", "strong_hv"))
    assert model.rerank(a) == rows


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_budget_preserved_on_random_scenes(seed: int) -> None:
    rng = np.random.default_rng(seed)
    speckle = rng.gamma(4.4, 1 / 4.4, (2, 512, 512))
    a = np.maximum(-24 + 10 * np.log10(speckle), -50).astype("<f4")
    rows = model.rerank(a)
    previous = sum(r["reason"] != "defer" for r in rows)
    assert sum(r["priority"] for r in rows) == previous
    assert all(
        r["priority"] for r in rows if r["reason"] in ("dual", "hh_only", "strong_hv")
    )
    assert model.rerank(a.copy()) == rows


def test_audit_score_reproduces_frozen_ranking() -> None:
    a = scene()
    for r in model.rerank(a):
        x, y = r["xy"]
        patch = a[:, y - 30 : y + 31, x - 30 : x + 31]
        assert audit.score(patch, **audit.BASE) == pytest.approx(r["score"], abs=1e-12)


def test_random_allocation_respects_budget() -> None:
    rows = model.rerank(scene())
    chosen = audit.allocate(rows, [0.0] * len(rows))
    assert sum(chosen) == sum(r["reason"] != "defer" for r in rows)


def test_calibration_lut_orientation(tmp_path: Path) -> None:
    """sigma0 = DN^2 / A^2 with A bilinear in line and pixel at the window offset."""
    lines, pixels = [0, 1000], [0, 1000, 2000]
    table = {0: [400.0, 500.0, 600.0], 1000: [800.0, 900.0, 1000.0]}
    vectors = "".join(
        f"<calibrationVector><line>{ln}</line>"
        f"<pixel>{' '.join(map(str, pixels))}</pixel>"
        f"<sigmaNought>{' '.join(map(str, table[ln]))}</sigmaNought>"
        "</calibrationVector>"
        for ln in lines
    )
    path = tmp_path / "calibration-iw-hh.xml"
    path.write_text(
        f"<calibration><calibrationVectorList count='2'>{vectors}"
        "</calibrationVectorList></calibration>",
        encoding="utf-8",
    )
    cal = intake.Calibrator(str(path))
    dn = np.full((512, 512), 700, dtype=np.uint16)
    x, y = 1200, 300
    db, stats = intake._calibrate(dn, cal, x, y)
    for r, c in ((0, 0), (511, 0), (0, 511), (255, 300)):
        line, pixel = y + r, x + c
        a0 = np.interp(pixel, pixels, table[0])
        a1 = np.interp(pixel, pixels, table[1000])
        lut = a0 + (a1 - a0) * line / 1000
        assert db[r, c] == pytest.approx(20 * np.log10(700 / lut), abs=1e-4)
    assert stats["max_difference_db"] < 1e-4


def test_crop_offset_validation() -> None:
    with pytest.raises(ValueError, match="offset"):
        collect.hh.fresh._calibrated_crop("ocean", None, {}, {}, "", offset=(201, 0))  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="offset"):
        collect.hh.fresh._calibrated_crop("ocean", None, {}, {}, "", offset=(1.5, 0))  # type: ignore[arg-type]


def test_offset_policy() -> None:
    groups = dict.fromkeys(collect.GROUPS)
    for _ in range(50):
        offsets = {k: collect._offset() for k in groups}
        assert collect.valid_offsets(offsets, groups)
    assert not collect.valid_offsets({k: [0, 10] for k in groups}, groups)
    assert not collect.valid_offsets({k: [151, 0] for k in groups}, groups)
    assert not collect.valid_offsets({collect.GROUPS[0]: [100, 0]}, groups)


def test_geographic_separation_enforced(monkeypatch: pytest.MonkeyPatch) -> None:
    near = {"candidate": {"lon": -52.0, "lat": 56.0}}
    monkeypatch.setattr(collect.track, "selection", lambda group=None: near)
    monkeypatch.setattr(collect.track, "fixes", lambda choice: [])
    monkeypatch.setattr(
        collect.p.collect, "plan", lambda: {"windows": [{"center_lon_lat": [-52, 56]}]}
    )
    with pytest.raises(ValueError, match="separation"):
        collect.plan()


def test_incorrect_track_selection(monkeypatch: pytest.MonkeyPatch) -> None:
    inventory = {
        "groups": [
            {
                "acquisition_group": collect.GROUPS[0],
                "voyage": "M184",
                "hold_reasons": [],
            }
        ]
    }
    monkeypatch.setattr(collect.hh.archive, "_source", lambda *a: inventory)
    with pytest.raises(ValueError):
        collect.track.selection(collect.GROUPS[0])


def _listing(tmp_path: Path, etag: str) -> tuple[str, Row]:
    key = collect.GROUPS[0]
    prefix = "GRD/2023/11/29/IW/DH/X/"
    root = tmp_path / key
    root.mkdir(parents=True)
    names = [
        "annotation/calibration/calibration-iw-hh.xml",
        "annotation/calibration/calibration-iw-hv.xml",
        "annotation/iw-hh.xml",
        "annotation/iw-hv.xml",
        "measurement/iw-hh.tiff",
        "measurement/iw-hv.tiff",
    ]
    (root / "listing.json").write_text(json.dumps({n: [9, etag] for n in names}))
    return key, {"prefix": prefix, "fixes_sha256": "x"}


def test_multipart_object_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect.hh.archive, "_validate", lambda prefix, rec: None)
    key, row = _listing(tmp_path, "0" * 32 + "-2")
    with pytest.raises(ValueError, match="Single-part"):
        collect.fetch(key, row, False)


@pytest.mark.parametrize("body", [None, b"truncated"])
def test_missing_or_corrupt_xml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, body: bytes | None
) -> None:
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect.hh.archive, "_validate", lambda prefix, rec: None)
    key, row = _listing(tmp_path, "0" * 32)
    if body is not None:
        path = tmp_path / key / "annotation/calibration/calibration-iw-hh.xml"
        path.parent.mkdir(parents=True)
        path.write_bytes(body)
    with pytest.raises((ValueError, OSError, RuntimeError)):
        collect.fetch(key, row, False)


def test_changed_track_rejected(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(collect, "ROOT", tmp_path)
    monkeypatch.setattr(collect.hh.archive, "_validate", lambda prefix, rec: None)
    monkeypatch.setattr(collect.hh.intake, "_local", lambda path, item: "h")
    monkeypatch.setattr(collect.track, "selection", lambda group: {})
    monkeypatch.setattr(collect.track, "fixes", lambda choice: [{"t": 1}])
    key, row = _listing(tmp_path, "0" * 32)
    with pytest.raises(ValueError, match="Changed track"):
        collect.fetch(key, row, False)


@pytest.fixture
def pack(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> tuple[Path, Row]:
    monkeypatch.setattr(collect, "ROOT", tmp_path / "private")
    monkeypatch.setattr(model, "EVIDENCE", tmp_path / "evidence")
    monkeypatch.setattr(collect, "prior_inputs", lambda folder: {"seen"})
    study = {
        "groups": dict.fromkeys(collect.GROUPS),
        "rank_sha256": collect._source_sha256(model),
    }
    collect.hh._save(
        model.EVIDENCE / "phase76_plan.json", collect.p._json(study), False
    )

    def fetch(key: str, row: Row | None, live: bool) -> str:
        return key

    def crop(key: str, fetched: str, offset: list[int]) -> tuple[Row, Array]:
        image = np.full((2, 512, 512), -20 - collect.GROUPS.index(key), dtype="<f4")
        rows = [dict(xy=[100, 100], reason="hh_only", priority=True)]
        return dict(group=key, meta={"sigma0_sha256": key}, rows=rows), image

    monkeypatch.setattr(collect, "fetch", fetch)
    monkeypatch.setattr(collect, "crop", crop)
    folder = tmp_path / "pack"
    collect.build(folder, study, False)
    return folder, study


def _review(folder: Path, receipt: Row, objects: Sequence[Row] = ()) -> Row:
    manifest = json.loads((folder / "manifest.json").read_bytes())
    return dict(
        schema="blind_sar_review.v1",
        manifest_sha256=receipt["manifest"],
        blind_to_predictions=True,
        independent_review=False,
        accuracy_truth_admitted=False,
        method="Synthetic test only",
        windows=[
            dict(
                id=k,
                source_sha256=manifest["sha256"][k + ".npy"],
                coverage="full",
                limitations="Synthetic",
                verified_empty=None,
                objects=list(objects) if k == "A01" else [],
            )
            for k in manifest["ids"]
        ],
    )


def test_duplicate_acquisition_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(collect, "design", lambda study, folder: (OFFSETS, set()))
    monkeypatch.setattr(collect, "fetch", lambda *args: None)
    monkeypatch.setattr(
        collect, "crop", lambda *args: ({"meta": {"sigma0_sha256": "same"}}, None)
    )
    with pytest.raises(ValueError, match="Repeated"):
        collect.build(
            tmp_path / "pack", {"groups": dict.fromkeys(collect.GROUPS)}, False
        )
    assert not (tmp_path / "pack").exists()


def test_previously_exposed_imagery_rejected(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    image = np.full((2, 512, 512), -20, dtype="<f4")
    monkeypatch.setattr(
        collect, "design", lambda study, folder: (OFFSETS, {collect._npy(image)})
    )
    monkeypatch.setattr(collect, "fetch", lambda *args: None)
    monkeypatch.setattr(
        collect,
        "crop",
        lambda key, *args: ({"meta": {"sigma0_sha256": key}}, image),
    )
    with pytest.raises(ValueError, match="Previously exposed"):
        collect.build(
            tmp_path / "pack", {"groups": dict.fromkeys(collect.GROUPS)}, False
        )
    assert not (tmp_path / "pack").exists()


def test_pack_design_frozen(pack: tuple[Path, Row]) -> None:
    folder, study = pack
    plan = json.loads((model.EVIDENCE / "phase76_pack_plan.json").read_bytes())
    assert plan["shared_vessel_and_voyage"] is True
    offsets = json.loads((collect.ROOT / "offsets.json").read_bytes())
    assert plan["offsets_sha256"] == collect.p.digest(offsets)
    collect.design(study, folder)
    changed = dict(study, rank_sha256="0" * 64)
    with pytest.raises(ValueError, match="changed"):
        collect.design(changed, folder)


def test_pack_has_no_private_information(pack: tuple[Path, Row]) -> None:
    folder, _ = pack
    assert {p.name for p in folder.iterdir()} == {
        "A01.npy",
        "A01.png",
        "A02.npy",
        "A02.png",
        "REVIEW.md",
        "manifest.json",
    }
    text = b"".join(
        (folder / n).read_bytes() for n in ("manifest.json", "REVIEW.md")
    ).lower()
    for word in (b"forecast", b"msm123", b"s1a_", b"track", b"offset", b"priority"):
        assert word not in text
    collect.check(folder)


@pytest.mark.parametrize("damage", ["npy", "extra", "review", "instructions"])
def test_pack_integrity_failures(pack: tuple[Path, Row], damage: str) -> None:
    folder, _ = pack
    if damage == "npy":
        (folder / "A01.npy").write_bytes(b"changed")
    elif damage == "extra":
        (folder / "notes.txt").write_text("hint")
    elif damage == "review":
        (folder / "review.json").write_text("{}")
    else:
        (folder / "REVIEW.md").write_text("Look at the centre.")
    with pytest.raises(ValueError):
        collect.check(folder)


def test_review_digest_and_agreement(pack: tuple[Path, Row]) -> None:
    folder, _ = pack
    receipt, private = collect.check(folder)
    obj = dict(
        object_id="X-1",
        center_xy=[104, 98],
        in_support=True,
        classification="Uncertain",
        confidence="low",
        evidence="Synthetic 3 dB",
        alternative="Speckle",
    )
    payload = json.dumps(_review(folder, receipt, [obj])).encode()
    (folder / "review.json").write_bytes(payload)
    with pytest.raises(ValueError, match="Unexpected V6 review"):
        collect.compare(folder, "bad")
    digest = hashlib.sha256(payload).hexdigest()
    returned = collect.ranking.old.v4.blind.load_review(folder, receipt["manifest"])
    for r in private.values():
        r["forecast"] = {
            "timing": {"pixel": 0.0, "line": 0.0},
            "prediction": {
                "primary_half_window_s": 5,
                "models": [{"velocity_half_window_s": 5, "shift_rows": 0.0}],
            },
        }
        r["meta"]["window"] = [-200, -200, 512, 512]
    result = collect.agreement(
        returned, private, digest, receipt["manifest"], lambda record, mode: mode
    )
    assert result["all_classes"]["priority"]["Uncertain"] == 1
    assert result["objects"]["X-1"]["matched_peak"]["baseline"] == [100, 100]
    assert result["workload"]["priority"] == dict(
        candidates=2, deferred=0, reduction=0.0
    )
    assert result["precision"] is None and result["recall"] is None
    (folder / "A02.png").write_bytes(b"changed")
    with pytest.raises(ValueError):
        collect.compare(folder, digest)


@pytest.mark.parametrize("text", ['{"a": 1, "a": 2}', '{"a": NaN}', '{"a": 1.5}'])
def test_strict_review_json(text: str) -> None:
    with pytest.raises(ValueError):
        collect.ranking.old.v4.blind._parse(text.encode())


def test_reviewer_environment_is_clean(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "host")
    monkeypatch.setenv("CLAUDE_CODE_MESSAGING_TOKEN", "secret")
    monkeypatch.setenv("CLAUDE_CODE_USER_EMAIL", "someone@example.com")
    env = review.environment(tmp_path)
    assert not any(
        k.startswith(("CLAUDE_CODE_SESSION", "CLAUDE_CODE_MESS")) for k in env
    )
    assert "CLAUDE_CODE_USER_EMAIL" not in env
    assert env["TEMP"] == str(tmp_path) and env["PYTHONNOUSERSITE"] == "1"
    assert env["CLAUDE_CODE_DISABLE_AUTO_MEMORY"] == "1"
    flags = " ".join(review.FLAGS)
    for flag in ("--safe-mode", "--restricted", "--strict-mcp-config"):
        assert flag in flags
    assert "dangerously" not in flags and "bypass" not in flags.lower()
    # File-write permission rules use Edit syntax; a Write(...) rule never matches.
    assert "Edit(./review.json)" in flags and "Write(" not in flags
    assert "{manifest}" in review.PROMPT


def test_reviewer_transcript_audit(tmp_path: Path) -> None:
    events = [
        {
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Read",
                        "input": {"file_path": "A01.png"},
                    }
                ]
            }
        },
        {
            "message": {
                "content": [
                    {
                        "type": "tool_use",
                        "name": "Bash",
                        "input": {"command": "python -c \"open('D:/TritonEye/x')\""},
                    }
                ]
            }
        },
        {"type": "rate_limit_event", "message": "plain text"},
        {"type": "result", "result": "done"},
    ]
    log = tmp_path / "log.jsonl"
    log.write_text("\n".join(json.dumps(e) for e in events), encoding="utf-8")
    report = review.audit(log)
    assert report["tool_calls"] == 2
    assert len(report["flagged"]) == 1 and report["final"] == "done"


def test_reviewer_refuses_existing_review(tmp_path: Path) -> None:
    (tmp_path / "review.json").write_text("{}")
    with pytest.raises(ValueError, match="exists"):
        review.launch(tmp_path, "x", tmp_path / "log", tmp_path / "debug")
