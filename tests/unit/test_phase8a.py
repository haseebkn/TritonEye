"""Synthetic only. No network requests or real Google Drive writes."""

import hashlib
import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase8a as a
from agents import phase8a_sources as s

Row = dict[str, Any]


def groups(n: int = 15) -> list[Row]:
    return [
        dict(
            acquisition_group=f"S1A_{i:06d}_AAAAAA",
            vessel_group=f"V{i % 5}",
            voyage=f"C{i}",
            candidate={"product_id": str(i)},
            forecast={},
            source_sha256={},
            windows=[
                dict(
                    role=role,
                    verified_empty=None,
                    water={"water_eligible": True},
                    context="open_water",
                    window=[j * 512, 0, 512, 512],
                )
                for j, role in enumerate(a.ROLES)
            ],
        )
        for i in range(n)
    ]


def test_no_local_fallback(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(s, "ROOT", tmp_path)
    with pytest.raises(RuntimeError):
        a.run("collect")
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("n", [14, 26])
def test_size(n: int) -> None:
    with pytest.raises(ValueError):
        a.verify_roster(groups(n))


def test_protected_and_shared_orbits() -> None:
    g = groups(3)
    for item in g:
        item["candidate"].update(lon=-51, lat=51)
    g[1]["hold_reasons"] = ["earlier hold"]
    rows = s.screen(g, ["S1A_000000_BBBBBB"], [(0.0, 0.0)])
    assert [r["status"] for r in rows] == ["prior_pass", "existing_hold", "lead"]
    assert s.summary(rows)["potential_passes"] == 1
    assert not a.separated((40000, 0), 10000, [((0, 0), 20000)])


@pytest.mark.parametrize(
    "error", ["role", "empty", "overlap", "land", "vessel", "orbit"]
)
def test_invalid_roster(error: str) -> None:
    data = groups()
    win = data[0]["windows"][1]
    if error == "role":
        win["role"] = "track"
    if error == "empty":
        win["verified_empty"] = True
    if error == "overlap":
        win["window"][0] = 511
    if error == "land":
        win["water"]["water_eligible"] = False
    if error == "vessel":
        for g in data:
            g["vessel_group"] = "same"
    if error == "orbit":
        data[0]["acquisition_group"] = "S1A_000001_CCCCCC"
    with pytest.raises(ValueError):
        a.verify_roster(data)


def test_seed_and_balance() -> None:
    data = groups(20)
    roster = list(a.order(data, "fixed"))
    assert roster == list(a.order(data[::-1], "fixed"))
    assert a.counts(roster[:5])["vessels"] == 5


def test_csv_primary(tmp_path: Path) -> None:
    path = tmp_path / "test.csv"
    path.write_text(
        "utc,lon,lat,flag\n2024-03-01T13:00:00Z,-51,52,1\n2024-03-01T13:00:01Z,-51,52,2\n"
    )
    assert len(list(s.csv_fixes(path))) == 1
    assert not list(s.csv_fixes(path, {s.parse_utc("2024-03-01T13:00:01Z")}))
    path.write_text(path.read_text() + "2024-03-01T13:00:01Z,-51,52,1\n")
    with pytest.raises(ValueError):
        list(s.csv_fixes(path))


def test_shortfall_no_download(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(s, "storage", lambda: tmp_path)
    monkeypatch.setattr(s, "discover", lambda *args, **kwargs: (groups(14), [], []))
    monkeypatch.setattr(a, "source_files", lambda *args: pytest.fail("image download"))
    assert a.run("collect") is False
    assert not (tmp_path / "archive").exists()


def test_minimum_anonymous_replay(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def crop(row: Row, folder: Path, g: Row) -> bytes:
        arr = np.full((2, 512, 512), -20.0, dtype="<f4")
        arr[0, 0, 0] = int(g["candidate"]["product_id"]) * 8 + row["window"][0] // 512
        buf = io.BytesIO()
        np.save(buf, arr, allow_pickle=False)
        row["sigma0_sha256"] = hashlib.sha256(arr.tobytes()).hexdigest()
        row["file_sha256"] = hashlib.sha256(buf.getvalue()).hexdigest()
        return buf.getvalue()

    monkeypatch.setattr(a.hh, "_crop", crop)
    monkeypatch.setattr(a, "source_files", lambda *args: (tmp_path, {}, {}))
    monkeypatch.setattr(a.previous.ranking, "rerank", lambda image: [])
    monkeypatch.setattr(a.p.phase6.pack, "_preview", lambda image: b"synthetic")
    run = tmp_path / "run"
    report = a.materialize(tmp_path, run, groups(), "fixed", set())
    assert (report["windows"], report["backgrounds"], len(report["packs"])) == (
        120,
        60,
        3,
    )
    assert report["verified_empty"] == 0
    first = run / "packs" / "V7-01"
    assert len(json.loads((first / "manifest.json").read_bytes())["ids"]) == 40
    assert not (first / "private.json").exists()
    (first / "A01.npy").write_bytes(b"broken")
    with pytest.raises(ValueError, match="Modified blind pack input"):
        a.materialize(tmp_path, run, groups(), "fixed", set())
