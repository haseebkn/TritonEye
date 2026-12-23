"""Synthetic controls only."""

from pathlib import Path

import numpy as np
import pytest

from agents import phase7 as p
from agents import phase7_tracks as t


def test_crop_inside_both_and_no_overlap() -> None:
    row = dict(
        window=[0, 0, 512, 512],
        read_windows=[[0, 0, 1024, 1024], [0, 0, 1024, 512]],
        split="unassigned",
        bands=["HH", "HV"],
    )
    assert list(p.collect.adjacent(row)) == [[512, 0, 512, 512]]
    row["split"] = "test"
    with pytest.raises(ValueError):
        list(p.collect.adjacent(row))


def test_non_transitive_order_independent() -> None:
    image = np.full((2, 264, 264), -20.0)
    points = [(100, 100), (110, 100), (120, 100)]
    image[:, 100, 100:121] = -10
    image[:, 100, 100] = 0
    image[:, 100, 110] = -3
    image[:, 100, 120] = -5
    # Fill the ridge so neither endpoint has a six dB dip.
    image[:, 100, 101:110] = -4
    image[:, 100, 111:120] = -6
    a = p.analysis.suppress(image, points)
    assert a == p.analysis.suppress(image, points[::-1])
    assert a == ([points[0], points[2]], [(points[1], points[0])])


def test_separate_vessels() -> None:
    image = np.full((2, 264, 264), -20.0)
    points = [(100, 100), (105, 100)]
    image[:, 100, [100, 105]] = 0
    assert len(p.analysis.suppress(image, points)[0]) == 2
    with pytest.raises(ValueError):
        p.analysis.suppress(image, [points[0]] * 2)
    with pytest.raises(ValueError):
        p.analysis.suppress(image, [(29, 100)])


@pytest.mark.parametrize(
    "keep,tier,size,expected",
    [
        (False, "priority", 1, "coastal_or_infrastructure"),
        (True, "likely_clutter", 1, "speckle_or_sea_clutter"),
        (True, "priority", 25, "extended_return_ice_or_vessel_review"),
        (True, "priority", 3, "compact_dual_band_review"),
    ],
)
def test_context(keep: bool, tier: str, size: int, expected: str) -> None:
    assert (
        p.analysis.environment(
            dict(component_pixels=size),
            dict(tier=tier, reason="fixture"),
            dict(keep=keep),
        )
        == expected
    )


def test_statistics_and_no_empty_assumption() -> None:
    r = dict(file="a", raw=[(90, 90), (91, 90)], retained=[(90, 90)])
    with pytest.raises(ValueError):
        p.analysis.score_subset([r], {})
    stats = p.analysis.score_subset([r], {"a": [(90, 90)]})
    assert stats["raw"]["precision"] == 0.5
    assert stats["retained"]["f1"] == 1
    assert stats["raw"]["false_alarms_per_km2"] == pytest.approx(1 / 4.52**2)
    assert p.analysis.score_subset([r], {"a": []})["raw"]["recall"] is None


def test_no_unreviewed_truth(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="admitted"):
        p.report({"rows": []}, tmp_path / "review.json")


def test_msm123_gap(monkeypatch: pytest.MonkeyPatch) -> None:
    a = t.datetime.fromisoformat("2023-12-04T00:00:00Z")
    monkeypatch.setattr(t, "ensure_archive", lambda *args: None)
    monkeypatch.setattr(
        t.mastertrack,
        "read_seconds",
        lambda *args: {a: dict(flag="INTERP", lon=1, lat=2)},
    )
    assert t.fixes("MSM123", [(a, a)]) == []


def test_pack_and_provisional_return(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import hashlib

    folder = tmp_path / "pack"
    monkeypatch.setattr(p, "OUT", tmp_path)
    monkeypatch.setattr(p.phase5, "EVIDENCE", tmp_path)
    (tmp_path / "windows").mkdir()
    data = tmp_path / "windows" / "development.npy"
    np.save(data, np.full((2, 512, 512), -20, dtype="<f4"), allow_pickle=False)
    sha = hashlib.sha256(data.read_bytes()).hexdigest()
    row = dict(
        file_sha256=sha,
        file=data.name,
        source="a",
        site="b",
        raw=[[111, 111]],
        retained=[],
    )
    monkeypatch.setattr(p, "records", lambda: iter([(row, data.parent)]))
    private = dict(rows=[row])
    (tmp_path / "analysis.json").write_bytes(p._json(private))
    (tmp_path / "phase7.json").write_bytes(
        p._json(dict(analysis_sha256=p.digest(private)))
    )
    seal = p.pack(folder)["manifest"]
    monkeypatch.setattr(p, "BLIND_SHA", seal)
    review = dict(
        schema="blind_sar_review.v1",
        manifest_sha256=seal,
        method="fixture",
        blind_to_predictions=True,
        independent_review=False,
        accuracy_truth_admitted=False,
        windows=[
            dict(
                id="A01",
                source_sha256=sha,
                coverage="full",
                limitations="",
                verified_empty=None,
                objects=[
                    dict(
                        object_id="one",
                        center_xy=[111, 111],
                        in_support=True,
                        classification="Possible vessel",
                        confidence="low",
                        evidence="fixture",
                        alternative="ice",
                    )
                ],
            )
        ],
    )
    (folder / "review.json").write_bytes(p._json(review))
    result = p.pack(folder, review=True)
    assert result["raw"]["agreement_only"]["paired_centres"] == 1
    assert result["retained"]["agreement_only"]["paired_centres"] == 0
    assert not result["raw"]["accuracy_truth_admitted"]
    review["independent_review"] = True
    (folder / "review.json").write_bytes(p._json(review))
    with pytest.raises(ValueError):
        p.pack(folder, review=True)
