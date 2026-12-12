"""Offline checks for open archive metadata, without any image requests."""

import json
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_archive as archive

NAME = "S1A_IW_GRDH_1SDV_20230102T123456_20230102T123521_012345_000024_ABC4.SAFE"
PREFIX = archive._prefix(NAME, "DV")


def _objects(prefix: str) -> dict[str, Any]:
    return {key: [100, "a" * 32] for key in archive._required(prefix)}


def _xml(prefix: str) -> bytes:
    items = "".join(
        f'<Contents><Key>{prefix}{k}</Key><ETag>"{e}"</ETag><Size>{n}</Size></Contents>'
        for k, (n, e) in sorted(_objects(prefix).items())
    )
    return f"""<ListBucketResult xmlns="http://s3.amazonaws.com/doc/2006-03-01/">
       <Name>sentinel-s1-l1c</Name><Prefix>{prefix}</Prefix><IsTruncated>false</IsTruncated>
       <KeyCount>6</KeyCount>{items}</ListBucketResult>""".encode()


def test_modes_and_calendar() -> None:
    assert PREFIX == f"GRD/2023/1/2/IW/DV/{NAME[:-5]}/"
    hh = archive._prefix(NAME.replace("1SDV", "1SDH"), "DH")
    for prefix in (PREFIX, hh):
        assert archive._parse(_xml(prefix), prefix) == _objects(prefix)
    with pytest.raises(ValueError):
        archive._prefix(NAME, "DH")
    with pytest.raises(ValueError):
        archive._prefix(NAME.replace(".SAFE", "_COG.SAFE"), "DV")


@pytest.mark.parametrize(
    "old,new",
    [
        ("false", "true"),
        ("sentinel-s1-l1c", "invalid"),
        ("<KeyCount>6", "<KeyCount>8"),
        ("<Key>GRD/", "<Key>bad/"),
        ("iw-vv.tiff", "iw-hh.tiff"),
        ("iw-vv.tiff", "iw-vh.tiff"),
        ("100</Size>", "0</Size>"),
        ("a" * 32, "not-an-etag"),
    ],
)
def test_reject_incomplete_or_changed_listing(old: str, new: str) -> None:
    with pytest.raises(ValueError):
        archive._parse(_xml(PREFIX).replace(old.encode(), new.encode()), PREFIX)


def test_offline_and_live_drift(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    monkeypatch.setattr(archive, "OUTPUT", tmp_path / "results")
    hh = archive._prefix(NAME.replace("1SDV", "1SDH"), "DH")
    prefixes = {"central": PREFIX, "M184": hh}
    monkeypatch.setattr(archive, "select", lambda: prefixes)
    for folder, name in (("vv_discovery", "central"), ("hh_inventory", "M184")):
        (tmp_path / folder).mkdir()
        (tmp_path / folder / "listings.json").write_text(
            json.dumps({name: _objects(prefixes[name])})
        )
    monkeypatch.setattr(archive, "_live", lambda _: pytest.fail("Unexpected download"))
    assert archive.main([]) == 0
    (receipt,) = (tmp_path / "results").glob("*/public_summary.json")
    summary = json.loads(receipt.read_bytes())
    assert summary["object_bytes_verified"] is False
    assert summary["entries"]["central"]["measurement_bytes"] == 200
    assert NAME[:-5] not in str(summary)
    assert archive.main(["--verify", str(receipt)]) == 0
    monkeypatch.setattr(archive, "_live", _objects)
    assert archive.main(["--check-live"]) == 0
    monkeypatch.setattr(archive, "_live", lambda _: {})
    assert archive.main(["--check-live"]) == 1
    receipt.with_name("private.json").write_text("{}")
    assert archive.main(["--verify", str(receipt)]) == 1


def test_online_initialization_then_offline(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(archive, "ROOT", tmp_path)
    monkeypatch.setattr(archive, "OUTPUT", tmp_path / "runs")
    hh = archive._prefix(NAME.replace("1SDV", "1SDH"), "DH")
    monkeypatch.setattr(archive, "select", lambda: {"east": PREFIX, "M184": hh})
    monkeypatch.setattr(archive, "_live", _objects)
    assert archive.main([]) == 1
    assert archive.main(["--hh-only", "--check-live"]) == 0
    assert not (tmp_path / "vv_discovery/listings.json").exists()
    assert archive.main(["--hh-only"]) == 0
    assert archive.main(["--check-live"]) == 0
    monkeypatch.setattr(archive, "_live", lambda _: pytest.fail("Unexpected request"))
    assert archive.main([]) == 0
    records = json.loads((tmp_path / "vv_discovery/listings.json").read_bytes())
    assert records == {"east": _objects(PREFIX)}
