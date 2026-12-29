"""Synthetic exposure checks. No raw products or reader packets."""

from pathlib import Path

import pytest

from agents import phase8gd_exposure as exposure
from agents.artifacts import digest, sha256_file

GROUP = "S1A_000001_000ABC"
PRODUCT = "S1A_IW_GRDH_1SDH_20260101T010101_20260101T010126_000001_000ABC_1111.SAFE"
UUID = "f0facbf3-7433-499a-bbae-456cc07dfdc5"


def _scan(root: Path, planned: set[Path]) -> list[Path]:
    return exposure._scan((root,), planned, {"S1A_000001"}, {UUID.replace("-", "")})


@pytest.mark.parametrize(
    "name",
    [
        GROUP.lower(),
        PRODUCT,
        "S1A_000001_AAAAAA",
        UUID,
        UUID.replace("-", "").upper() + ".json",
    ],
)
def test_detects_named_conflicts_even_in_new_cache(tmp_path: Path, name: str) -> None:
    stage = tmp_path / "phase8gc" / GROUP
    stage.mkdir(parents=True)
    assert not _scan(tmp_path, {stage})
    new = tmp_path / "phase8gd" / "tiles"
    new.mkdir(parents=True)
    (new / name).mkdir()
    with pytest.raises(ValueError, match="Shortlisted"):
        _scan(tmp_path, {stage})
    (new / name).rmdir()
    (new / name).touch()
    with pytest.raises(ValueError, match="Shortlisted"):
        _scan(tmp_path, {stage})


def test_only_existing_metadata_is_allowed(tmp_path: Path) -> None:
    folder = tmp_path / GROUP
    product = folder / UUID
    meta = product / "annotation/iw-hh.xml"
    head = product / "directory/iw-hh/0-8.bin"
    for p in (meta, head):
        p.parent.mkdir(parents=True)
        p.write_bytes(b"12345678")
    (product / "listing.json").write_text("{}", encoding="utf-8")
    row = {
        "id": UUID,
        "archive": {
            "listing": {},
            "annotation_sha256": {"annotation/iw-hh.xml": sha256_file(meta)},
        },
        "plan": {"HH": {"directory": {"0": {"end": 8, "sha256": sha256_file(head)}}}},
    }
    exposure._metadata(folder, row)
    head.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Changed"):
        exposure._metadata(folder, row)
    (product / "measurement").mkdir()
    with pytest.raises(ValueError, match="Unexpected"):
        exposure._metadata(folder, row)


def test_no_exemption_for_missing_staging(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="Missing planned"):
        _scan(tmp_path, {tmp_path / GROUP})


def test_unreadable_paths_keep_unknowns_and_reject_drift(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    rows = [
        ("raw/" + PRODUCT, 1, 3),
        ("validation/check", 2, 4),
        (exposure.SOURCES["capture"], 4, 5),
    ]
    monkeypatch.setattr(exposure, "SNAPSHOT", digest(sorted(rows)))
    result = exposure._reconcile(rows[::-1], {GROUP}, {"S1B_000001"})
    assert result["contents_inspected"] == 0
    assert result["paths_with_documented_role"] == 1
    assert result["other_registered_groups"] == 1
    assert result["unnamed_contents_without_direct_documentation"] == 1
    assert UUID not in str(result)
    with pytest.raises(ValueError, match="conflicting"):
        exposure._reconcile(rows, {GROUP}, {"S1A_000001"})
    with pytest.raises(ValueError, match="Unknown"):
        exposure._reconcile(rows, set(), set())
    with pytest.raises(ValueError, match="snapshot"):
        exposure._reconcile([*rows[:-1], (rows[-1][0], 4, 6)], {GROUP}, set())
    with pytest.raises(ValueError, match="Duplicate"):
        exposure._reconcile(rows + rows, {GROUP}, set())
