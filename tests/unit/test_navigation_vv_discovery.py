"""Metadata-only VV/VH coverage. No network, SAR rasters or labels required."""

import json
from datetime import date
from hashlib import sha256
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from agents import navigation_vv_discovery as vv
from agents.artifacts import digest

_Row = dict[str, Any]
_GROUP = "S1A_003456_00ABCD"


def _box(x: float, y: float, width: float = 0.5) -> _Row:
    a, b = x - width, y - width
    c, d = x + width, y + width
    return {
        "type": "Polygon",
        "coordinates": [[[a, b], [c, b], [c, d], [a, d], [a, b]]],
    }


def _scene(i: int = 1, pol: str = "DV", geometry: _Row | None = None) -> _Row:
    suffix = "BEEF_COG" if i > 1 else "ABCD"
    return {
        "Id": str(UUID(int=i)),
        "Name": (
            f"S1A_IW_GRDH_1S{pol}_20240612T000005_20240612T000030_"
            f"003456_00ABCD_{suffix}.SAFE"
        ),
        "ContentDate": {"Start": "2024-06-12T00:00:05Z", "End": "2024-06-12T00:00:30Z"},
        "GeoFootprint": geometry or _box(-54, 49),
        "Online": True,
    }


@pytest.fixture
def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> _Row:
    state: _Row = {
        "products": [_scene(2), _scene(), _scene(3, "DH")],
        "navigation": [
            {
                "acquisition_group": "another",
                "lon": -51,
                "lat": 49,
                "movement_buffer_m": 1500,
            }
        ],
        "prior": set(),
        "seen": set(),
        "held": [_box(-58, 47)],
        "area": _box(-57, 50),
        "water": True,
    }

    def inventory(ids: set[str]) -> tuple[list[_Row], list[_Row], set[str], _Row]:
        return (
            [{"geometry": state["area"]}],
            state["held"],
            state["prior"],
            {"prior_metadata_uuid_match": bool(ids & state["seen"])},
        )

    monkeypatch.setattr(vv, "OUTPUT", tmp_path)
    monkeypatch.setattr(vv, "_SITES", {"sample": (-54, 49)})
    monkeypatch.setattr(vv, "_inventory", inventory)
    monkeypatch.setattr(
        vv,
        "_historical",
        lambda area: ({"test": state["products"]}, state["navigation"]),
    )
    monkeypatch.setattr(
        vv, "check_water", lambda *args: {"water_eligible": state["water"]}
    )
    monkeypatch.setattr(
        vv.PublicCache, "_download", lambda *a: pytest.fail("unexpected download")
    )
    return state


def test_coverage_aggregates_do_not_leak_proposals(replay: _Row) -> None:
    result, local = vv.assess()
    counts = result["totals"]
    assert counts["vv_vh_records"] == 2
    assert counts["confirmed_aliases_removed"] == 1
    assert counts["coverage_only_datatakes"] == counts["coverage_only_slices"] == 1
    assert result["by_year"] == {"2024": 1}
    assert local["leads"][0]["representative"]["Id"] == _scene()["Id"]
    assert result["private_evidence_sha256"] == digest(local)
    assert result["labels_admitted"] == result["new_vessel_matches"] == 0
    assert not result["identity_verified"] and not result["valid_pixels_verified"]
    assert not result["imagery_cleared"] and not result["split_assigned"]
    assert all(
        s not in json.dumps(result)
        for s in (_GROUP, _scene()["Id"], "GeoFootprint", '"lon"', '"lat"')
    )


@pytest.mark.parametrize(
    "case", ["prior", "navigation", "only_hh", "offline", "small", "held"]
)
def test_nonqualifying_groups_remain_excluded(replay: _Row, case: str) -> None:
    if case == "prior":
        replay["prior"].add(_GROUP)
    elif case == "navigation":
        replay["navigation"][0]["acquisition_group"] = _GROUP
    elif case == "offline":
        replay["products"][0]["Online"] = False
    elif case == "small":
        replay["products"] = [_scene(geometry=_box(-54, 49, 0.01))]
    elif case == "held":
        # Site stays clear, but the proposed slice intersects a held-out swath.
        replay["held"] = [_box(-54.49, 49, 0.04)]
    else:
        replay["products"] = [_scene(pol="DH")]
    public, private = vv.assess()
    assert public["totals"]["coverage_only_datatakes"] == 0
    assert not private["leads"]


def test_geometry_consensus_uses_every_variant(replay: _Row) -> None:
    multi = {"type": "MultiPolygon", "coordinates": [_box(-54, 49)["coordinates"]]}
    replay["products"] = [_scene(), _scene(2, geometry=multi)]
    public, _ = vv.assess()
    assert public["totals"]["retained_variants"] == 2
    assert public["totals"]["coverage_only_slices"] == 1
    replay["products"][1]["GeoFootprint"] = _box(-53, 49)
    assert vv.assess()[0]["totals"]["no_eligible_site_datatakes"] == 1


def test_a_conflicting_interval_cannot_escape_variant_consensus(replay: _Row) -> None:
    replay["products"][0]["ContentDate"]["End"] = "2024-06-12T00:00:30.12Z"
    with pytest.raises(ValueError, match="precise times"):
        vv.assess()


def test_both_bundles_must_match_their_original_evidence(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(vv, "ROOT", tmp_path)
    area = _box(-54, 49)
    (url,) = vv.catalogue_urls([date(2024, 6, 12)], area)
    page = {"@odata.count": 1, "value": [_scene()]}
    for label, base, pin, doc, loader in (
        ("a", tmp_path, "PHASE2_RUN", "PHASE2", "_bundle"),
        ("b", tmp_path / "expansion", "_EXPANSION", "_DOC", "_pages"),
    ):
        base.mkdir(exist_ok=True)
        records = {label: {"url": url, "page": page}}
        data = vv._json(records)
        (base / "catalogue.json").write_bytes(data)
        private = {
            "catalogue_bundle_sha256": sha256(data).hexdigest(),
            "voyages": {
                label: {
                    "catalogue": [
                        {
                            "url": url,
                            "method": "browser_rendered_json",
                            "page_sha256": digest(page),
                        }
                    ],
                    "candidates": [
                        (
                            {"coarse": {"value": label}}
                            if label == "b"
                            else {"value": label}
                        )
                    ],
                }
            },
        }
        public = {
            "private_evidence_sha256": digest(private),
            "area_sha256": digest(area),
        }
        folder = base / "runs" / digest(public)
        folder.mkdir(parents=True)
        (folder / "private.json").write_bytes(vv._json(private))
        receipt = folder / "public_summary.json"
        receipt.write_bytes(vv._json(public))
        monkeypatch.setattr(vv, pin, digest(public))
        monkeypatch.setattr(vv, doc, receipt)
        monkeypatch.setattr(
            vv,
            loader,
            lambda p: (json.loads(p.read_bytes()), sha256(p.read_bytes()).hexdigest()),
        )
    entries, protected = vv._historical(area)
    assert sorted(entries) == ["a", "b"]
    assert protected == [{"value": "a"}, {"value": "b"}]
    (tmp_path / "expansion" / "catalogue.json").write_text("{}")
    with pytest.raises(ValueError, match="Unverified"):
        vv._historical(area)


@pytest.mark.parametrize(
    "case", ["alias", "duplicate", "water", "old_area", "navigation_area", "near_sites"]
)
def test_invalid_inputs_fail_closed(
    replay: _Row, case: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    if case == "alias":
        replay["seen"].add(_scene(2)["Id"])
    elif case == "duplicate":
        replay["products"].append(_scene(geometry=_box(-53, 49)))
    elif case == "water":
        replay["water"] = False
    elif case == "old_area":
        replay["area"] = _box(-54.4, 49, 0.3)
    elif case == "navigation_area":
        replay["navigation"][0]["lon"] = -54.2
    else:
        monkeypatch.setitem(vv._SITES, "close", (-54.01, 49))
    assert vv.main([]) == 1
    assert not (vv.OUTPUT / "runs").exists()


def test_cli_exact_replay_and_corruption(replay: _Row) -> None:
    assert vv.main([]) == 0
    (receipt,) = vv.OUTPUT.glob("runs/*/public_summary.json")
    assert vv.main(["--verify", str(receipt)]) == 0
    receipt.with_name("private.json").write_text("{}")
    assert vv.main(["--verify", str(receipt)]) == 1
    assert vv.main([]) == 1
    with pytest.raises(SystemExit):
        vv.main(["--days", "2"])
    with pytest.raises(ValueError):
        vv.assess(date(2024, 6, 12), 8)


def test_opt_in_public_catalogue_separates_new_groups_and_replays_offline(
    replay: _Row, monkeypatch: pytest.MonkeyPatch
) -> None:
    newer = _scene(5)
    newer["Name"] = newer["Name"].replace("00ABCD", "10ABCD")

    def fetch(cache: vv.PublicCache, url: str) -> bytes:
        assert url.startswith("https://catalogue.dataspace.copernicus.eu/")
        return json.dumps({"@odata.count": 2, "value": [_scene(), newer]}).encode()

    monkeypatch.setattr(vv.PublicCache, "_download", fetch)
    assert vv.main(["--download", "2024-06-12", "--days", "2"]) == 0
    (receipt,) = vv.OUTPUT.glob("runs/*/public_summary.json")
    summary = json.loads(receipt.read_bytes())["totals"]
    assert summary["extension_only_coverage_datatakes"] == 1
    assert summary["coverage_only_datatakes"] == 2
    assert summary["repeated_records"] == 1
    monkeypatch.setattr(vv.PublicCache, "_download", lambda *a: pytest.fail("network"))
    assert vv.main(["--verify", str(receipt)]) == 0
