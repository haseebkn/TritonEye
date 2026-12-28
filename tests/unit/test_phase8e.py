"""No real pixels, credentials, external readers or connection required."""

import io
import json
from pathlib import Path
from typing import Any

import numpy as np
import pytest
import scipy

from agents import navigation_archive as archive
from agents import phase8b, phase8e, phase8e_stress
from agents import phase8e_cohort as cohort
from agents import phase8e_review as review
from tests.unit import test_phase8e_review as sessions

Row = dict[str, Any]
MATCHING = phase8b.SCORING_VERSIONS == dict(
    numpy=np.__version__, scipy=scipy.__version__
)
STAMP = "2020-06-06T12:00:10Z"
HIT = dict(start_utc="2020-06-06T12:00:00Z", end_utc="2020-06-06T12:00:25Z")


@pytest.mark.skipif(not MATCHING, reason="CI frozen numeric environment")
def test_verified_status(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    status = phase8e.discovery()
    assert status["protocol"] == (
        "2a945adc7a110ff1261a282b7227ccf9ddcc2946314c3dafb4bcb5e5598fe6ad"
    )
    assert phase8e.encode(status) == (
        phase8e.EVIDENCE / "phase8e_discovery.json"
    ).read_bytes().replace(b"\r\n", b"\n")
    synthetic = phase8e_stress.OUTPUT.read_bytes().replace(b"\r\n", b"\n")
    assert phase8e.sha(synthetic) == (
        "9454e2d9f86b5b35c083f8c714f710c85f8a94df04438838d93de879f6c3a4af"
    )
    assert json.loads(synthetic)["protocol"] == status["protocol"]
    assert status["reference"] == "7.5"
    assert status["admitted_pairs"] == status["admitted_windows"] == 0
    assert status["local"]["outcomes"]["prior_staging"] == 1
    assert status["encounter"]["coarse_single_hull_passes"] == 1
    path = tmp_path / "seal.json"
    monkeypatch.setattr(phase8e, "SEAL", path)
    assert phase8e.freeze(True) == status["protocol"]
    with pytest.raises(FileExistsError):
        phase8e.freeze(True)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match="protocol drift"):
        phase8e.freeze()


def _position(hull: str, x: int) -> Row:
    return dict(
        role="position",
        method="primary_navigation",
        independent=True,
        hull=hull,
        xy=[x, 100],
        uncertainty_m=8,
        at_utc=STAMP,
        source="nav",
        basis="synthetic test",
    )


def _window(kind: str, i: int) -> Row:
    h = f"ship{i}"
    refs = []
    if kind in ("pair", "weak"):
        refs.append(_position(h, 100))
    if kind == "pair":
        refs.append(_position(f"other{i}", 115))
    if kind in ("weak", "control"):
        refs.append(
            dict(
                role="weak_isolated" if kind == "weak" else "exhaustive_empty",
                method="adjudicated_survey",
                source="survey",
                independent=True,
                at_utc=STAMP,
                basis="test only",
            )
        )
    return dict(
        kind=kind,
        window=[512, 512, 512, 512],
        center_lon_lat=[14.0, 71.0 + i],
        targets=[r["xy"] for r in refs if r["role"] == "position"],
        target_hulls=[r["hull"] for r in refs if r["role"] == "position"],
        environment=dict(
            ice=False,
            wave_m=0.4,
            shore_m=8000,
            ice_source="env",
            rough_source="env",
            coast_source="env",
        ),
        references=refs,
    )


def _intake(root: Path) -> Row:
    sources = {}
    (root / "sources").mkdir()
    for key in ("nav", "survey", "env"):
        (root / "sources" / key).write_bytes(key.encode())
        sources[key] = dict(
            url="https://example.invalid/" + key,
            public=True,
            licence="fixture",
            sha256=phase8e.sha(key.encode()),
        )
    passes = []
    for i in range(6):
        uid = f"988fc4da-dc78-4409-bf6a-{i:012d}"
        name = (
            "S1A_IW_GRDH_1SDH_20200606T120000_20200606T120025_"
            f"99{i:04d}_AA0001_0001.SAFE"
        )
        record = dict(
            Name=name,
            Id=uid,
            ContentDate=dict(Start=HIT["start_utc"], End=HIT["end_utc"]),
            GeoFootprint=dict(
                type="Polygon",
                coordinates=[
                    [[8.0, 69.0], [20.0, 69.0], [20.0, 78.0], [8.0, 78.0], [8.0, 69.0]]
                ],
            ),
        )
        hit = dict(
            **HIT,
            catalogue_record=record,
            product_name=name,
            product_id=uid,
            acquisition_group=f"S1A_99{i:04d}_AA0001",
            polarization="HH/HV",
            classification="interior",
            midpoint_utc="2020-06-06T12:00:12.500Z",
        )
        rows = [_window("pair" if i < 4 else "weak", i)]
        if i == 0:
            for j, key in enumerate(("ice", "shore_m", "wave_m"), 1):
                row = _window("control" if j == 1 else "background", i)
                row["center_lon_lat"][0] += j
                row["window"][0] += j * 2000
                row["environment"][key] = {"ice": True, "shore_m": 3500, "wave_m": 2.5}[
                    key
                ]
                rows.append(row)
        listing = cohort.folder(root, hit) / "listing.json"
        listing.parent.mkdir(parents=True)
        listing.write_bytes(
            phase8e.encode(
                {
                    key: [100, "0" * 32]
                    for key in archive._required(archive._prefix(name, "DH"))
                }
            )
        )
        passes.append(
            dict(
                candidate=hit,
                vessel=f"ship{i}",
                voyage=f"V{i}",
                windows=rows,
                listing_sha256=phase8e.sha(listing.read_bytes()),
                clearance="env",
            )
        )
    return dict(
        schema="phase8e.intake.v1",
        passes=passes,
        sources=sources,
        selection_before_pixels=True,
    )


@pytest.fixture
def sample(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Row:
    # The real inventory includes a private, untracked geographic snapshot.
    # Keep the Arctic separation check active against a synthetic southern area.
    def inventory(ids: set[str]) -> tuple[list[Row], list[Row], set[str], Row]:
        polygon = [[[-51, 49], [-50, 50], [-51, 50], [-51, 49]]]
        held = [dict(type="Polygon", coordinates=polygon)]
        return [], held, set(), dict(prior_metadata_uuid_match=False)

    monkeypatch.setattr("agents.navigation_exposure._inventory", inventory)
    monkeypatch.setattr("agents.phase8e_screen._inventory", inventory)
    monkeypatch.setattr(cohort, "_prior", lambda root: [])
    monkeypatch.setattr(phase8e, "freeze", lambda: "f" * 64)
    data = _intake(tmp_path)
    (tmp_path / "intake.json").write_bytes(phase8e.encode(data))
    return data


@pytest.mark.parametrize(
    "problem",
    ["spacing", "time", "uncertainty", "hull", "method", "support", "evidence"],
)
def test_pair_boundaries(problem: str) -> None:
    w = _window("pair", 0)
    refs = w["references"]
    if problem == "spacing":
        w["targets"][1][0] = 121
    if problem == "support":
        w["targets"][0][1] = 29
    if problem == "time":
        refs[1]["at_utc"] = "2020-06-06T12:00:12Z"
    if problem == "uncertainty":
        refs[1]["uncertainty_m"] = 101
    if problem == "hull":
        w["target_hulls"][1] = refs[1]["hull"] = "ship0"
    if problem == "method":
        refs[0]["method"] = "model_peak"
    if problem == "evidence":
        refs[0]["independent"] = False
    with pytest.raises(ValueError):
        cohort.references(w, {"nav": {}}, HIT, "ship0")


def test_silence_and_unknown_weather(sample: Row, tmp_path: Path) -> None:
    row = sample["passes"][0]["windows"][1]
    row["references"][0]["method"] = "no_ais"
    with pytest.raises(ValueError, match="Unverified"):
        cohort.select(tmp_path, sample)
    row["references"][0]["method"] = "exhaustive_optical"
    row["environment"]["wave_m"] = None
    with pytest.raises(ValueError, match="environment"):
        cohort.select(tmp_path, sample)


def test_reserve_requires_local_contrasts(sample: Row, tmp_path: Path) -> None:
    sample["passes"][0]["windows"][-1]["environment"]["wave_m"] = 0
    sample["passes"][-1]["windows"][0]["environment"]["wave_m"] = 3
    (tmp_path / "intake.json").write_bytes(phase8e.encode(sample))
    _, _, summary = phase8e.preflight(tmp_path)
    assert summary["missing"] == ["rough"]
    with pytest.raises(ValueError, match="rough"):
        phase8e.reserve(tmp_path, summary["intake"])
    assert not (tmp_path / "roster.json").exists()


def test_changed_evidence(sample: Row, tmp_path: Path) -> None:
    (tmp_path / "sources/nav").write_bytes(b"changed")
    with pytest.raises(ValueError, match="evidence"):
        cohort.select(tmp_path, sample)


def test_require_weakness_evidence(sample: Row) -> None:
    sources = sample["sources"]
    w = _window("pair", 0)
    w.update(weaker_index=1, weakness_source="nav")
    with pytest.raises(ValueError, match="Weaker member"):
        cohort.references(w, sources, HIT, "ship0")
    w["weakness_source"] = "survey"
    cohort.references(w, sources, HIT, "ship0")


def test_shared_companion_rejected(sample: Row, tmp_path: Path) -> None:
    w = sample["passes"][1]["windows"][0]
    w["target_hulls"][1] = w["references"][1]["hull"] = "other0"
    with pytest.raises(ValueError, match="Shared vessel"):
        cohort.select(tmp_path, sample)


def test_exposure(sample: Row, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(cohort, "_prior", lambda root: [[14, 71]])
    with pytest.raises(ValueError, match="Previously sampled"):
        cohort.select(tmp_path, sample)


def _images(root: Path, intake: Row, rows: list[Row]) -> tuple[Row, Row]:
    arrays: Row = {}
    evidence: Row = {}
    for i, w in enumerate(rows):
        arr = np.full((2, 512, 512), -20.0 - i, dtype="<f4")
        stream = io.BytesIO()
        np.save(stream, arr, allow_pickle=False)
        arrays[w["id"]] = arr
        evidence[w["id"]] = dict(sha256=phase8e.sha(stream.getvalue()))
    return arrays, evidence


def test_commit_pack_and_replay(
    tmp_path: Path,
    tmp_path_factory: pytest.TempPathFactory,
    sample: Row,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(cohort, "native", _images)
    _, _, summary = phase8e.preflight(tmp_path)
    assert (
        not summary["missing"] and summary["targets"] == 10 and summary["windows"] == 9
    )
    with pytest.raises(ValueError, match="Intake changed"):
        phase8e.reserve(tmp_path, "0" * 64)
    digest = phase8e.reserve(tmp_path, summary["intake"])
    with pytest.raises(FileExistsError):
        phase8e.reserve(tmp_path, summary["intake"])
    with pytest.raises(ValueError, match="Roster drift"):
        phase8e.materialize(tmp_path, "0" * 64, True)
    receipt, rows, _ = phase8e.materialize(tmp_path, digest, True)
    assert receipt["verified_entries"] == 19
    assert phase8e.materialize(tmp_path, digest)[0] == receipt
    assert b"ship0" not in (tmp_path / "pack/manifest.json").read_bytes()
    with pytest.raises(FileNotFoundError):
        phase8e.score(tmp_path, digest, receipt["manifest"])
    assert not (tmp_path / "agreement.json").exists()
    # Exercise both copies of the portable program and the signed-off data join.
    # All identities, images, decisions and replies are synthetic test fixtures.
    study = tmp_path, tmp_path / "pack", receipt["manifest"]
    stations = tmp_path_factory.mktemp("stations")
    for slot in (1, 2):
        review.stage(
            *study,
            slot,
            stations / str(slot),
            str(slot) * 32,
            str(slot + 2) * 32,
            "sandbox",
        )
    for slot in (1, 2):
        returned = sessions.pipe(stations / str(slot), sessions.EMPTY, len(rows))
        review.submit(tmp_path, slot, returned)
    audit = review.audit(*study)
    assert not (tmp_path / "agreement.json").exists()
    review.accept(*study, audit, "synthetic fixture", True)
    outcome = phase8e.score(tmp_path, digest, receipt["manifest"])
    assert phase8e.score(tmp_path, digest, receipt["manifest"]) == outcome
    assert outcome["decision"] == "inconclusive" and not outcome["promoted"]
    assert (
        json.loads((tmp_path / "agreement.json").read_bytes())["result"]["total"][
            "missed_by_all"
        ]
        == 10
    )
    (tmp_path / "pack/A01.png").write_bytes(b"altered")
    with pytest.raises(ValueError, match="Modified"):
        phase8e.materialize(tmp_path, digest)


def test_stress_separate() -> None:
    assert phase8e_stress.trial("blank", 12)["targets"] == 0
    assert phase8e_stress.trial("10", 13)["targets"] == 2
