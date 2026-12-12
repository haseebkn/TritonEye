"""No single-view diagnostic can admit an identity or a supervised label."""

import json
from pathlib import Path

import pytest

from agents import navigation_motion as motion
from agents.artifacts import digest


@pytest.mark.parametrize(
    "changes,expected",
    [
        ({}, "abstain_no_pair"),
        ({"status": "insufficient_support"}, "insufficient_support"),
        ({"vh_extended_count": 1}, "abstain_extended_or_clipped"),
        ({"peaks": [{"ambiguous": True}]}, "abstain_competing_pairs"),
        ({"peaks": [{"ambiguous": False}] * 2}, "abstain_competing_pairs"),
        ({"peaks": [{"ambiguous": False}]}, "one_pair_unverified"),
    ],
)
def test_blind_screen_disposition(changes: motion.Row, expected: str) -> None:
    result = motion._decision(
        {"version": "test", "status": "ok", "peaks": [], **changes}
    )
    assert result["status"] == expected
    assert not result["independent_observation"]


def test_public_results_bound_to_review() -> None:
    public = json.loads(
        (motion.RECEIPT.parent / "navigation_motion_20261212.json").read_text()
    )
    assert (
        public["phase3_review"]
        == digest(json.loads(motion.RECEIPT.read_bytes()))
        == motion.REVIEW
    )
    assert public["orbit_sha256"] == motion.ORBIT_SHA256
    assert public["second_screen"]["paired_components"] == 0
    assert public["second_screen"]["vh_extended_count"] == 1
    assert public["second_screen"]["status"] == "abstain_extended_or_clipped"
    assert public["original_peak"]["uncorrected_m"] == 330.4
    assert public["original_peak"]["compensated_m"] == 41.2
    assert (
        public["original_peak"]["compensated_m"]
        == public["original_peak"]["sensitivity_m"]["5"]
    )
    assert not public["labels_admitted"] and not public["training_approved"]
    assert (
        not public["evaluation_approved"]
        and not public["independent_identity_verified"]
    )
    for k in (
        "lon",
        "lat",
        "product_id",
        "peak_xy",
        "grid_utc",
        "fixes",
        "tile_indices",
        "x",
        "y",
    ):
        assert f'"{k}":' not in json.dumps(public)


def test_saved_record_fails_on_corruption(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    def synthetic(*, download: bool) -> tuple[motion.Row, motion.Row]:
        assert not download
        return {"original_peak": {}, "second_screen": {"status": "abstain"}}, {
            "test": 1
        }

    monkeypatch.setattr(motion, "ROOT", tmp_path)
    monkeypatch.setattr(motion, "assess", synthetic)
    assert motion.main([]) == 0
    (receipt,) = tmp_path.glob("motion/*/public_summary.json")
    assert motion.main(["--verify", str(receipt)]) == 0
    receipt.with_name("private.json").write_text("{}")
    assert motion.main(["--verify", str(receipt)]) == 1
    assert motion.main([]) == 1
    with pytest.raises(SystemExit):
        motion.main(["--download", "--verify", str(receipt)])


def test_cannot_use_changed_review(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    folder = tmp_path / "review" / motion.REVIEW
    folder.mkdir(parents=True)
    (folder / "private.json").write_text("{}")
    (folder / "public_summary.json").write_bytes(motion.RECEIPT.read_bytes())
    monkeypatch.setattr(motion, "ROOT", tmp_path)
    with pytest.raises(ValueError, match="Unrecognized"):
        motion._validate_inputs()
    assert motion.main([]) == 1
    assert not (tmp_path / "motion").exists()
