"""Exercise durable retry and replay across stage boundaries without a GPU."""

import errno
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from subprocess import CompletedProcess
from typing import Any
from unittest.mock import Mock

import pytest

from agents import pipeline, watch
from agents.artifacts import sha256_file
from agents.ingest.storage import STORAGE_BLOCKED_EXIT, StorageBlockedError

UUID = "42286d3d-cd80-4dc7-9aec-1613992b8256"
PRODUCT: dict[str, Any] = {
    "Id": UUID,
    "ContentDate": {"Start": "2026-10-19T21:47:04Z"},
    "Name": "S1D_IW_GRDH_1SDV_20261019T214704_20261019T214729_005090_009A27_817B.SAFE",
}
NOW = datetime(2026, 10, 20, tzinfo=timezone.utc)


@pytest.fixture
def settings(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    archive = tmp_path / "archive"
    archive.mkdir()
    (archive / "ais_stream_2026-10-19.csv").write_text(
        "mmsi,lon,lat,timestamp\n316000001,-52,47,2026-10-19T21:47:00Z\n"
    )
    monkeypatch.setattr(
        watch,
        "assess",
        lambda products, *_: [
            {
                "product_id": p["Id"],
                "acquired": p["ContentDate"]["Start"],
                "eligible": True,
            }
            for p in products
        ],
    )
    return dict(
        aoi="example",
        archive_dir=str(archive),
        record_dir=tmp_path,
        cache_dir=str(tmp_path),
        versions={},
        env={},
    )


def _saved(settings: dict[str, Any]) -> Path:
    return Path(settings["record_dir"]) / "records" / "example" / f"{UUID}.json"


def test_assessment_binds_snapshot_before_new_observations(
    settings: dict[str, Any],
) -> None:
    archive = settings["archive_dir"]
    start = PRODUCT["ContentDate"]["Start"]
    window = watch.read_ais_window(archive, start)
    row = {
        "product_id": UUID,
        "acquired": start,
        "ais_window_sha256": window.fingerprint(),
        "ais_observations": len(window.rows),
    }
    first = watch.acquisition_versions({}, PRODUCT, archive)
    with next(Path(archive).glob("*.csv")).open("a") as stream:
        stream.write("316000002,-52,47,2026-10-19T21:47:10Z\n")
    frozen = watch.acquisition_versions({}, PRODUCT, archive, assessment=row)
    assert frozen == first
    assert frozen != watch.acquisition_versions({}, PRODUCT, archive)
    with pytest.raises(ValueError, match="AIS window changed"):
        watch.snapshot_ais(settings["record_dir"], archive, row, frozen)


def test_shortage_keeps_budget_and_respects_backoff(settings: dict[str, Any]) -> None:
    runner = Mock(side_effect=OSError(errno.ENOSPC, "full"))
    for n in range(watch.MAX_FAILED_ATTEMPTS + 1):
        when = NOW + timedelta(hours=n)
        outcome = watch.run_check([PRODUCT], **settings, runner=runner, now=when)
        assert outcome["outcome"] == "resource_blocked"
        assert not watch.run_check([PRODUCT], **settings, runner=runner, now=when)[
            "eligible_pending"
        ]
    saved = json.loads(_saved(settings).read_text())
    assert saved["retry_exhausted"] is False
    assert len(saved["attempts"]) == watch.MAX_FAILED_ATTEMPTS + 1
    assert all(a["resource"] == "disk_space" for a in saved["attempts"])


def test_retry_one_failed_uuid_preserves_history(settings: dict[str, Any]) -> None:
    fail = Mock(side_effect=RuntimeError("input error"))
    for n in range(watch.MAX_FAILED_ATTEMPTS):
        outcome = watch.run_check(
            [PRODUCT], **settings, runner=fail, now=NOW + timedelta(hours=n)
        )
        assert outcome["outcome"] == "failed"
    before = _saved(settings).read_bytes()
    assert json.loads(before)["retry_exhausted"]
    check = watch.run_check(
        [], **settings, retry_product=UUID, check_only=True, now=NOW + timedelta(days=1)
    )
    assert check["eligible_pending"] == 1
    assert _saved(settings).read_bytes() == before
    with pytest.raises(ValueError, match="other discovery"):
        watch.run_check([PRODUCT], **settings, retry_product=UUID)
    success = Mock(
        return_value={
            "sar_product_id": UUID,
            "pipeline_status": "completed",
            "processing": {"complete": True, "sar_product_id": UUID},
        }
    )
    result = watch.run_check([], **settings, retry_product=UUID, runner=success)
    assert result["outcome"] == "processed"
    saved = json.loads(_saved(settings).read_text())
    assert saved["attempts"][:-1] == json.loads(before)["attempts"]
    assert saved["attempts"][-1]["manual_retry"] is True
    assert not saved["retry_exhausted"]
    assert success.call_args.kwargs["env"]["TARGET_PRODUCT_ID"] == UUID
    assert success.call_args.kwargs["env"]["TRITONEYE_CATALOGUE_SHA256"] == (
        saved["attempts"][-1]["provenance"]["dataset"]["catalogue_sha256"]
    )
    with pytest.raises(ValueError, match="failed attempt"):
        watch.run_check([], **settings, retry_product=UUID, runner=success)
    success.assert_called_once()


@pytest.mark.parametrize("changed", ["catalogue", "ais", "uuid", "aoi"])
def test_retry_rejects_input_drift(settings: dict[str, Any], changed: str) -> None:
    watch.run_check([PRODUCT], **settings, runner=Mock(side_effect=RuntimeError()))
    path = _saved(settings)
    original = json.loads(path.read_text())
    if changed == "ais":
        next(Path(settings["archive_dir"]).glob("*.csv")).unlink()
    elif changed == "catalogue":
        original["catalogue"]["Checksum"] = ["different"]
    elif changed == "uuid":
        original["attempts"][-1]["selected_product_id"] = "wrong"
    else:
        original["aoi"] = "wrong"
    path.write_text(json.dumps(original))
    runner = Mock()
    with pytest.raises(ValueError):
        watch.run_check([], **settings, retry_product=UUID, runner=runner)
    runner.assert_not_called()
    assert json.loads(path.read_text()) == original


def test_storage_exit_survives_pipeline_boundary(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(pipeline, "mission_directory", lambda _: tmp_path)
    runner = Mock(return_value=CompletedProcess(["ingest"], STORAGE_BLOCKED_EXIT, ""))
    monkeypatch.setattr(pipeline.subprocess, "run", runner)
    with pytest.raises(StorageBlockedError):
        pipeline.run_pipeline(env={"TRITONEYE_TRACKING": "off"})
    runner.assert_called_once()
    outcome = json.loads((tmp_path / "failure.json").read_text())
    assert outcome["status"] == "resource_blocked"
    assert outcome["resource"] == "disk_space"
    assert not (tmp_path / "mission.json").exists()


def test_replay_takes_new_identity_from_copied_ais(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    original = tmp_path / "original.csv"
    original.write_text("old content")
    parent = {
        "mission_id": "previous",
        "sar_product_id": UUID,
        "ais_telemetry": str(original),
        "run_provenance": {"version_key": "old"},
        "pipeline_status": "completed",
        "evaluation": {"scored": True},
    }
    monkeypatch.setattr(pipeline, "mission_directory", lambda _: tmp_path)
    monkeypatch.setattr(pipeline, "processing_versions", lambda *_: {"code": "new"})
    copy = pipeline.shutil.copyfile

    def snapshot(source: str, target: Path) -> None:
        copy(source, target)
        original.write_text("changed after snapshot")

    def execute(args: list[str], **kwargs: Any) -> CompletedProcess[str]:
        current = json.loads(kwargs["input"])
        assert kwargs["env"]["TARGET_PRODUCT_ID"] == UUID
        assert current["source_run_provenance"]["version_key"] == "old"
        assert current["run_provenance"]["code"] == "new"
        assert "evaluation" not in current and "pipeline_status" not in current
        return CompletedProcess(args, 0, json.dumps(current))

    monkeypatch.setattr(pipeline.shutil, "copyfile", snapshot)
    monkeypatch.setattr(pipeline.subprocess, "run", execute)
    result = pipeline.run_pipeline(parent, env={"TRITONEYE_TRACKING": "off"})
    new = result["run_provenance"]
    assert new["version_key"] != "old"
    assert new["dataset"]["ais_sha256"] == sha256_file(tmp_path / "ais_filtered.csv")
    assert new["dataset"]["ais_sha256"] != sha256_file(original)
    assert parent["run_provenance"] == {"version_key": "old"}
