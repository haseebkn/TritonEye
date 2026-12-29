"""Synthetic inputs only. A reader must receive the review folder alone."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents.hh_hv_blind_pack import SHAPE
from agents.phase8gb_pack import IDS, package


@pytest.fixture
def grids() -> dict[str, np.ndarray[Any, Any]]:
    return {
        f"PRIVATE_location_{i}": np.full(SHAPE, i - 10, dtype="<f4") for i in range(8)
    }


def test_packet_round_trip(
    tmp_path: Path, grids: dict[str, np.ndarray[Any, Any]]
) -> None:
    review = tmp_path / "review"
    (tmp_path / "unrelated.json").write_text("{}")
    result = package(grids, tmp_path, create=True)
    assert result == {
        "windows": 8,
        "files_verified": 19,
        "required_independent_readers": 2,
        "labels_admitted": 0,
    }
    assert result == package(dict(reversed(grids.items())), tmp_path, create=False)
    with pytest.raises(FileExistsError):
        package(grids, tmp_path, create=True)
    private = json.loads((tmp_path / "key.json").read_bytes())
    raw = (review / "manifest.json").read_bytes()
    assert private["manifest_sha256"] == hashlib.sha256(raw).hexdigest()
    files = json.loads(raw)["sha256"]
    assert {p.name for p in review.iterdir()} == set(files) | {"manifest.json"}
    for name, sha in files.items():
        data = (review / name).read_bytes()
        assert b"PRIVATE" not in data and "PRIVATE" not in name
        assert hashlib.sha256(data).hexdigest() == sha
    assert b"PRIVATE" not in raw
    template = json.loads((review / "template.json").read_bytes())
    assert template["prior_exposure"] is None
    assert len(template["windows"]) == 8
    for key, source, item in zip(
        IDS, private["source_order"], template["windows"], strict=True
    ):
        assert item["id"] == key
        assert item["source_sha256"] == files[key + ".npy"]
        assert item["verified_vessel_free_support"] is None
        assert item["coverage"] is None and not item["objects"]
        np.testing.assert_array_equal(
            np.load(review / (key + ".npy"), allow_pickle=False), grids[source]
        )


def test_validation_before_writes(
    tmp_path: Path, grids: dict[str, np.ndarray[Any, Any]]
) -> None:
    root = tmp_path / "missing"
    with pytest.raises(FileNotFoundError):
        package(grids, root, create=False)
    first = next(iter(grids))
    for invalid in (
        grids[first][0],
        grids[first].astype("f8"),
        np.full_like(grids[first], np.nan),
    ):
        with pytest.raises(ValueError):
            package({**grids, first: invalid}, root, create=True)
    del grids[first]
    with pytest.raises(ValueError):
        package(grids, root, create=True)
    assert not root.exists()


def test_replay_rejects_mutation(
    tmp_path: Path, grids: dict[str, np.ndarray[Any, Any]]
) -> None:
    package(grids, tmp_path, create=True)
    review = tmp_path / "review"
    extra = review / "review.json"
    extra.write_text("{}")
    with pytest.raises(ValueError, match="inventory"):
        package(grids, tmp_path, create=False)
    extra.unlink()
    file = review / "A01.png"
    original = file.read_bytes()
    file.write_bytes(b"changed")
    with pytest.raises(ValueError, match="contents"):
        package(grids, tmp_path, create=False)
    file.write_bytes(original)
    key = tmp_path / "key.json"
    private = json.loads(key.read_bytes())
    private["source_order"][0] = private["source_order"][1]
    key.write_text(json.dumps(private))
    with pytest.raises(ValueError, match="mapping"):
        package(grids, tmp_path, create=False)


def test_reject_identical_hardlink(
    tmp_path: Path, grids: dict[str, np.ndarray[Any, Any]]
) -> None:
    package(grids, tmp_path, create=True)
    (tmp_path / "shadow").hardlink_to(tmp_path / "review" / "A02.npy")
    with pytest.raises(ValueError, match="Indirect"):
        package(grids, tmp_path, create=False)
