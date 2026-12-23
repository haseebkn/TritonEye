"""Synthetic voyage replay and cache integration. Never require live services."""

import hashlib
import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import pytest

from agents import public_navigation as nav
from agents import public_tracks as tracks
from agents.artifacts import digest
from agents.public_cache import PublicCache

SOURCE = tracks.SOURCES["M212"]
MATRIX = (
    "2025-07-30T08:20\t48.25\t-50.75\t3.0\t360.0\n"
    "2025-07-30T08:30\t48.25\t-50.73\t3.0\t0.0\n"
    "2025-09-02T07:59\t48.25\t-50.71\t\t\n"
).encode()
UUID = "F206D019-17C1-4EB8-A837-1731C83619CD"
NAME = "S1C_IW_GRDH_1SDV_20250730T082430_20250730T082455_003929_007D3B_AAAA.SAFE"
AREA = json.loads(nav.AREA.read_bytes())["features"][0]["geometry"]
URL = nav.voyage_url([SOURCE.start, SOURCE.end], AREA)


def _bundle() -> list[dict[str, Any]]:
    item = {
        "Id": UUID,
        "Name": NAME,
        "ContentDate": {
            "Start": "2025-07-30T08:24:30Z",
            "End": "2025-07-30T08:24:55Z",
        },
        "GeoFootprint": AREA,
    }
    alias = {
        **item,
        "Id": "d33412f7-f942-4d39-8436-2c92ef563127",
        "Name": NAME.replace("AAAA.SAFE", "BBBB_COG.SAFE"),
    }
    return [
        {
            "voyage": "M212",
            "url": URL,
            "page": {"@odata.count": 2, "value": [alias, item]},
        }
    ]


@pytest.fixture
def replay(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> list[str]:
    monkeypatch.setattr(nav, "ROOT", tmp_path)
    monkeypatch.setattr(nav, "SOURCES", {"M212": SOURCE})
    table = replace(
        tracks._TABLES[SOURCE], rows=3, matrix_sha256=hashlib.sha256(MATRIX).hexdigest()
    )
    monkeypatch.setitem(tracks._TABLES, SOURCE, table)
    monkeypatch.setattr(PublicCache, "_download", lambda *_: pytest.fail("network"))
    (tmp_path / "M212.tsv").write_bytes(MATRIX)
    page = tmp_path / "catalogue.json"
    page.write_text(json.dumps(_bundle()))
    return ["--offline", "--matrix-dir", str(tmp_path), "--catalogue-bundle", str(page)]


def test_immutable_replay_with_private_aliases(
    replay: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert nav.main(replay) == 0
    result = json.loads(capsys.readouterr().out)
    folder = tmp_path / "runs" / result["run"]
    path = folder / "public_summary.json"
    public = json.loads(path.read_bytes())
    assert digest(public) == result["run"]
    assert public["status"] == "metadata_only"
    assert public["training_approved"] is False
    assert public["labels_admitted"] == 0
    assert result["catalogue_records"] == 2
    assert result["slices"] == result["aliases_removed"] == 1
    assert result["candidate_datatakes"] == result["interior"] == 1
    assert result["candidate_datatakes_by_polarization"]["VV/VH"] == 1
    assert result["fixes_in_region"] == 3
    for token in (
        UUID.lower(),
        NAME,
        "GeoFootprint",
        "48.25",
        '"lon"',
        "product_id",
        "midpoint_utc",
        str(tmp_path),
        URL,
    ):
        assert token not in path.read_text()
    local_path = folder / "private.json"
    private = json.loads(local_path.read_bytes())
    assert digest(private) == public["private_evidence_sha256"]
    (hit,) = private["voyages"]["M212"]["candidates"]
    assert hit["product_id"] == UUID.lower()
    assert len(hit["catalogue_record"]["catalogue_aliases"]) == 2
    assert nav.main(replay) == 0
    assert nav.main([*replay, "--verify", str(path)]) == 0
    local_path.write_bytes(b"corrupt")
    assert nav.main(replay) == 1
    assert local_path.read_bytes() == b"corrupt"


@pytest.mark.parametrize(
    "case",
    [
        "missing",
        "repeat",
        "url",
        "truncated",
        "geometry",
        "digest",
        "continuation",
        "unknown",
    ],
)
def test_incomplete_is_never_zero(
    replay: list[str], tmp_path: Path, case: str, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = _bundle()
    row = rows[0]
    if case == "missing":
        rows.clear()
    elif case == "repeat":
        rows.append(row)
    elif case == "url":
        row["url"] = URL.replace("2025-07-30", "2025-07-29")
    elif case == "truncated":
        row["page"]["value"].pop()
    elif case == "geometry":
        row["page"]["value"][0]["GeoFootprint"] = None
    elif case == "digest":
        (tmp_path / "M212.tsv").write_bytes(MATRIX.replace(b"-50.75", b"-50.74"))
    elif case == "continuation":
        row["page"]["value"].pop()
        row["page"]["@odata.nextLink"] = URL + "&$skip=1"
    else:
        row["voyage"] = "M213"
    Path(replay[-1]).write_text(json.dumps(rows))
    assert nav.main(replay) == 1
    stdout, stderr = capsys.readouterr()
    assert stdout == "" and "incomplete" in stderr
    assert not (tmp_path / "runs").exists()


def test_zero_requires_complete_catalogue(
    replay: list[str], tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = _bundle()
    rows[0]["page"] = {"@odata.count": 0, "value": []}
    Path(replay[-1]).write_text(json.dumps(rows))
    assert nav.main(replay) == 0
    assert json.loads(capsys.readouterr().out)["candidate_datatakes"] == 0
    other = tmp_path / "other.json"
    other.write_text("{}")
    assert nav.main([*replay, "--verify", str(other)]) == 1
    assert other.read_bytes() == b"{}"


@pytest.mark.parametrize("textfile", [True, False])
def test_direct_requests_then_offline(
    replay: list[str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path, textfile: bool
) -> None:
    if textfile:
        url = SOURCE.url
        data = (
            f"/* DATA DESCRIPTION:\nCitation: {SOURCE.doi}\nLicense: CC-BY-4.0\n*/\n"
            "Date/Time\tLatitude\tLongitude\tSpeed [kn]\tCourse [deg]\n"
        ).encode() + MATRIX
    else:
        url = SOURCE.url.replace("textfile", "html&full=yes")
        data = b"".join(
            b"<tr><td>" + line.replace(b"\t", b"</td><td>") + b"</td></tr>"
            for line in MATRIX.splitlines()
        )
    responses = {url: data, URL: json.dumps(_bundle()[0]["page"]).encode()}
    calls: list[str] = []

    def download(cache: PublicCache, request: str) -> bytes:
        calls.append(request)
        return responses[request]

    monkeypatch.setattr(PublicCache, "_download", download)
    args = ["--textfile"] if textfile else []
    assert nav.main(["--offline", *args]) == 1
    assert nav.main(args) == 0
    (summary,) = tmp_path.glob("runs/*/public_summary.json")
    assert nav.main(["--verify", str(summary), *args]) == 0
    assert calls == [url, URL]


def test_incompatible_options(replay: list[str]) -> None:
    with pytest.raises(SystemExit):
        nav.main(["--refresh", *replay[1:]])
