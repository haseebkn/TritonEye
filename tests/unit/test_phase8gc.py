"""No queries, private data, human returns or real image tiles in these tests."""

from __future__ import annotations

import hashlib
import json
import struct
from pathlib import Path
from typing import Any
from zipfile import ZipFile

import numpy as np
import pytest

from agents import phase8gb_pack as pack
from agents import phase8gc as study
from agents import phase8gc_archive as archive
from agents import phase8gc_halo as halo
from agents.artifacts import digest
from agents.navigation_measurements import Measurement


def test_public_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(*args: Any, **kwargs: Any) -> None:
        pytest.fail("The public replay touched a private or online source")

    for owner, name in (
        (study, "_local"),
        (archive, "plan"),
        (archive, "_range"),
        (halo, "plan"),
    ):
        monkeypatch.setattr(owner, name, fail)
    saved = json.loads(study.RECEIPT.read_bytes())
    saved.pop("local")
    assert study.report() == saved
    assert not saved["public"]["imagery_authorized"]
    assert not saved["public"]["regional_scoring"]
    assert saved["public"]["proposed_context_side_px"] == 572
    with pytest.raises(ValueError, match="Online"):
        study.report(online=True)


def test_directory_read_is_metadata_only(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # One classic TIFF directory. No tile bytes exist in the mock archive.
    tags = {
        256: 1024,
        257: 1024,
        258: 16,
        262: 1,
        322: 1024,
        323: 1024,
        324: 512,
        325: 1024,
    }
    body = struct.pack("<2sHIH", b"II", 42, 8, len(tags))
    body += b"".join(struct.pack("<HHII", k, 4, 1, v) for k, v in tags.items())
    obj = Measurement("measurement/iw-hh.tiff", 1536, "1" * 32)

    def request(prefix: str, item: Measurement, offset: int, length: int) -> bytes:
        assert item == obj and offset + length <= len(body)
        return body[offset : offset + length]

    monkeypatch.setattr(archive, "_range", request)
    header = archive._Directory(tmp_path, "test/", obj, True)
    assert header.ranges({(0, 0)}) == [[0, 0, 512, 1024]]
    with pytest.raises(ValueError, match="directory budget"):
        header.read_window(0, 0, 572, 572, allowed_tiles={(0, 0)})
    monkeypatch.setattr(
        archive, "_range", lambda *args: pytest.fail("Unexpected fetch")
    )
    assert archive._Directory(tmp_path, "test/", obj, False).spans == header.spans
    (tmp_path / "directory/iw-hh/0-8.bin").write_bytes(b"short")
    with pytest.raises(ValueError, match="Incomplete"):
        archive._Directory(tmp_path, "test/", obj, False)


def test_orbit_and_site_reuse() -> None:
    rows = [
        dict(
            group=f"S1A_00000{i}_123456",
            zone="offshore" if i >= 2 else "coastal",
            center_lon_lat=[-60 + i * 1.5, 54],
        )
        for i in range(4)
    ]
    assert archive._spacing(rows) > 50000
    with pytest.raises(ValueError, match="balanced"):
        archive._spacing(rows[:3] + [dict(rows[3], group="S1A_000001_FFFFFF")])
    with pytest.raises(ValueError, match="geographic"):
        archive._spacing(rows[:3] + [dict(rows[3], center_lon_lat=[-60, 54.1])])


def test_own_metadata_exception_never_covers_measurements(tmp_path: Path) -> None:
    rows = [dict(group="S1A_123456_012345")]
    folder = tmp_path / "S1A_123456_AAAAAA"
    (folder / "annotation").mkdir(parents=True)
    assert not archive._exposures((tmp_path,), {folder}, rows)["exhaustive_clearance"]
    with pytest.raises(ValueError, match="staged"):
        archive._exposures((tmp_path,), set(), rows)
    (folder / "measurement").mkdir()
    with pytest.raises(ValueError, match="staged"):
        archive._exposures((tmp_path,), {folder}, rows)


def test_zip_contains_only_review_and_source_notice(tmp_path: Path) -> None:
    source = tmp_path / "source"
    pack.package(
        {f"hidden-{i}": np.full((2, 512, 512), i, dtype="<f4") for i in range(8)},
        source,
        create=True,
    )
    packet = source / "review"
    checksum = hashlib.sha256((packet / "manifest.json").read_bytes()).hexdigest()
    root = tmp_path / "new"
    result = study._handoff(packet, root, checksum, create=True)
    assert result == study._handoff(packet, root, checksum, create=False)
    assert not (root / "returns").exists()
    assert result["handoff_sha256"] == digest(
        json.loads((root / "handoff.json").read_bytes())
    )
    with ZipFile(root / "reader.zip") as z:
        assert set(z.namelist()) == {"review/" + p.name for p in packet.iterdir()} | {
            "NOTICE.txt"
        }
        assert b"Copernicus" in z.read("NOTICE.txt")
        for p in packet.iterdir():
            assert z.read("review/" + p.name) == p.read_bytes()
    (root / "reader.zip").write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed preparation"):
        study._handoff(packet, root, checksum, create=True)
    (packet / "key.json").write_bytes(b"private")
    with pytest.raises(ValueError, match="inventory"):
        study._handoff(packet, root, checksum, create=False)


def test_frozen_aggregate_is_private_by_construction() -> None:
    local = json.loads(study.RECEIPT.read_bytes())["local"]
    assert (
        digest(local)
        == "535b37d891c0576a0f15aa192d8d45d62cb2a805a484d3481111fb105c56505f"
    )
    archive_plan = local["archive"]
    assert archive_plan["catalogue_matches"] == 4
    assert archive_plan["planned_tiles"] == 12
    assert archive_plan["max_storage_bound_m"] < 20000
    assert archive_plan["validated_radar_water_km2"] is None
    assert archive_plan["measurement_tiles_requested"] == 0
    assert not archive_plan["local_exposure_scan"]["exhaustive_clearance"]
    assert not local["halo"]["extended_support_verified"]
    assert local["size"]["independently_verified_hull_lengths"] == 0
    for token in (
        "mmsi",
        "source_order",
        "center_lon_lat",
        ".SAFE",
        "D:/",
        "G:/",
        "reader_code",
        "tile_xy_offset_length",
    ):
        assert token not in json.dumps(local)
