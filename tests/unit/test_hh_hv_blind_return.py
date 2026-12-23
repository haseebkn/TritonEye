"""Blind-return contract checks with generated numeric fixtures only."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents.hh_hv_blind_pack import build
from agents.hh_hv_blind_return import load_review

Row = dict[str, Any]


@pytest.fixture
def sample(tmp_path: Path) -> tuple[Path, str, Row]:
    path = tmp_path / "blind"
    a = np.full((2, 512, 512), -14, dtype="<f4")
    pin = build({"A01": a, "A02": a - 1}, path)
    pack = json.loads((path / "manifest.json").read_bytes())
    windows = [
        dict(
            id=key,
            source_sha256=pack["sha256"][key + ".npy"],
            limitations="synthetic",
            coverage="full",
            objects=[],
            verified_empty=None,
        )
        for key in pack["ids"]
    ]
    windows[0]["objects"] = [
        dict(
            object_id="one",
            center_xy=[30, 481],
            in_support=True,
            confidence="low",
            classification="Uncertain",
            evidence="-14 dB",
            alternative="ice",
        )
    ]
    return (
        path,
        pin,
        dict(
            schema="blind_sar_review.v1",
            method="synthetic",
            manifest_sha256=pin,
            blind_to_predictions=True,
            independent_review=False,
            accuracy_truth_admitted=False,
            windows=windows,
        ),
    )


def _save(path: Path, result: Row) -> Path:
    target = path / "review.json"
    target.write_bytes(json.dumps(result).encode())
    return target


def test_preserve_scope_and_incomplete_coverage(sample: tuple[Path, str, Row]) -> None:
    path, pin, result = sample
    first, second = result["windows"]
    obj = first["objects"][0]
    first["objects"].append(
        {**obj, "object_id": "two", "center_xy": [29, 482], "in_support": False}
    )
    first["coverage"] = "partial"
    second["coverage"] = "unreadable"
    file = _save(path, result)
    rows = load_review(path, pin)
    assert rows["A01"]["objects"] == first["objects"]
    assert rows["A01"]["coverage"] == "partial"
    assert rows["A02"]["objects"] == [] and rows["A02"]["verified_empty"] is None
    for row in rows.values():
        assert row["accuracy_truth_admitted"] is row["independent_review"] is False
        assert row["provisional"] is True
        assert row["review_sha256"] == hashlib.sha256(file.read_bytes()).hexdigest()


def test_detached_return_and_external_pin(sample: tuple[Path, str, Row]) -> None:
    path, pin, result = sample
    output = _save(path.parent, result)
    assert len(load_review(path, pin, review_path=output)) == 2
    with pytest.raises(ValueError):
        load_review(path, "0" * 64, review_path=output)
    (path / "leak.csv").write_bytes(b"unexpected")
    with pytest.raises(ValueError):
        load_review(path, pin, review_path=output)


@pytest.mark.parametrize("name", ["A01.npy", "A02.png", "REVIEW.md", "manifest.json"])
def test_modified_input(sample: tuple[Path, str, Row], name: str) -> None:
    path, pin, result = sample
    _save(path, result)
    with (path / name).open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError):
        load_review(path, pin)


@pytest.mark.parametrize(
    ("level", "field", "bad"),
    [
        (0, "accuracy_truth_admitted", 0),
        (0, "independent_review", True),
        (0, "blind_to_predictions", 1),
        (0, "method", ""),
        (0, "manifest_sha256", "0" * 64),
        (0, "windows", []),
        (1, "verified_empty", True),
        (1, "coverage", "unreadable"),
        (1, "id", "A02"),
        (1, "source_sha256", "1" * 64),
        (2, "center_xy", [512, 10]),
        (2, "center_xy", [True, 40]),
        (2, "center_xy", [30.0, 40]),
        (2, "center_xy", [30, 482]),
        (2, "in_support", 1),
        (2, "classification", "confirmed vessel"),
        (2, "ground_truth", False),
        (2, "confidence", "certain"),
        (2, "evidence", " "),
    ],
)
def test_invalid_return(
    sample: tuple[Path, str, Row], level: int, field: str, bad: Any
) -> None:
    path, pin, result = sample
    w = result["windows"][0]
    [result, w, w["objects"][0]][level][field] = bad
    _save(path, result)
    with pytest.raises(ValueError):
        load_review(path, pin)


def test_duplicate_objects_and_keys(sample: tuple[Path, str, Row]) -> None:
    path, pin, result = sample
    w, other = result["windows"]
    obj = w["objects"][0]
    for window, extra in [(w, {"object_id": "second"}), (other, {})]:
        window["objects"].append({**obj, **extra})
        _save(path, result)
        with pytest.raises(ValueError):
            load_review(path, pin)
        window["objects"].pop()
    target = _save(path, result)
    target.write_bytes(b'{"accuracy_truth_admitted":true,' + target.read_bytes()[1:])
    with pytest.raises(ValueError, match="Duplicate JSON field"):
        load_review(path, pin)
