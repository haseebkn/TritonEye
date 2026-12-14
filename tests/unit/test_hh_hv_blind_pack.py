"""Synthetic blind pack checks. No acquisitions are accessed."""

import hashlib
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_blind_pack as pack


def _image() -> np.ndarray[Any, Any]:
    data = np.full((2, 512, 512), -32, dtype="<f4")
    data[1] = 8
    data[0, 33, 34] = -60
    data[1, 41, 42] = -12
    data[0, 70, 60] = 30
    return data


def test_deterministic_review_pack(tmp_path: Path) -> None:
    target = tmp_path / "fresh"
    first = _image()
    other = first[:, :, ::-1]
    receipt = pack.build({"A02": other, "A01": first}, target)
    assert pack.build({"A01": first, "A02": other}, tmp_path / "copy") == receipt
    manifest = (target / "manifest.json").read_bytes()
    assert receipt == hashlib.sha256(manifest).hexdigest()
    data = json.loads(manifest)
    assert data["ids"] == ["A01", "A02"]
    assert data["support_xyxy_half_open"] == [30, 30, 482, 482]
    assert data["bands"] == ["HH", "HV"]
    assert set(data["sha256"]) == {
        "REVIEW.md",
        "A01.npy",
        "A02.npy",
        "A01.png",
        "A02.png",
    }
    assert {p.name for p in target.iterdir()} == set(data["sha256"]) | {"manifest.json"}
    for name, sha in data["sha256"].items():
        assert sha == hashlib.sha256((target / name).read_bytes()).hexdigest()
    np.testing.assert_array_equal(
        np.load(target / "A01.npy", allow_pickle=False), first
    )
    np.testing.assert_array_equal(
        np.load(target / "A02.npy", allow_pickle=False), other
    )
    with pytest.raises(FileExistsError):
        pack.build({"A01": first}, target)


def test_preview_has_two_unrotated_grids_and_nodata() -> None:
    preview = pack._preview(_image())
    assert preview[:8] == b"\x89PNG\r\n\x1a\n"
    assert struct.unpack_from(">II", preview, 16) == (1024, 512)
    pos = 8
    chunks = {}
    while pos < len(preview):
        size, tag = struct.unpack_from(">I4s", preview, pos)
        chunk = preview[pos + 8 : pos + 8 + size]
        crc = struct.unpack_from(">I", preview, pos + 8 + size)[0]
        assert zlib.crc32(tag + chunk) == crc
        chunks[tag] = chunk
        pos += size + 12
    rows = np.frombuffer(zlib.decompress(chunks[b"IDAT"]), dtype="u1").reshape(
        512, 1025
    )
    assert np.all(rows[:, 0] == 0)
    image = rows[:, 1:]
    assert (image[0, 0], image[0, 512]) == (1, 255)
    assert image[33, 34] == 0 and image[41, 42 + 512] == 128
    assert image[70, 60] == 255


@pytest.mark.parametrize("key", ["Fox_Harbour", "../A01", "B01", "A00", "A01."])
def test_reject_nonanonymous_id(tmp_path: Path, key: str) -> None:
    target = tmp_path / "pack"
    with pytest.raises(ValueError):
        pack.build({key: _image()}, target)
    assert not target.exists()


def test_check_whole_batch_before_writing(tmp_path: Path) -> None:
    target = tmp_path / "pack"
    data = _image()
    for invalid in (
        data[0],
        data.astype("f8"),
        np.full_like(data, -60),
        np.full_like(data, np.nan),
    ):
        with pytest.raises(ValueError):
            pack.build({"A01": data, "A02": invalid}, target)
    with pytest.raises(ValueError):
        pack.build({}, target)
    assert not target.exists()
