"""Validation-only pack checks with synthetic payloads."""

import hashlib
import json
import struct
from pathlib import Path
from typing import Any

import pytest

from agents import hh_hv_review_pack as pack


def test_contaminated_tag_refused() -> None:
    directory = (
        struct.pack("<H", 18)
        + struct.pack("<HHII", 42112, 2, 4, 0)
        + bytes(17 * 12 + 4)
    )
    with pytest.raises(ValueError, match="description"):
        pack._inspect(b"II*\0" + bytes(4) + directory)
    with pytest.raises(ValueError, match="directory"):
        pack._inspect(b"II*\0" + bytes(20))


def test_validation_only_and_no_sidecars(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    target = tmp_path / "pack"
    monkeypatch.setattr(pack, "PACK", target)
    template = pack.review_template()
    allowed = {r["source_chip_sha256"] for r in template["windows"]}
    seen = set()

    def read(ref: dict[str, Any]) -> tuple[Path, bytes]:
        assert ref["sha256"] in allowed
        seen.add(ref["sha256"])
        return Path(ref["path"]), b"fixture"

    monkeypatch.setattr(pack, "_bound", read)
    monkeypatch.setattr(pack, "_inspect", lambda data: None)
    sha = pack.run(verify=False)
    assert seen == allowed and len(seen) == 8
    assert sha == hashlib.sha256((target / "manifest.json").read_bytes()).hexdigest()
    assert pack.run(verify=True) == sha
    assert json.loads((target / "template.json").read_bytes()) == template
    assert len(list(target.glob("*.tif"))) == 8
    with pytest.raises(FileExistsError):
        pack.run(verify=False)
    (target / "scores.csv").write_bytes(b"scores")
    with pytest.raises(ValueError, match="differs"):
        pack.run(verify=True)
    (target / "scores.csv").unlink()
    next(target.glob("*.tif")).write_bytes(b"altered")
    with pytest.raises(ValueError, match="differs"):
        pack.run(verify=True)
