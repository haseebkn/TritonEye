"""Test the repeat-pass inventory and preflight with no imagery downloads."""

import hashlib
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import hh_hv_fresh as fresh
from agents import hh_hv_repeats as repeats
from tests.unit.test_navigation_intake import _fake, _item


def test_public_download_uses_only_manifest_and_requires_opt_in(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    requested = []

    def record(
        folder: Path, prefix: str, item: repeats.Measurement, source: Path | None
    ) -> None:
        assert source is None and folder.parent == tmp_path
        assert folder.name in repeats.SITES
        requested.append((prefix + item.filename, item.size, item.etag))

    monkeypatch.setattr(repeats, "OUTPUT", tmp_path)
    monkeypatch.setattr(repeats.intake, "_stage", record)
    assert repeats.main(["--audit"]) == 2
    assert not requested
    # The mock transfers nothing, so a post-transfer audit must still fail.
    assert repeats.main(["--download"]) == 2
    expected = {
        (repeats.archive._prefix(r["name"], "DH") + key, size, tag)
        for r in json.loads(repeats.CONFIG.read_bytes()).values()
        for key, (size, tag) in r["files"].items()
    }
    assert len(requested) == 12 and set(requested) == expected


def test_distinct_repeat_listings_and_integrity(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    assert repeats.main(["--urls"]) == 0
    urls = json.loads(capsys.readouterr().out)
    assert len(urls) == len(set(urls)) == 12
    for day in ("8/18", "12/4"):
        root = f"https://{repeats.archive.HOST}/GRD/2023/{day}/IW/DH/S1A_IW_GRDH_1SDH"
        assert sum(url.startswith(root) for url in urls) == 6
    with pytest.raises(ValueError, match="Unknown repeat"):
        repeats.audit("../argentia")
    config = json.loads(repeats.CONFIG.read_bytes())
    config["december_2023"]["files"]["measurement/iw-hv.tiff"][0] += 1
    changed = tmp_path / "changed.json"
    changed.write_text(json.dumps(config))
    monkeypatch.setattr(repeats, "CONFIG", changed)
    assert repeats.main(["--urls"]) == 1
    assert repeats.main(["--audit"]) == 1


def test_download_order_identity_and_incomplete_pass(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    body = {"summer_2023": b"abcd", "december_2023": b"1234"}
    key = "annotation/iw-hv.xml"

    def manifest(site: str) -> fresh.Manifest:
        return site + "/", {key: _item(key, body[site])}

    monkeypatch.setattr(repeats, "OUTPUT", tmp_path / "cache")
    monkeypatch.setattr(repeats, "_manifest", manifest)
    first, second = tmp_path / "a (2).xml", tmp_path / "b.xml"
    first.write_bytes(body["december_2023"])
    second.write_bytes(body["summer_2023"])
    assert repeats.main(["--import-files", str(first)]) == 2
    with pytest.raises(ValueError, match="Six verified"):
        repeats.prepare("summer_2023")
    assert repeats.main(["--import-files", str(second), str(first)]) == 0
    assert repeats.main(["--audit"]) == 0
    for name, receipt in repeats.audit().items():
        assert receipt["source_sha256"] == {key: hashlib.sha256(body[name]).hexdigest()}
        assert not receipt["pixels_decoded"]
    assert repeats.main(["--import-files", str(first), str(first)]) == 1
    (repeats.OUTPUT / "summer_2023" / key).write_bytes(b"bad!")
    assert repeats.main(["--audit"]) == 1


@pytest.mark.parametrize("site", repeats.SITES)
def test_pinned_catalogue_covers_aliases_and_uses_fixed_terminal(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, site: str
) -> None:
    name = repeats._entry(site)["name"]
    rows = [
        {"Name": name, "Id": "native", "ContentDate": {"Start": "t0", "End": "t1"}},
        {"Name": name.replace(".SAFE", "_COG.SAFE"), "Id": "alias"},
        {"Name": fresh.NAMES["argentia"], "Id": "other"},
    ]
    source = tmp_path / "catalogue.json"
    raw = json.dumps([{"page": {"value": rows}}]).encode()
    source.write_bytes(raw)
    monkeypatch.setattr(repeats, "ROOT", tmp_path)
    monkeypatch.setitem(
        repeats._CATALOGUES, site, (source.name, hashlib.sha256(raw).hexdigest())
    )
    selection = repeats._selection(site)
    hit = selection["candidate"]
    assert selection["ids"] == ["alias", "native"]
    assert hit["product_name"] == name
    assert (hit["lon"], hit["lat"]) == fresh.ARGENTIA
    source.write_bytes(raw + b" ")
    with pytest.raises(ValueError, match="catalogue"):
        repeats._selection(site)


def _annotations(folder: Path) -> dict[str, Any]:
    hit = _fake(folder, "HH")
    _fake(folder, "HV")
    for path in (folder / "annotation").rglob("*.xml"):
        raw = path.read_text().replace("44605", "49928")
        raw = raw.replace(
            "</product>",
            "<generalAnnotation><productInformation><pass>Descending</pass>"
            "</productInformation></generalAnnotation></product>",
        )
        path.write_text(raw)
    hit["product_name"] = hit["product_name"].replace("044605", "049928")
    hit.update(product_id="s1a", acquisition_group="native")
    return hit


@pytest.mark.parametrize(
    "before,after",
    [("Descending", "Ascending"), ("S1A", "S1B"), ("49928", "50103")],
)
def test_both_verified_annotations_must_match_the_orbit(
    tmp_path: Path, before: str, after: str
) -> None:
    hit = _annotations(tmp_path)
    path = tmp_path / "annotation/iw-hv.xml"
    path.write_text(path.read_text().replace(before, after))
    with pytest.raises(ValueError, match="orbit"):
        repeats._orbit(tmp_path, hit["product_name"])


def test_different_relative_orbit_even_if_absolute_orbit_matches_name(
    tmp_path: Path,
) -> None:
    hit = _fake(tmp_path, "HH")
    path = tmp_path / "annotation/iw-hh.xml"
    path.write_text(
        path.read_text().replace(
            "</product>",
            "<generalAnnotation><productInformation><pass>Descending</pass>"
            "</productInformation></generalAnnotation></product>",
        )
    )
    with pytest.raises(ValueError, match="orbit"):
        repeats._orbit(tmp_path, hit["product_name"])


def test_protected_area_stops_repeat_before_either_band_decodes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    site = "summer_2023"
    hit = _annotations(tmp_path / site)
    monkeypatch.setattr(repeats, "OUTPUT", tmp_path)
    monkeypatch.setattr(
        repeats, "_selection", lambda s: {"candidate": hit, "bands": ["HH", "HV"]}
    )
    monkeypatch.setattr(
        repeats,
        "audit",
        lambda s: {
            "missing": [],
            "source_bytes": 5,
            "source_sha256": {},
            "source_url": "url",
        },
    )
    decoded = []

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
            decoded.append(self.name)
            return np.full((512, 512), 20, dtype=np.uint16)

    def reject(place: str, *args: Any) -> None:
        assert place == "argentia"
        raise ValueError("Protected area")

    monkeypatch.setattr(fresh, "Raster", Raster)
    monkeypatch.setattr(fresh, "_guard", reject)
    with pytest.raises(ValueError, match="Protected"):
        repeats.prepare(site)
    assert not decoded
    monkeypatch.setattr(fresh, "_guard", lambda *args: {})
    info, values = repeats.prepare(site)
    assert decoded == ["iw-hh", "iw-hv"]
    assert info["orbit_direction"] == "DESCENDING"
    assert info["relative_orbit_number"] == 156
    assert info["geographic_group"] == "argentia"
    assert info["site"] == site and info["center_source"] == fresh.TERMINAL
    assert info["inventory_sha256"] == repeats.INVENTORY_SHA256
    assert info["catalogue_sha256"] == fresh.CATALOGUE
    assert info["sigma0_sha256"] == hashlib.sha256(values.tobytes()).hexdigest()
    assert info["training_approved"] is False and info["operational_alerts"] == 0
