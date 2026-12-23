"""Public/private separation, reproducibility and fail-closed review CLI."""

import json
from pathlib import Path
from typing import Any

import pytest

from agents import navigation_review as review
from agents.artifacts import digest

Row = dict[str, Any]


def test_public_evidence_chain() -> None:
    folder = review.REPO_ROOT / "docs/evidence"
    nav, check, actual = [
        json.loads((folder / f"navigation_{stage}_20261212.json").read_bytes())
        for stage in ("refinement", "preflight", "review")
    ]
    assert (
        digest(nav)
        == check["input_run"]
        == actual["input_run"]
        == json.loads(review.CONFIG.read_bytes())["input_run"]
    )
    assert check["protocol_sha256"] == actual["protocol_sha256"] == review.PROTOCOL
    assert check["windows_read"] == 0 and check["vv_vh"]["screen"] is None
    assert actual["windows_read"] == 1
    assert actual["hh_hv"]["candidates"] + 1 == nav["totals"]["candidates"]
    assert actual["hh_hv"]["detector_eligible"] == 0
    assert actual["vv_vh"]["screen"]["outcome"] == "single_candidate_unverified"
    assert actual["vv_vh"]["screen"]["valid_pixels_both"] == 256**2
    assert not actual["identity_verified"] and not actual["labels_admitted"]
    for record in (nav, check, actual):
        assert not record["training_approved"]
        for field in (
            "product_id",
            "product_name",
            "lon",
            "lat",
            "peak_xy",
            "grid_utc",
            "estimated_utc",
            "fixes",
            "tile_indices",
        ):
            assert f'"{field}":' not in json.dumps(record)


@pytest.fixture
def scenario(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    compat = {
        "status": "hh_hv_catalogue_only",
        "candidates": 8,
        "by_voyage": {},
        "by_platform": {},
        "native_groups": 8,
        "prior_roi_conflicts": 1,
        "same_ship_voyage_groups": [],
        "detector_eligible": 0,
        "transfer_compatibility_established": False,
        "navigation_roi_pairs_within_guard": [["PRIVATE", "PRIVATE"]],
        "by_candidate": [{"product_id": "PRIVATE"}],
    }
    monkeypatch.setattr(review, "ROOT", tmp_path)
    monkeypatch.setattr(
        review,
        "_inputs_for_review",
        lambda rules: ({"lon": 0.0, "lat": 0.0}, {"secret": "PRIVATE"}, {}, compat),
    )
    monkeypatch.setattr(
        review,
        "plan_window",
        lambda *a, **kw: {"window": "PRIVATE", "public": {"tiles_per_band": 1}},
    )
    monkeypatch.setattr(review, "check_water", lambda *a: {"water_eligible": True})
    return tmp_path


def test_preflight_no_measurement_or_label(
    scenario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        review, "ensure_measurement", lambda *a, **kw: pytest.fail("Raster requested")
    )
    assert review.main(["--preflight"]) == 0
    (path,) = scenario.glob("review/*/public_summary.json")
    summary = json.loads(path.read_bytes())
    assert "PRIVATE" not in path.read_text()
    assert summary["vv_vh"]["screen"] is None
    assert (
        summary["hh_hv"]["detector_eligible"]
        == summary["windows_read"]
        == summary["labels_admitted"]
        == 0
    )
    assert not any(
        summary[k]
        for k in (
            "independent_review",
            "detector_run",
            "identity_verified",
            "training_approved",
            "evaluation_approved",
        )
    )
    assert review.main(["--preflight", "--verify", str(path)]) == 0
    assert review.main(["--preflight"]) == 0
    path.with_name("private.json").write_bytes(b"{}")
    assert review.main(["--preflight", "--verify", str(path)]) == 1
    assert review.main(["--preflight"]) == 1


def test_preview_must_replay(scenario: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def pair(*a: object, download: bool) -> tuple[Row, Row, bytes]:
        assert not download
        return {"screen": {"valid_support": True}}, {"tile": "PRIVATE"}, b"PNG"

    monkeypatch.setattr(review, "_read_pair", pair)
    assert review.main([]) == 0
    (path,) = scenario.glob("review/*/public_summary.json")
    assert "PRIVATE" not in path.read_text()
    assert review.main(["--verify", str(path)]) == 0
    assert review.main(["--preflight", "--verify", str(path)]) == 1
    path.with_name("review.png").write_bytes(b"modified")
    assert review.main(["--verify", str(path)]) == 1


def test_failed_input_never_means_zero_returns(
    scenario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def missing(*args: object, **kwargs: object) -> None:
        raise FileNotFoundError("missing")

    monkeypatch.setattr(review, "ensure_measurement", missing)
    assert review.main([]) == 1
    assert not (scenario / "review").exists()
    with pytest.raises(SystemExit):
        review.main(["--preflight", "--download"])
    with pytest.raises(SystemExit):
        review.main(["--verify", "file", "--download"])


def test_protocol_cannot_be_changed(
    scenario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    rules = json.loads(review.CONFIG.read_bytes())
    assert digest(rules) == review.PROTOCOL
    rules["allow_training"] = True
    custom = scenario / "custom.json"
    custom.write_text(json.dumps(rules))
    monkeypatch.setattr(review, "CONFIG", custom)
    assert review.main(["--preflight"]) == 1
    assert not (scenario / "review").exists()


def test_bound_refinement_rejects_tampering(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(review, "ROOT", tmp_path)
    receipt = {"private_evidence_sha256": digest({"original": True})}
    folder = tmp_path / "refinement" / digest(receipt)
    folder.mkdir(parents=True)
    (folder / "public_summary.json").write_text(json.dumps(receipt))
    (folder / "private.json").write_text("{}")
    with pytest.raises(ValueError, match="refinement evidence"):
        review._inputs_for_review({"input_run": digest(receipt)})


def test_insufficient_storage_is_retryable(
    scenario: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def blocked(*args: object, **kwargs: object) -> None:
        raise review.StorageBlockedError("low space")

    monkeypatch.setattr(review, "ensure_measurement", blocked)
    assert review.main(["--download"]) == review.STORAGE_BLOCKED_EXIT
    assert not (scenario / "review").exists()
