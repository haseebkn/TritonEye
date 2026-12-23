"""Phase 5 VV/VH intake against synthetic tiled rasters and public API fixtures."""

from __future__ import annotations

import hashlib
import io
import json
import struct
import zlib
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase5_vv as vv
from tests.unit.test_navigation_intake import _fake

Row = dict[str, Any]


def _raster(value: int) -> bytes:
    # 4x4 Deflate tiles of 1024 px. Only four tiles intersect the test crop.
    block = zlib.compress(struct.pack("<H", value) * 1024**2)
    tags = {256: 4096, 257: 4096, 258: 16, 259: 8, 262: 1, 322: 1024, 323: 1024}
    count = len(tags) + 2
    start = 10 + count * 12 + 4
    raw = b"II" + struct.pack("<HIH", 42, 8, count)
    raw += b"".join(struct.pack("<HHII", k, 4, 1, v) for k, v in tags.items())
    raw += struct.pack("<HHIIHHIII", 324, 4, 16, start, 325, 4, 16, start + 64, 0)
    raw += b"".join(struct.pack("<I", start + 128 + i * len(block)) for i in range(16))
    return raw + struct.pack("<I", len(block)) * 16 + block * 16


@pytest.fixture
def survey(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Row:
    src = tmp_path / "source"
    hit = _fake(src, "VV")
    _fake(src, "VH")
    (src / "measurement").mkdir()
    for i, pol in enumerate(("vv", "vh")):
        (src / "measurement" / f"iw-{pol}.tiff").write_bytes(_raster(30 + i))
    name = hit["product_name"]
    prefix = vv.archive._prefix(name, "DV")
    row = {
        "group": "S1A_044605_0552FF",
        "site": "west",
        "name": name,
        "prefix": prefix,
        "prior_listing": False,
    }
    directory = tmp_path / "browser"
    directory.mkdir()
    listing = {}
    (directory / "unrelated").write_bytes(b"other")
    for i, key in enumerate(sorted(vv.archive._required(prefix))):
        data = (src / key).read_bytes()
        (directory / f"download ({i})").write_bytes(data)
        listing[key] = [len(data), hashlib.md5(data, usedforsecurity=False).hexdigest()]
    normalized = tmp_path / "listing.json"
    normalized.write_bytes(vv._json(listing))
    monkeypatch.setattr(vv, "OUTPUT", tmp_path / "work" / "vv")
    monkeypatch.setattr(vv, "plan", lambda: [row])
    monkeypatch.setattr(
        vv.intake,
        "_selection",
        lambda s, p: {
            "candidate": hit,
            "bands": ["VV", "VH"],
            "radius_m": 15000,
        },
    )
    monkeypatch.setattr(vv.intake, "_guard", lambda *_: {"dependent_groups": []})
    return {
        "row": row,
        "dir": directory,
        "src": src,
        "file": normalized,
        "listing": listing,
        "args": ["--group", row["group"]],
        "out": vv.OUTPUT / row["group"],
    }


@pytest.mark.parametrize("ephemeral", [True, False])
def test_calibration_replay_and_tamper(survey: Row, ephemeral: bool) -> None:
    args = [
        *survey["args"],
        "--listing",
        str(survey["file"]),
        "--import-dir",
        str(survey["dir"]),
    ]
    if ephemeral:
        args.append("--ephemeral")
    assert vv.main(args) == 0
    assert vv.main(["--all", "--verify"]) == 0
    public, private = vv.verify(survey["row"])
    assert public["measurement_verification"] == "whole_objects"
    assert public["shape"] == [2, 512, 512]
    assert public["verified_objects"] == 6
    assert public["calibration"]["VV"]["checked_pixels"] == 257
    assert public["source_bytes"] == sum(x[0] for x in survey["listing"].values())
    assert public["labels_admitted"] == public["operational_alerts"] == 0
    assert len(private["source_sha256"]) == 6
    assert private["window"] == [1793, 1825, 512, 512]
    assert len(list(survey["dir"].iterdir())) == 7
    out = survey["out"]
    assert (out / "measurement").exists() is not ephemeral
    values = np.load(out / "sigma0.npy", allow_pickle=False)
    assert np.all(values[0] < values[1])
    tile = next((out / "ranges").rglob("*.bin"))
    tile.write_bytes(b"tamper")
    assert vv.main([*survey["args"], "--verify"]) == 1


def test_range_only(survey: Row, monkeypatch: pytest.MonkeyPatch) -> None:
    args = [*survey["args"], "--listing", str(survey["file"])]
    assert (
        vv.main([*args, "--import-files", *map(str, survey["src"].rglob("*.xml"))]) == 2
    )
    retrieved = []

    def fetch(prefix: str, item: vv.Measurement, offset: int, size: int) -> bytes:
        assert prefix == survey["row"]["prefix"]
        retrieved.append(size)
        return (survey["src"] / item.filename).read_bytes()[offset : offset + size]  # type: ignore[no-any-return]

    monkeypatch.setattr(vv, "_range", fetch)
    assert vv.main([*args, "--range-download"]) == 0
    monkeypatch.setattr(vv, "_range", lambda *_: pytest.fail("Network during replay"))
    public, private = vv.verify(survey["row"])
    assert public["measurement_verification"] == "conditional_ranges"
    assert public["verified_objects"] == 4
    assert public["retained_tiff_bytes"] == sum(retrieved)
    assert public["source_bytes"] < sum(x[0] for x in survey["listing"].values())
    assert all(k.endswith(".xml") for k in private["source_sha256"])
    assert public["shape"] == [2, 512, 512]


def test_refuse_before_reading_pixels(
    survey: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        vv.intake,
        "_guard",
        lambda *_: (_ for _ in ()).throw(ValueError("protected scene")),
    )
    monkeypatch.setattr(vv.Raster, "read_window", lambda *a, **k: pytest.fail("read"))
    assert (
        vv.main(
            [
                *survey["args"],
                "--listing",
                str(survey["file"]),
                "--import-dir",
                str(survey["dir"]),
                "--ephemeral",
            ]
        )
        == 1
    )
    assert not (survey["out"] / "public_summary.json").exists()


def test_partial_resume_and_listing_drift(survey: Row) -> None:
    args = [*survey["args"], "--listing", str(survey["file"])]
    objects = sorted(survey["src"].rglob("*.xml"))
    assert vv.main([*args, "--import-files", str(objects[0])]) == 2
    assert vv.main([*args, "--import-files", str(objects[0])]) == 2
    updated = survey["listing"]
    updated["measurement/iw-vh.tiff"][0] += 1
    survey["file"].write_bytes(vv._json(updated))
    assert vv.main(args) == 1
    assert vv.main(["--group", "../unexpected"]) == 1
    assert vv.main(["--all", "--verify"]) == 2


def test_xml_listing_and_multipart(survey: Row) -> None:
    prefix = survey["row"]["prefix"]
    items = "".join(
        f"<Contents><Key>{prefix}{k}</Key><Size>{v[0]}</Size>"
        f'<ETag>"{v[1]}"</ETag></Contents>'
        for k, v in survey["listing"].items()
    )
    raw = (
        f"<ListBucketResult><Name>sentinel-s1-l1c</Name><Prefix>{prefix}</Prefix>"
        "<KeyCount>6</KeyCount><IsTruncated>false</IsTruncated>"
        f"{items}</ListBucketResult>"
    )
    path = survey["file"]
    path.write_text(raw)
    assert vv._parse_listing(path, survey["row"]) == survey["listing"]
    path.write_text(raw.replace(prefix, "elsewhere/"))
    with pytest.raises(ValueError, match="listing"):
        vv._parse_listing(path, survey["row"])
    data = survey["listing"]
    data["measurement/iw-vv.tiff"][1] += "-3"
    path.write_text(json.dumps(data))
    with pytest.raises(ValueError, match="multipart"):
        vv._listing(survey["row"], path)


@pytest.mark.parametrize("fault", ["", "status", "etag", "span", "size", "short"])
def test_conditional_range(fault: str, monkeypatch: pytest.MonkeyPatch) -> None:
    item = vv.Measurement("measurement/iw-vv.tiff", 100, "b" * 32)
    match = f'"{item.etag}"'

    class Response(io.BytesIO):
        status = 200 if fault == "status" else 206

        def getheader(self, key: str) -> str:
            return {
                "ETag": "wrong" if fault == "etag" else match,
                "Content-Range": "wrong" if fault == "span" else "bytes 4-6/100",
                "Content-Length": "4" if fault == "size" else "3",
            }[key]

    class Connection:
        def request(self, method: str, path: str, headers: dict[str, str]) -> None:
            assert method == "GET" and path == "/fixture/" + item.filename
            assert headers == {"If-Match": match, "Range": "bytes=4-6"}

        def getresponse(self) -> Response:
            return Response(b"ab" if fault == "short" else b"abc")

        def close(self) -> None:
            pass

    monkeypatch.setattr(vv, "HTTPSConnection", lambda *a, **k: Connection())
    if not fault:
        assert vv._range("fixture/", item, 4, 3) == b"abc"
    else:
        with pytest.raises(ValueError):
            vv._range("fixture/", item, 4, 3)


def test_batch_rechecks_sources_and_radius(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    land = tmp_path / "base.shp"
    prj = land.with_suffix(".prj")
    land.write_bytes(b"land")
    prj.write_bytes(b"crs")
    monkeypatch.setattr(vv.water, "_LAND", land)
    monkeypatch.setattr(vv.water, "_LAND_SHA", hashlib.sha256(b"land").hexdigest())
    monkeypatch.setattr(vv.water, "_PRJ_SHA", hashlib.sha256(b"crs").hexdigest())
    calls = []
    scopes: list[Any] = []

    def check(*args: float) -> Row:
        calls.append(args)
        return {"water_eligible": True}

    monkeypatch.setattr(vv.water, "check_water", check)
    monkeypatch.setattr(vv.water, "_screen_scope", lambda *a: scopes.append(a))
    batch = vv.SurveyBatch()
    batch.check(-52, 46, 15000)["water_eligible"] = False
    assert batch.check(-52, 46, 15000)["water_eligible"] is True
    assert len(calls) == len(scopes) == 1
    batch.check(-52, 46, 14000)
    batch.check(-53, 46, 15000)
    assert len(calls) == 3
    land.write_bytes(b"fake")
    with pytest.raises(ValueError, match="polygons"):
        batch.check(-52, 46, 15000)
    prj.write_bytes(b"new")
    with pytest.raises(ValueError, match="CRS"):
        batch.check(-52, 46, 15000)


def test_plan_excludes_only_original_central_and_no_duplicate_groups(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    leads: list[Row] = []
    for i in range(48):
        name = (
            f"S1A_IW_GRDH_1SDV_20220818T093215_20220818T093221_044605_{i:06X}_ED63.SAFE"
        )
        leads.append(
            {
                "representative": {
                    "Name": name,
                    "ContentDate": {"Start": "2022-08-18T09:32:15Z"},
                },
                "sites": ["central" if i % 2 == 0 else "west"],
                "group": f"S1A_044605_{i:06X}",
            }
        )
    monkeypatch.setattr(vv, "OUTPUT", tmp_path / "vv")
    monkeypatch.setattr(vv.archive, "_source", lambda *_: {"leads": leads})
    monkeypatch.setattr(
        vv.archive,
        "select",
        lambda: {
            label: vv.archive._prefix(leads[i]["representative"]["Name"], "DV")
            for i, label in enumerate(("central", "west"))
        },
    )
    assert vv.main(["--plan"]) == 0
    rows = json.loads((tmp_path / "vv_plan.json").read_bytes())
    assert len(rows) == 47 and all(r["group"] != leads[0]["group"] for r in rows)
    assert sum(r["prior_listing"] for r in rows) == 1
    assert all(len(r["urls"]) == 6 for r in rows)
    leads[-1] = leads[-2]
    assert vv.main(["--plan"]) == 1


def test_offline_missing_xml_or_corrupt_array_refused(survey: Row) -> None:
    assert (
        vv.main(
            [
                *survey["args"],
                "--listing",
                str(survey["file"]),
                "--import-dir",
                str(survey["dir"]),
                "--ephemeral",
            ]
        )
        == 0
    )
    out = survey["out"]
    sigma = out / "sigma0.npy"
    original = sigma.read_bytes()
    sigma.write_bytes(original[:-1] + bytes([original[-1] ^ 1]))
    with pytest.raises(ValueError, match="mismatch"):
        vv.verify(survey["row"])
    sigma.write_bytes(original)
    (out / "annotation/iw-vh.xml").unlink()
    with pytest.raises(ValueError, match="Incomplete inputs"):
        vv.verify(survey["row"])


def test_ephemeral_download_uses_only_its_own_temporaries(
    survey: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    out: Path = survey["out"]
    existing = "measurement/iw-vv.tiff"
    stage = vv.intake._stage
    objects = vv._listing(survey["row"], survey["file"])
    stage(out, survey["row"]["prefix"], objects[existing], survey["src"] / existing)
    seen: list[Path] = []

    def download(
        folder: Path, prefix: str, item: vv.Measurement, source: Path | None
    ) -> None:
        assert source is None
        if item.filename.endswith(".tiff") and item.filename != existing:
            seen.append(folder)
        stage(folder, prefix, item, survey["src"] / item.filename)

    monkeypatch.setattr(vv.intake, "_stage", download)
    assert vv.main(["--all", "--download", "--ephemeral"]) == 0
    assert len(seen) == 1 and seen[0].parent == out and not seen[0].exists()
    assert (out / existing).read_bytes() == (survey["src"] / existing).read_bytes()
    assert not (out / "measurement/iw-vh.tiff").exists()
    monkeypatch.setattr(vv.intake, "_stage", lambda *_: pytest.fail("Re-download"))
    assert vv.main(["--all", "--download", "--ephemeral"]) == 0


def test_no_network_or_write_on_missing_verification(
    survey: Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vv.archive, "_live", lambda *_: pytest.fail("Listing GET"))
    monkeypatch.setattr(vv, "_range", lambda *_: pytest.fail("TIFF GET"))
    monkeypatch.setattr(vv.intake, "_stage", lambda *_: pytest.fail("Object GET"))
    assert vv.main(["--all", "--verify"]) == 2
    assert vv.main(survey["args"]) == 2
    assert not survey["out"].exists()
