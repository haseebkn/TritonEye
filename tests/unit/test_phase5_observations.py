"""Synthetic offline coverage, integrity and omission tests for Phase 5."""

import hashlib
import json
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import Any
from uuid import UUID

import pytest

from agents import phase5_observations as obs
from agents.artifacts import digest

Row = dict[str, Any]
AT = datetime(2024, 6, 16, 12, tzinfo=UTC)
DAY = "20240616"
GROUP = "S1A_054347_069C97"
TABLE = (
    b"2024-06-16T12:00\t49.0\t-55.0\t0.0\t0.0\n"
    b"2024-06-16T12:10\t49.0\t-55.0\t0.0\t0.0\n"
)
LEG = obs.Leg(
    111111,
    "2024-06-16T12:00",
    "2024-06-16T12:10",
    2,
    hashlib.sha256(TABLE).hexdigest(),
    (date(2024, 6, 16),),
)
CSV = (
    "time,latitude,longitude,Speed,GPS\nUTC,degrees_north,degrees_east,knots,1\n"
    + "".join(f"2024-06-16T12:00:0{i}Z,49,-55,1,1\n" for i in range(9))
).encode()


def _box(west: float = -57.0) -> Row:
    return {
        "type": "Polygon",
        "coordinates": [[[west, 48], [-53, 48], [-53, 50], [west, 50], [west, 48]]],
    }


def _record(idx: int = 1, west: float = -57.0) -> Row:
    return {
        "Id": str(UUID(int=idx)),
        "Name": "S1A_IW_GRDH_1SDH_20240616T120002_20240616T120006_"
        f"054347_069C97_{idx:04X}.SAFE",
        "ContentDate": {
            "Start": "2024-06-16T12:00:02Z",
            "End": "2024-06-16T12:00:06Z",
        },
        "GeoFootprint": _box(west),
    }


def test_only_pinned_publisher_excerpt_is_accepted() -> None:
    rows = ["2024-06-16T11:50\t49\t-55\t0\t0", *TABLE.decode().splitlines()]
    html = (
        "<table>"
        + "".join(
            "<tr>" + "".join(f"<td> {v} </td>" for v in line.split("\t")) + "</tr>"
            for line in rows
        )
        + "</table>"
    )
    data, fixes = obs._merian(html.encode(), LEG)
    assert data == TABLE and fixes[0].time == AT
    for value in (TABLE[:-1], TABLE.replace(b"49", b"50"), b"<html>error</html>"):
        with pytest.raises(ValueError, match="SHA-256"):
            obs._merian(value, LEG)


def test_exact_aliases_collapse_and_conflicting_variants_abstain() -> None:
    counts, _ = obs._amundsen(CSV, [_record(), _record(2)], _box())
    assert counts["retained_variants"] == counts["known_source_interior_datatakes"] == 1
    counts, _ = obs._amundsen(CSV, [_record(), _record(2, -54)], _box())
    assert counts["variant_disagreements"] == 1
    assert counts["interior_geometry_datatakes"] == 0
    assert counts["known_source_interior_datatakes"] == 0


def test_unknown_gps_only_supports_geometry() -> None:
    counts, _ = obs._amundsen(CSV.replace(b",1,1\n", b",1,NaN\n"), [_record()], _box())
    assert counts["interior_geometry_datatakes"] == 1
    assert counts["known_source_interior_datatakes"] == 0


def test_bad_or_gapped_pass_cannot_supply_a_known_source() -> None:
    with pytest.raises(ValueError):
        obs._amundsen(CSV.replace(b"knots", b"m/s"), [_record()], _box())
    gap = CSV.replace(b":04Z,49,-55,1,1", b":04Z,NaN,-55,1,1")
    stats, _ = obs._amundsen(gap, [_record()], _box())
    assert stats["outcomes"] == {"navigation_gap": 1}


def _stac() -> Row:
    return {
        "type": "FeatureCollection",
        "numberMatched": 1,
        "links": [],
        "features": [
            {
                "type": "Feature",
                "collection": "sentinel-2-l2a",
                "id": "a",
                "properties": {"datetime": "2024-06-16T16:00:00Z"},
                "geometry": _box(),
            }
        ],
    }


def test_optical_footprint_is_separate_from_the_search_box() -> None:
    payload = obs._json(_stac())
    info = obs._optical(payload, AT, -55, 49, timedelta(hours=6))
    assert info["nearest_seconds"] == 14400
    assert info["anchor_covering_items"] == 1
    info = obs._optical(payload, AT, -57.01, 49, timedelta(hours=6))
    assert info["items"] == 1 and info["nearest_seconds"] is None


@pytest.mark.parametrize(
    "problem", ["incomplete", "page", "duplicate", "time", "sensor"]
)
def test_reject_bad_optical_pages(problem: str) -> None:
    data = _stac()
    row = data["features"][0]
    if problem == "incomplete":
        data["numberMatched"] = 3
    if problem == "page":
        data["links"].append({"rel": "next", "href": "https://example.org"})
    if problem == "duplicate":
        data["features"].append(row)
        data["numberMatched"] = 2
    if problem == "time":
        row["properties"]["datetime"] = "2024-06-16T18:00:01Z"
    if problem == "sensor":
        row["collection"] = "sentinel-1"
    with pytest.raises(ValueError):
        obs._optical(obs._json(data), AT, -55, 49, timedelta(hours=6))


@pytest.fixture
def replay(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    area = tmp_path / "area.json"
    area.write_bytes(obs._json({"features": [{"geometry": _box()}]}))
    local = {
        "anchors": {"test": [-55, 49]},
        "leads": [{"representative": _record(), "sites": ["test"], "group": GROUP}],
    }
    summary = {"area_sha256": digest(_box()), "private_evidence_sha256": digest(local)}
    release = digest(summary)
    (tmp_path / "navigation_vv_discovery_20261212.json").write_bytes(obs._json(summary))
    folder = tmp_path / "vv_discovery/runs" / release
    folder.mkdir(parents=True)
    (folder / "private.json").write_bytes(obs._json(local))
    monkeypatch.setattr(obs, "PASSES", {DAY: {GROUP}})
    monkeypatch.setattr(obs, "LEGS", {"synthetic": LEG})
    monkeypatch.setattr(obs, "VV_RUN", release)
    monkeypatch.setattr(obs, "EVIDENCE", tmp_path)
    monkeypatch.setattr(obs, "REPO_ROOT", tmp_path)
    monkeypatch.setattr(obs, "AREA", area)
    monkeypatch.setattr(obs, "ROOT", tmp_path)
    monkeypatch.setattr(obs, "OUTPUT", tmp_path)
    monkeypatch.setattr(obs, "_historical", lambda area: ({"old": [_record()]}, []))
    monkeypatch.setattr(
        obs,
        "_exposure",
        lambda row: {
            "proposed_roi_conflict": True,
            "full_scene_intersects_held_out_scene": False,
        },
    )
    monkeypatch.setattr(obs, "_inventory", lambda ids: ([], [], set(), {}))
    monkeypatch.setattr(obs, "_sites", lambda *args: {"test": {}})
    monkeypatch.setattr(obs, "_request", lambda url: pytest.fail("unexpected request"))
    (tmp_path / "synthetic.tsv").write_bytes(TABLE)
    return tmp_path


def test_unavailable_inputs_are_never_reported_as_empty_water(replay: Path) -> None:
    assert obs.main([]) == 2
    (path,) = replay.glob("runs/*/public_summary.json")
    info = json.loads(path.read_bytes())
    assert info["status"] == "partial"
    assert info["merian"]["synthetic"]["screen"] is None
    assert info["merian"]["synthetic"]["prior_screen"]["candidate_datatakes"] == 1
    assert info["amundsen"]["intervals_screened"] == 0
    assert info["survey_context"]["groups_with_optical_coverage"] is None
    assert obs.main(["--verify", str(path)]) == 0
    path.with_name("private.json").write_bytes(b"{}")
    assert obs.main(["--verify", str(path)]) == 1


def test_cli_imports_replays_and_redacts(replay: Path) -> None:
    src = replay / "input"
    src.write_bytes(CSV)
    assert obs.main(["--import-file", f"{DAY}.csv", str(src)]) == 0
    assert obs.main(["--import-file", "../input.csv", str(src)]) == 1
    src.write_bytes(obs._json({"@odata.count": 2, "value": [_record()]}))
    assert obs.main(["--import-file", "synthetic.json", str(src)]) == 1
    assert not (replay / "synthetic.json").exists()
    src.write_bytes(obs._json({"@odata.count": 1, "value": [_record()]}))
    assert obs.main(["--import-file", "synthetic.json", str(src)]) == 0
    assert obs.main([]) == 0
    (path,) = replay.glob("runs/*/public_summary.json")
    public = json.loads(path.read_bytes())
    assert public["merian"]["synthetic"]["screen"]["candidate_datatakes"] == 1
    assert public["merian"]["synthetic"]["exposure"]["spatial_hold_stems"] == 1
    assert public["additional_coverage"]["additional_vv_vh_datatakes"] == 0
    assert public["amundsen"]["intervals_screened"] == 1
    assert public["labels_admitted"] == 0 and public["identity_verified"] is False
    for secret in ("-55", _record()["Id"], GROUP, "12:00", "latitude", "longitude"):
        assert secret not in json.dumps(public)
    assert obs.main(["--verify", str(path)]) == 0
    (replay / f"{DAY}.csv").write_bytes(CSV.replace(b",1,1", b",1,0"))
    assert obs.main(["--verify", str(path)]) == 1


def test_optical_download_reuses_only_verified_results(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(obs.time, "sleep", lambda n: None)
    monkeypatch.setattr(obs, "_request", lambda url: obs._json(_stac()))
    assert obs.main(["--download-optical"]) == 2
    monkeypatch.setattr(obs, "_request", lambda url: pytest.fail("unexpected request"))
    assert obs.main(["--download-optical"]) == 2
    (path,) = replay.glob("runs/*/public_summary.json")
    context = json.loads(path.read_bytes())["survey_context"]
    assert context["groups_with_optical_coverage"] == 1
    assert not context["optical_pixels_checked"]
    (item,) = replay.glob("optical/*.json")
    item.write_bytes(b"{}")
    assert obs.main(["--verify", str(path)]) == 1


def test_no_requests_outside_public_sources() -> None:
    with pytest.raises(ValueError):
        obs._request("https://example.org")


def test_erddap_no_rows_is_query_bound_and_replays_after_backfill(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    area, passes, urls, *_ = obs._inputs()
    name = DAY + ".csv"
    url = urls[name]
    body = (
        b'Error {\n code=404;\n message="Not Found: Your query produced no '
        b'matching results. (nRows = 0)";\n}'
    )
    for invalid in (b"404 Not Found", b"", body.replace(b"0)", b"1)")):
        with pytest.raises(ValueError):
            obs._no_rows(url, invalid)
    with pytest.raises(ValueError):
        obs._no_rows("https://example.org", body)
    marker = obs._no_rows(url, body)
    monkeypatch.setattr(obs.time, "sleep", lambda n: None)

    def request(query: str) -> bytes:
        if query == url:
            return marker
        return obs._json({"@odata.count": 1, "value": [_record()]})

    monkeypatch.setattr(obs, "_request", request)
    assert obs.main(["--download"]) == 0
    (saved,) = replay.glob("runs/*/public_summary.json")
    summary = json.loads(saved.read_bytes())
    assert summary["amundsen"]["intervals_screened"] == 0
    assert summary["amundsen"]["intervals_without_rows"] == 1
    assert not summary["labels_admitted"]
    assert not (replay / name).exists()
    monkeypatch.setattr(obs, "_request", lambda _: pytest.fail("Redownload"))
    assert obs.main(["--download"]) == 0
    obs._stage(replay / name, CSV, area, passes, urls)
    assert obs.main([]) == 0
    assert obs.main(["--verify", str(saved)]) == 0
    (replay / name).with_suffix(".no_rows.json").write_bytes(
        obs._no_rows(url + "x", body)
    )
    assert obs.main(["--verify", str(saved)]) == 1


def test_unavailable_service_does_not_block_other_open_inputs(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def request(url: str) -> bytes:
        if "erddap" in url:
            raise OSError("Offline")
        return obs._json({"@odata.count": 1, "value": [_record()]})

    monkeypatch.setattr(obs.time, "sleep", lambda n: None)
    monkeypatch.setattr(obs, "_request", request)
    assert obs.main(["--download"]) == 2
    (path,) = replay.glob("runs/*/public_summary.json")
    public = json.loads(path.read_bytes())
    assert public["missing_inputs"] == [DAY + ".csv"]
    assert public["merian"]["synthetic"]["screen"]["candidate_datatakes"] == 1


def test_independent_site_extension_keeps_all_previous_groups_excluded(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def eligible(
        rows: list[Row], excluded: set[str], prior: set[str], held: list[Any]
    ) -> tuple[Row, list[Row]]:
        assert excluded == {GROUP, "navigation"}
        assert prior == {"prior"}
        return {"coverage_only_datatakes": 1}, [
            {"group": "new", "sites": ["test"]},
            {"group": "new", "sites": ["test"]},
        ]

    monkeypatch.setattr(obs, "_inventory", lambda ids: ([], [], {"prior"}, {}))
    monkeypatch.setattr(obs, "_eligible", eligible)
    stats, _ = obs._additional_coverage(
        _box(), [_record()], [], [{"acquisition_group": "navigation"}]
    )
    assert stats["by_site"] == {"test": 1}
    assert stats["assigned_to_survey"] is False


def _add_inputs(replay: Path) -> dict[str, Path]:
    area, *_ = obs._inputs()
    _, survey = obs._context(area)
    key = digest(survey[GROUP]["optical_url"])
    day = "ais-2024-06-16"
    paths = {
        "ais": replay / "data/raw" / day / day,
        "optical": replay / "optical" / f"{key}.json",
        "amundsen": replay / f"{DAY}.csv",
        "catalogue": replay / "synthetic.json",
        "matrix": replay / "synthetic.tsv",
    }
    paths["ais"].parent.mkdir(parents=True)
    paths["ais"].write_bytes(b"date presence only")
    paths["optical"].parent.mkdir()
    paths["optical"].write_bytes(obs._json(_stac()))
    paths["amundsen"].write_bytes(CSV)
    paths["catalogue"].write_bytes(obs._json({"@odata.count": 1, "value": [_record()]}))
    return paths


def test_verify_replays_published_subset_after_new_downloads(replay: Path) -> None:
    assert obs.main([]) == 2
    (partial,) = replay.glob("runs/*/public_summary.json")
    inputs = _add_inputs(replay)
    assert obs.main([]) == 0
    (complete,) = set(replay.glob("runs/*/public_summary.json")) - {partial}
    info = json.loads(complete.read_bytes())
    assert info["survey_context"]["groups_with_daily_ais_file"] == 1
    assert info["survey_context"]["groups_with_optical_coverage"] == 1
    assert info["amundsen"]["intervals_screened"] == 1
    assert obs.main(["--verify", str(complete)]) == 0
    assert obs.main(["--verify", str(partial)]) == 0
    # A historical replay must not parse or alter a subsequently acquired file.
    inputs["optical"].write_bytes(b"new, invalid")
    assert obs.main(["--verify", str(partial)]) == 0
    assert inputs["optical"].read_bytes() == b"new, invalid"
    assert obs.main(["--verify", str(complete)]) == 1


@pytest.mark.parametrize(
    "source", ["amundsen", "optical", "ais", "catalogue", "matrix"]
)
def test_verify_requires_every_original_input(replay: Path, source: str) -> None:
    inputs = _add_inputs(replay)
    assert obs.main([]) == 0
    (report,) = replay.glob("runs/*/public_summary.json")
    inputs[source].unlink()
    assert obs.main(["--verify", str(report)]) == 1


def test_untrusted_snapshot_cannot_choose_the_input_subset(
    replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _add_inputs(replay)
    assert obs.main([]) == 0
    (report,) = replay.glob("runs/*/public_summary.json")
    private = report.with_name("private.json")
    forged = json.loads(private.read_bytes())
    forged["amundsen"].clear()
    private.write_bytes(obs._json(forged))
    monkeypatch.setattr(obs, "assess", lambda *a, **kw: pytest.fail("unbound replay"))
    assert obs.main(["--verify", str(report)]) == 1


@pytest.mark.parametrize("mode", ["import", "optical", "publish"])
@pytest.mark.parametrize("link_check", ["is_symlink", "is_junction"])
def test_block_redirected_cache_parents_before_writing(
    mode: str, link_check: str, replay: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Simulate directory links even where Windows denies symlink privileges.
    redirect = {
        "import": replay,
        "optical": replay / "optical",
        "publish": replay / "runs",
    }[mode]
    redirect.mkdir(exist_ok=True)
    original = getattr(Path, link_check)
    monkeypatch.setattr(Path, link_check, lambda p: p == redirect or original(p))
    monkeypatch.setattr(
        obs, "publish_once", lambda *a: pytest.fail("write through linked directory")
    )
    if mode == "import":
        src = replay / "source"
        src.write_bytes(CSV)
        args = ["--import-file", f"{DAY}.csv", str(src)]
    else:
        args = ["--download-optical"] if mode == "optical" else []
    assert obs.main(args) == 1
