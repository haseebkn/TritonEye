"""Offline fixtures only, never open a real validation image."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_fresh as fresh
from agents.navigation_measurements import Measurement
from tests.unit.test_navigation_intake import _fake, _item


def test_public_listing(capsys: pytest.CaptureFixture[str]) -> None:
    assert fresh.main(["--urls"]) == 0
    urls = json.loads(capsys.readouterr().out)
    assert len(set(urls)) == 12
    assert all("/IW/DH/" in url and "_1SDH_" in url for url in urls)
    assert fresh.ARGENTIA == pytest.approx((-53.9925, 47.29027778))
    with pytest.raises(ValueError):
        fresh._manifest("../unexpected")


def test_mixed_import(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    objects = {"argentia": b"abcd", "ocean": b"abce"}

    def manifest(site: str) -> tuple[str, dict[str, Measurement]]:
        key = "annotation/iw-hh.xml"
        return site + "/", {key: _item(key, objects[site])}

    monkeypatch.setattr(fresh, "OUTPUT", tmp_path / "cache")
    monkeypatch.setattr(fresh, "_manifest", manifest)
    a, b = tmp_path / "first (1).xml", tmp_path / "second.xml"
    a.write_bytes(objects["argentia"])
    b.write_bytes(objects["ocean"])
    assert fresh.main(["--import-files", str(a)]) == 2
    assert fresh.main(["--audit"]) == 2
    args = ["--import-files", str(b), str(a)]
    assert fresh.main(args) == 0
    assert fresh.main(args) == 0
    assert fresh.main(["--audit"]) == 0
    assert fresh.main(["--import-files", str(b), str(b)]) == 1
    a.write_bytes(b"bad1")
    assert fresh.main(args) == 1
    info = fresh.audit("argentia")
    assert info["pixels_decoded"] == 0
    assert (
        info["source_sha256"]["annotation/iw-hh.xml"]
        == hashlib.sha256(b"abcd").hexdigest()
    )
    (fresh.OUTPUT / "ocean/annotation/iw-hh.xml").write_bytes(b"bad2")
    assert fresh.main(["--audit"]) == 1


def test_only_harbour_skips_offshore_gate(monkeypatch: pytest.MonkeyPatch) -> None:
    def site(lon: float) -> dict[str, Any]:
        return {"candidate": {"lon": lon, "lat": 50.0}}

    def deny(*args: Any) -> None:
        raise ValueError("offshore clearance")

    monkeypatch.setattr(fresh.intake, "_spatial_guard", lambda *args: {})
    monkeypatch.setattr(fresh.intake, "_guard", deny)
    monkeypatch.setattr(fresh.archive, "select", lambda: {"M184": "prior"})
    monkeypatch.setattr(fresh.intake, "_selection", lambda *args: site(-55))
    monkeypatch.setattr(fresh, "_selection", lambda name: site(-59))
    assert (
        fresh._guard("argentia", site(-52), 12000, 3600)["purpose"]
        == "mixed_land_water_harbour"
    )
    with pytest.raises(ValueError, match="offshore clearance"):
        fresh._guard("ocean", site(-52), 12000, 3600)
    for x in (-55, -59):
        with pytest.raises(ValueError, match="prior or paired"):
            fresh._guard("argentia", site(x), 12000, 3600)


def test_preflight_before_pixels(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "argentia"
    hit = _fake(folder, "HH")
    _fake(folder, "HV")
    hit.update(product_id="fake", acquisition_group="group")
    monkeypatch.setattr(fresh, "OUTPUT", tmp_path)
    monkeypatch.setattr(
        fresh, "_selection", lambda site: {"candidate": hit, "bands": ["HH", "HV"]}
    )
    monkeypatch.setattr(
        fresh,
        "audit",
        lambda site: {
            "source_sha256": {},
            "missing": [],
            "source_bytes": 1,
            "source_url": "url",
        },
    )
    events = []

    class Raster:
        width = height = 4096
        tile_width = tile_height = 1024

        def __init__(self, path: Path) -> None:
            self.name = path.stem

        def __enter__(self) -> "Raster":
            return self

        def __exit__(self, *args: Any) -> None:
            pass

        def read_window(
            self, *window: int, allowed_tiles: set[tuple[int, int]]
        ) -> np.ndarray[Any, Any]:
            assert window == (1793, 1825, 512, 512)
            assert allowed_tiles == {(1, 1), (1, 2), (2, 1), (2, 2)}
            events.append(self.name)
            return np.full(
                (512, 512), 40 if self.name == "iw-hh" else 20, dtype=np.uint16
            )

    monkeypatch.setattr(fresh, "Raster", Raster)

    def reject(*args: Any) -> None:
        raise ValueError("synthetic storage conflict")

    monkeypatch.setattr(fresh, "_guard", reject)
    with pytest.raises(ValueError, match="storage conflict"):
        fresh.prepare("argentia")
    assert events == []
    monkeypatch.setattr(fresh, "_guard", lambda *args: {})
    record, a = fresh.prepare("argentia")
    assert events == ["iw-hh", "iw-hv"]
    assert record["window"] == [1793, 1825, 512, 512]
    assert record["sigma0_sha256"] == hashlib.sha256(a.tobytes()).hexdigest()
    assert a.shape == (2, 512, 512) and a.dtype == np.dtype("<f4")
    assert np.all(a[0] > a[1])
    assert record["labels_admitted"] == 0 and record["training_approved"] is False
