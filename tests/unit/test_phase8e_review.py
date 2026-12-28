"""Exercise the portable reader on anonymous synthetic data without a model."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_blind_pack as packs
from agents import phase8e_review as review

Row = dict[str, Any]
Study = tuple[Path, Path, str]


@pytest.fixture
def study(tmp_path: Path) -> Study:
    root = tmp_path / "data"
    pack = root / "pack"
    values = np.full((2, 512, 512), -22, dtype="<f4")
    values[0, 0, 0] = -60
    values[1, 128, 2] = -3
    return root, pack, packs.build({"A01": values}, pack)


def stage(study: Study, slot: int) -> Path:
    dest = study[0].parent / str(slot)
    review.stage(*study, slot, dest, str(slot) * 32, str(slot + 2) * 32, "sandbox")
    return dest


def pipe(dest: Path, reply: Row, windows: int = 1) -> Path:
    # Only the local Python package location is added to the isolated process.
    # No model, provider, Tk window or real study is required by this test.
    code = (
        "import runpy, sys; "
        f"sys.path.insert(0, {str(Path(np.__file__).parent.parent)!r}); "
        "runpy.run_path('reader.py', run_name='__main__')"
    )
    result = subprocess.run(
        [sys.executable, "-I", "-B", "-c", code, "--pipe"],
        input=review._encode(reply) * (2 * windows),
        stdout=subprocess.DEVNULL,
        cwd=dest,
        timeout=45,
        check=False,
    )
    assert result.returncode == 0
    return dest / "return"


EMPTY: Row = dict(coverage="full", limitations="", objects=[])


def test_two_reader_end_to_end(study: Study) -> None:
    root, pack, manifest = study
    one = stage(study, 1)
    assert set(p.name for p in one.iterdir()) == {"input", "start.json", "reader.py"}
    assert b"triton" not in (one / "reader.py").read_bytes().lower()
    assert "reviewer" not in json.loads((one / "start.json").read_bytes())
    with pytest.raises(FileExistsError):
        review.stage(*study, 1, one.parent / "repeat", "1" * 32, "3" * 32, "sandbox")
    two = stage(study, 2)
    first = pipe(one, EMPTY)
    obj = dict(
        object_id="A01-a",
        center_xy=[2, 128],
        classification="Uncertain",
        confidence="low",
        in_support=False,
        evidence="-3 dB",
        alternative="clutter",
    )
    second = pipe(two, dict(EMPTY, objects=[obj]))
    review.submit(root, 1, first)
    with pytest.raises(FileExistsError):
        review.submit(root, 1, second)
    with pytest.raises(ValueError):
        review.audit(*study)
    review.submit(root, 2, second)
    digest = review.audit(*study)
    with pytest.raises(ValueError):
        review.verified_reviews(*study)
    with pytest.raises(ValueError, match="isolation"):
        review.accept(*study, digest, "fixture", False)
    with pytest.raises(ValueError, match="digest"):
        review.accept(*study, "0" * 64, "fixture", True)
    review.accept(*study, digest, "fixture", True)
    with pytest.raises(FileExistsError):
        review.accept(*study, digest, "repeat", True)
    a, b = review.verified_reviews(*study)
    assert a["A01"]["objects"] == []
    assert b["A01"]["objects"] == [obj]
    assert b["A01"]["manifest_sha256"] == manifest
    assert not b["A01"]["accuracy_truth_admitted"]
    assert not (pack / "review.json").exists()
    stored = review._slot(root, 1) / "first" / "review.json"
    stored.write_bytes(stored.read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed"):
        review.verified_reviews(*study)


@pytest.mark.parametrize("reader,environment", [(1, 4), (2, 3)])
def test_independent_assignments(study: Study, reader: int, environment: int) -> None:
    stage(study, 1)
    with pytest.raises(ValueError, match="Reused"):
        review.stage(
            *study,
            2,
            study[0].parent / "other",
            str(reader) * 32,
            str(environment) * 32,
            "account",
        )


def test_exposure_or_missing_coverage() -> None:
    for reply in (
        dict(EMPTY, coverage="partial"),
        dict(EMPTY, limitations="user@example.org"),
        dict(EMPTY, limitations="TritonEye"),
        dict(EMPTY, verified_empty=True),
    ):
        with pytest.raises(ValueError):
            review._answer(json.dumps(reply), set())
    with pytest.raises(ValueError, match="Duplicate"):
        review._answer('{"coverage":"partial","coverage":"full"}', set())


def test_both_reader_modes_reject_duplicate_or_oversized_replies() -> None:
    repeated = '{"coverage":"full","objects":[{"x":2,"x":3}]}'
    with pytest.raises(ValueError, match="Duplicate"):
        review._reply(repeated)
    full = dict(
        EMPTY, limitations="x" * (review.MAX_REPLY - len(review._encode(EMPTY)))
    )
    raw = review._encode(full).decode()
    assert review._reply(raw) == full
    with pytest.raises(ValueError, match="24 KiB"):
        review._answer(raw + " ", set())
    for text in ("é" * 5000, "\\" * 10000):
        escaped = json.dumps(dict(EMPTY, limitations=text), ensure_ascii=False)
        assert len(escaped.encode()) < review.MAX_REPLY
        with pytest.raises(ValueError, match="escaping"):
            review._reply(escaped)
    assert (99 * 2 + 2) * review.MAX_EVENT <= 8 * 1024 * 1024


def test_session_integrity(study: Study) -> None:
    root, pack, manifest = study
    dest = stage(study, 1)
    original = pipe(dest, EMPTY)
    session = original / "session.jsonl"
    events: list[Row] = [json.loads(line) for line in session.read_bytes().splitlines()]
    assert len(events) == 4
    assert events[1]["view"]["statistics"]["HH"]["valid_count"] == 512**2 - 1
    assert events[2]["view"]["statistics"]["HV"]["centidB"]["max"] == -300
    assert events[1]["view"]["pass_number"] == 1
    assert events[2]["view"]["pass_number"] == 2
    metadata = review._pack(pack, manifest)
    start, first, second, end = events
    bad_view = dict(second, view=dict(second["view"], statistics={}))
    changed = dict(second, reply=json.dumps(dict(EMPTY, limitations="changed")))
    long_event = dict(second, reply="x" * review.MAX_EVENT)
    for index, bad in enumerate(
        (
            [start, first, end],
            [start, first, first, end],
            [dict(start, initial_context="extra"), first, second, end],
            [dict(start, challenge="0" * 32), first, second, end],
            [start, first, bad_view, end],
            [start, first, changed, end],
            [start, first, long_event, end],
        )
    ):
        # Different temporary studies model one malformed first return each.
        fake_root = root / str(index)
        log = review._slot(fake_root, 1)
        log.mkdir(parents=True)
        name = "assignment.json"
        (log / name).write_bytes((review._slot(root, 1) / name).read_bytes())
        session.write_bytes(b"".join(review._encode(e) for e in bad))
        review.submit(fake_root, 1, original)
        with pytest.raises(ValueError):
            review._audit_one(log, pack, manifest, metadata)


def test_pack_or_destination_rejected(study: Study) -> None:
    root, pack, manifest = study
    with pytest.raises(ValueError, match="outside"):
        review.stage(*study, 1, root / "copy", "a" * 32, "b" * 32, "account")
    (pack / "A01.png").write_bytes(b"bad preview")
    with pytest.raises(ValueError, match="Modified"):
        review._pack(pack, manifest)
