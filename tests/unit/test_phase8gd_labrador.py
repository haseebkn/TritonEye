"""Synthetic two-tile archive. These tests never touch project imagery."""

import hashlib
import struct
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import navigation_intake as intake
from agents import phase8f_sources
from agents import phase8gd_labrador as lab
from agents.artifacts import digest
from agents.calibration import Calibrator
from agents.navigation_measurements import Measurement

Row = dict[str, Any]
SIZE = 512 * 1024 * 2
START = 512


def _directory(folder: Path, stem: str) -> None:
    tags = {
        256: 1024,
        257: 1024,
        258: 16,
        262: 1,
        322: 512,
        323: 1024,
        324: 192,
        325: 200,
    }
    chunks = {
        0: struct.pack("<2sHI", b"II", 42, 8),
        8: struct.pack("<H", len(tags)),
        10: b"".join(
            struct.pack("<HHII", tag, 4, 2 if tag >= 324 else 1, value)
            for tag, value in tags.items()
        ),
        192: struct.pack("<II", START, START + SIZE),
        200: struct.pack("<II", SIZE, SIZE),
    }
    path = folder / "directory" / stem
    path.mkdir(parents=True)
    for offset, data in chunks.items():
        (path / f"{offset}-{len(data)}.bin").write_bytes(data)


@pytest.fixture
def entry(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Row:
    xml = tmp_path / "annotation/iw-hh.xml"
    xml.parent.mkdir()
    xml.write_bytes(b"test only")
    lut = tmp_path / "calibration.xml"
    lut.write_bytes(
        b"<calibration><calibrationVector><line>0</line><pixel>0 1023</pixel>"
        b"<sigmaNought>100 200</sigmaNought></calibrationVector>"
        b"<calibrationVector><line>1023</line><pixel>0 1023</pixel>"
        b"<sigmaNought>300 400</sigmaNought></calibrationVector></calibration>"
    )
    timing = {"timing": {"numberOfSamples": "1024", "numberOfLines": "1024"}}
    cal = Calibrator(str(lut))
    prefix = "mock/"
    listing = {}
    plans = {}
    rect = [0, 0, 1024, 1024]
    for band in ("HH", "HV"):
        stem = "iw-" + band.lower()
        name = "measurement/" + stem + ".tiff"
        _directory(tmp_path, stem)
        item = Measurement(name, START + SIZE * 2, "a" * 32)
        listing[name] = [item.size, item.etag]
        tif = lab._Tiles(tmp_path, prefix, item, online=False)
        plans[band] = dict(
            storage_xywh=rect,
            bound_m=9000,
            tile_size=[512, 1024],
            directory=tif.spans,
            tile_xy_offset_length=[[0, 0, START, SIZE], [1, 0, START + SIZE, SIZE]],
        )
    archive = dict(
        prefix=prefix,
        listing=listing,
        annotation_sha256={
            "annotation/iw-hh.xml": hashlib.sha256(xml.read_bytes()).hexdigest()
        },
    )
    monkeypatch.setattr(
        phase8f_sources, "candidate", lambda record: dict(acquisition_group="pass")
    )
    monkeypatch.setattr(
        phase8f_sources, "annotations", lambda root, hit, offline: (tmp_path, archive)
    )
    monkeypatch.setattr(intake, "_metadata", lambda folder, hit, band: (timing, cal))
    monkeypatch.setattr(intake, "_locate", lambda hh, hv, hit: (timing, 467.0, 393.0))
    monkeypatch.setattr(
        lab, "_extent_m", lambda area, doc, center: 9000 if area == rect else 4050
    )
    return dict(
        record={},
        group="pass",
        center_lon_lat=[-56, 54],
        zone="coastal",
        archive=archive,
        plan=plans,
        evaluation_xywh=[211, 137, 512, 512],
        context_xywh=[181, 107, 572, 572],
        protection=dict(crop_bound_m=4050),
    )


def test_context_and_calibrated_hashes(
    entry: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    plan = {"entries": [entry]}
    monkeypatch.setattr(lab, "PLAN", digest(plan))
    native = np.arange(1024**2, dtype="<u2").reshape(1024, 1024)
    bands = {"measurement/iw-hh.tiff": native, "measurement/iw-hv.tiff": native + 13}
    native[130, 201] = 0
    seen = []

    def read(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        assert prefix == "mock/" and length == SIZE and offset in (START, START + SIZE)
        seen.append((item.filename, offset))
        left = (offset - START) // SIZE * 512
        return bands[item.filename][:, left : left + 512].tobytes()

    (result,) = lab.load(plan, read)
    assert len(set(seen)) == len(seen) == 4
    expected = np.stack([band[107:679, 181:753] for band in bands.values()])
    assert result["window"] == [211, 137, 512, 512]
    assert result["dn_sha256"] == hashlib.sha256(expected.tobytes()).hexdigest()
    cal = lab._prepare(entry).bands[0][1]
    sigma = np.asarray(
        [cal.to_sigma0_db(b)[107:679, 181:753] for b in bands.values()], dtype="<f4"
    )
    assert result["sigma_sha256"] == hashlib.sha256(sigma.tobytes()).hexdigest()
    np.testing.assert_array_equal(result["valid"], sigma > -60)
    assert not result["valid"][0, 23, 20] and result["valid"][1, 23, 20]
    assert "dn" not in result and "sigma" not in result


def test_all_metadata_precedes_pixels(
    entry: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    def fail(*args: Any) -> bytes:
        pytest.fail("No tile request allowed")

    with pytest.raises(ValueError, match="frozen"):
        lab.load({"entries": [entry]}, fail)
    bad = {
        **entry,
        "plan": {
            **entry["plan"],
            "HV": dict(entry["plan"]["HV"], tile_xy_offset_length=[]),
        },
    }
    plan = {"entries": [entry, bad]}
    monkeypatch.setattr(lab, "PLAN", digest(plan))
    with pytest.raises(ValueError, match="layout"):
        lab.load(plan, fail)


def test_changed_grid_or_crop(entry: Row, tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="extent"):
        lab._prepare(dict(entry, context_xywh=[180, 107, 572, 572]))
    (tmp_path / "annotation/iw-hh.xml").write_bytes(b"changed")
    with pytest.raises(ValueError, match="HH grid"):
        lab._prepare(entry)


def test_short_tile_closes_read_gate(entry: Row) -> None:
    window = lab._prepare(entry)
    tif, _, tiles = window.bands[0]
    with pytest.raises(ValueError, match="Incomplete tile"):
        tif.decode(lambda *args: b"short", window.context, tiles)
    with pytest.raises(ValueError, match="Unplanned"):
        tif._read(START, SIZE)
    with pytest.raises(ValueError, match="Unauthorized TIFF"):
        tif.decode(lambda *args: b"", window.context, {(0, 0)})
