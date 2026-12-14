"""Blind release tests using synthetic arrays only."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_fresh_pack as pack


@pytest.fixture
def clean(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    def fake(site: str) -> tuple[dict[str, Any], np.ndarray[Any, Any]]:
        value = -18 if site == "argentia" else -22
        pixels = np.full((2, 512, 512), value, dtype="<f4")
        return {
            "site": site,
            "annotation": str(tmp_path / "private" / site / "metadata.xml"),
            "window": [0, 0, 512, 512],
            "sigma0_sha256": hashlib.sha256(pixels.tobytes()).hexdigest(),
        }, pixels

    monkeypatch.setattr(pack.fresh, "prepare", fake)
    monkeypatch.setattr(pack, "RECEIPT", tmp_path / "private" / "receipt.json")
    return tmp_path / "blind"


def test_repeatable_release_and_no_private_leaks(clean: Path) -> None:
    seal = pack.release(clean)
    assert pack.verify(clean) == pack.release(clean) == seal
    assert set(p.name for p in clean.iterdir()) == {
        "A01.npy",
        "A02.npy",
        "A01.png",
        "A02.png",
        "manifest.json",
        "REVIEW.md",
    }
    assert hashlib.sha256((clean / "manifest.json").read_bytes()).hexdigest() == seal
    manifest = (clean / "manifest.json").read_bytes()
    assert b"ocean" not in manifest and b"argentia" not in manifest
    private = json.loads(pack.RECEIPT.read_bytes())
    assert private["manifest_sha256"] == seal
    assert private["windows"]["A01"]["site"] == "argentia"
    assert private["windows"]["A02"]["site"] == "ocean"
    assert "annotation" not in json.dumps(private)
    data = pack.replay(clean)
    assert np.all(data["A01"][1] == -18)
    assert np.all(data["A02"][1] == -22)
    assert Path(data["A01"][0]["annotation"]).is_absolute()


def test_review_allowed_only_on_verification(clean: Path) -> None:
    seal = pack.release(clean)
    (clean / "review.json").write_bytes(b"not parsed in a pack audit")
    assert pack.verify(clean) == seal
    with pytest.raises(ValueError, match="differs"):
        pack.release(clean)
    (clean / "predictions.csv").write_bytes(b"unexpected")
    assert pack.main(["--verify", str(clean)]) == 1


@pytest.mark.parametrize(
    "name", ["manifest.json", "A02.npy", "A01.png", "REVIEW.md", "private"]
)
def test_changed_inputs_fail_closed(clean: Path, name: str) -> None:
    pack.release(clean)
    file = pack.RECEIPT if name == "private" else clean / name
    file.write_bytes(b"changed")
    with pytest.raises(ValueError):
        pack.replay(clean)
    with pytest.raises(ValueError):
        pack.release(clean)
    assert file.read_bytes() == b"changed"


def test_missing_sources_or_mixed_folders(
    clean: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(ValueError, match="Missing"):
        pack.verify(clean)
    with pytest.raises(ValueError, match="isolated"):
        pack.release(pack.RECEIPT.parent)
    monkeypatch.setattr(pack.fresh, "prepare", lambda site: ({"site": "unknown"}, None))
    assert pack.main(["--release", str(clean)]) == 1
    assert not clean.exists()
