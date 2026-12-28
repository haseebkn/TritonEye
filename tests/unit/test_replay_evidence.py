"""Acquisition time and calibration evidence for relocated missions.

Every file here is synthetic. No archived scene, mission or watcher record is
read, changed or copied.
"""

import copy
import importlib
import json
import shutil
from pathlib import Path, PureWindowsPath
from subprocess import CompletedProcess
from typing import Any, Callable

import pytest

from agents import pipeline
from agents.artifacts import sha256_file, write_json
from agents.replay_paths import rebase_inputs

Row = dict[str, Any]
OLD = PureWindowsPath(r"E:\TritonEye")
MISSION = Path("missions/run1")
PRODUCT = "42286d3d-cd80-4dc7-9aec-1613992b8256"
WATCH = Path(f"data/watch/records/coast/{PRODUCT}.json")
TIME = "2026-08-01T12:00:00.250000Z"
SAFE = Path("data/raw/scene.SAFE")
BANDS = ("VV", "VH")


def raster(root: Path, band: str) -> Path:
    return root / SAFE / "measurement" / f"s1d-iw-grd-{band.lower()}-scene.tiff"


def table(root: Path, band: str) -> Path:
    name = f"calibration-{raster(root, band).stem}.xml"
    return root / SAFE / "annotation" / "calibration" / name


class Archive:
    """One mission folder with every record that states time or calibration."""

    def __init__(self, root: Path) -> None:
        self.root = root
        hashes, bands = {}, {}
        for band in BANDS:
            for path, text in (
                (raster(root, band), f"{band} pixels"),
                (table(root, band), f"{band} gains"),
            ):
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(text.encode())
            hashes[band] = sha256_file(raster(root, band))
            bands[band] = str(OLD / raster(root, band).relative_to(root))
        ais = root / MISSION / "ais_filtered.csv"
        ais.parent.mkdir(parents=True)
        ais.write_bytes(b"sample")
        self.tables = {band: sha256_file(table(root, band)) for band in BANDS}
        self.payload: Row = {
            "mission_id": "run1",
            "sar_product_id": PRODUCT,
            "sar_bands": bands,
            "ais_telemetry": str(OLD / MISSION / ais.name),
            "acquisition_time": TIME,
            "catalogue_content_date": {"Start": TIME},
        }
        processing: Row = {
            "sar_product_id": PRODUCT,
            "input_sha256": hashes,
            "input_paths": bands,
            "acquisition_time": TIME,
            "calibration_sha256": dict(self.tables),
        }
        self.inference: Row = {**self.payload, "processing": copy.deepcopy(processing)}
        self.processing = processing
        self.attempt: Row = {
            "execution_dir": str(OLD / MISSION),
            # Execution times must never be read as acquisition times.
            "started_at": "2026-08-03T01:00:00Z",
            "finished_at": "2026-08-03T01:30:00Z",
            "filtered_ais_sha256": sha256_file(ais),
            "selected_product_id": PRODUCT,
            "processed_product_id": PRODUCT,
            "actual_processing": copy.deepcopy(processing),
        }
        self.watch: Row = {
            "product_id": PRODUCT,
            "acquisition": {"acquired": TIME},
            "catalogue": {"ContentDate": {"Start": TIME}},
            "attempts": [self.attempt],
        }

    def replay(self) -> Row:
        folder = self.root / MISSION
        write_json(folder / "ingest.json", self.payload)
        write_json(folder / "inference.json", self.inference)
        write_json(folder / "processing.json", self.processing)
        write_json(self.root / WATCH, self.watch)
        return rebase_inputs(self.payload, folder / "ingest.json", str(OLD), self.root)

    def verified(self) -> Row:
        return dict(self.replay()["replay_verified_inputs"])

    def records(self) -> list[Row]:
        return [
            self.inference["processing"],
            self.processing,
            self.attempt["actual_processing"],
        ]


@pytest.fixture
def archive(tmp_path: Path) -> Archive:
    return Archive(tmp_path.resolve())


def _set(record: Row, path: str, value: Any) -> None:
    *parents, last = path.split(".")
    for key in parents:
        record = record[key]
    record[last] = value


# Acquisition time


def test_exact_time_is_verified(archive: Archive) -> None:
    result = archive.replay()
    assert result["acquisition_time"] == TIME
    verified = result["replay_verified_inputs"]
    assert verified["acquisition_time"] == TIME
    assert verified["acquisition_time_status"] == "verified"


@pytest.mark.parametrize(
    "same",
    [
        "2026-08-01T12:00:00.250000+00:00",
        "2026-08-01T09:30:00.25-02:30",
        "2026-08-01T14:00:00.250+02:00",
        "2026-08-01T12:00:00.25Z",
        "2026-08-01T12:00:00.25000000Z",
    ],
)
def test_equivalent_offsets_and_fraction_formats(archive: Archive, same: str) -> None:
    archive.payload["acquisition_time"] = same
    result = archive.replay()
    assert result["acquisition_time"] == same  # Archived text is not rewritten.
    assert result["replay_verified_inputs"]["acquisition_time"] == TIME


@pytest.mark.parametrize(
    "other",
    [
        "2026-08-01T12:04:00.250000Z",  # The reported four-minute discrepancy.
        "2026-08-01T12:00:01.250000Z",
        "2026-08-01T12:00:00.250001Z",
        "2026-08-01T12:00:00Z",
        "2026-08-01T12:00:00.250000+00:30",
        "2026-08-02T12:00:00.250000Z",
    ],
)
@pytest.mark.parametrize(
    "record,path",
    [
        ("payload", "acquisition_time"),
        ("payload", "catalogue_content_date.Start"),
        ("inference", "acquisition_time"),
        ("inference", "processing.acquisition_time"),
        ("processing", "acquisition_time"),
        ("watch", "acquisition.acquired"),
        ("watch", "catalogue.ContentDate.Start"),
        ("attempt", "actual_processing.acquisition_time"),
    ],
)
def test_contradictory_time(
    archive: Archive, record: str, path: str, other: str
) -> None:
    _set(getattr(archive, record), path, other)
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


@pytest.mark.parametrize("name", ["run_provenance", "provenance"])
def test_contradictory_time_in_provenance(archive: Archive, name: str) -> None:
    dataset = {
        "ais_sha256": archive.attempt["filtered_ais_sha256"],
        "acquisition_time": "2026-08-01T12:04:00.250000Z",
    }
    archive.payload[name] = {"dataset": dataset}
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


def test_ingest_record_is_checked_when_another_manifest_is_used(
    archive: Archive,
) -> None:
    archive.replay()
    folder = archive.root / MISSION
    ingest = {**archive.payload, "acquisition_time": "2026-08-01T12:04:00.250000Z"}
    write_json(folder / "ingest.json", ingest)
    write_json(folder / "mission.json", archive.payload)
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        rebase_inputs(archive.payload, folder / "mission.json", str(OLD), archive.root)


def test_midnight_and_date_boundaries(archive: Archive) -> None:
    for text, path in (
        (json.dumps(archive.payload), "payload"),
        (json.dumps(archive.inference), "inference"),
        (json.dumps(archive.processing), "processing"),
        (json.dumps(archive.watch), "watch"),
    ):
        moved = json.loads(text.replace(TIME, "2026-12-31T23:59:59.999999Z"))
        setattr(archive, path, moved)
    archive.payload["acquisition_time"] = "2027-01-01T00:59:59.999999+01:00"
    verified = archive.verified()
    assert verified["acquisition_time"] == "2026-12-31T23:59:59.999999Z"
    archive.payload["acquisition_time"] = "2027-01-01T00:00:00Z"
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


@pytest.mark.parametrize(
    "value",
    [
        "2026-08-01T12:00:00.250000",  # No zone. Local or UTC cannot be known.
        "2026-08-01",
        "yesterday",
        "",
        1785585600,
        True,
        ["2026-08-01T12:00:00.250000Z"],
        "2026-13-01T12:00:00Z",
        "2026-08-01T12:00:00.2500001Z",  # Too fine to compare without loss.
    ],
)
def test_malformed_or_naive_time(archive: Archive, value: Any) -> None:
    archive.payload["acquisition_time"] = value
    with pytest.raises(ValueError, match="Unusable archived acquisition time"):
        archive.replay()
    archive.payload["acquisition_time"] = TIME
    archive.attempt["actual_processing"]["acquisition_time"] = value
    with pytest.raises(ValueError, match="Unusable archived acquisition time"):
        archive.replay()


def test_missing_historical_times_are_never_invented(archive: Archive) -> None:
    for record in archive.records():
        del record["acquisition_time"]
    result = archive.replay()
    assert result["acquisition_time"] == TIME
    verified = result["replay_verified_inputs"]
    assert verified["acquisition_time"] is None
    assert verified["acquisition_time_status"] == "historically_unverifiable"

    del archive.payload["acquisition_time"]
    del archive.payload["catalogue_content_date"]
    del archive.inference["acquisition_time"]
    del archive.inference["catalogue_content_date"]
    del archive.watch["acquisition"], archive.watch["catalogue"]
    result = archive.replay()
    assert "acquisition_time" not in result
    status = result["replay_verified_inputs"]["acquisition_time_status"]
    assert status == "historically_unverifiable"


def test_processing_time_alone_is_not_copied_into_the_payload(
    archive: Archive,
) -> None:
    archive.payload["acquisition_time"] = None
    result = archive.replay()
    assert result["acquisition_time"] is None
    status = result["replay_verified_inputs"]["acquisition_time_status"]
    assert status == "historically_unverifiable"


# Calibration tables


def test_matching_tables_are_verified_per_band(archive: Archive) -> None:
    verified = archive.verified()
    assert verified["calibration_status"] == "verified"
    assert verified["calibration_verified_bands"] == ["VH", "VV"]
    assert verified["calibration_current_sha256"] == archive.tables


@pytest.mark.parametrize("band", BANDS)
def test_modified_or_missing_table(archive: Archive, band: str) -> None:
    path = table(archive.root, band)
    path.write_bytes(path.read_bytes() + b" ")
    with pytest.raises(ValueError, match=f"{band} calibration SHA-256 mismatch"):
        archive.replay()
    path.unlink()
    with pytest.raises(ValueError, match=f"Missing {band} calibration table"):
        archive.replay()


def test_swapped_tables(archive: Archive) -> None:
    vv, vh = (table(archive.root, band) for band in BANDS)
    first, second = vv.read_bytes(), vh.read_bytes()
    vv.write_bytes(second)
    vh.write_bytes(first)
    with pytest.raises(ValueError, match="calibration SHA-256 mismatch"):
        archive.replay()


@pytest.mark.parametrize("band", BANDS)
@pytest.mark.parametrize("place", range(3))
def test_contradictory_table_digests(archive: Archive, place: int, band: str) -> None:
    archive.records()[place]["calibration_sha256"][band] = "a" * 64
    with pytest.raises(ValueError, match=f"Contradictory {band} calibration"):
        archive.replay()


@pytest.mark.parametrize("name", ["payload", "provenance", "attempt"])
def test_other_records_can_contradict_the_tables(archive: Archive, name: str) -> None:
    wrong = {"calibration_sha256": {"VH": "b" * 64}}
    if name == "provenance":
        archive.payload["run_provenance"] = {"dataset": wrong}
    else:
        getattr(archive, name).update(wrong)
    with pytest.raises(ValueError, match="Contradictory VH calibration"):
        archive.replay()


@pytest.mark.parametrize("value", ["", "a" * 63, "g" * 64, 5, True, ["a" * 64]])
def test_malformed_table_digest(archive: Archive, value: Any) -> None:
    archive.processing["calibration_sha256"]["VV"] = value
    with pytest.raises(ValueError, match="SHA-256"):
        archive.replay()


@pytest.mark.parametrize("value", [[], "a" * 64, {"HH": "a" * 64}])
def test_malformed_table_record(archive: Archive, value: Any) -> None:
    archive.processing["calibration_sha256"] = value
    with pytest.raises(ValueError, match="calibration"):
        archive.replay()


def test_historical_mission_without_table_digests(archive: Archive) -> None:
    """None of the 38 archived processing records holds a table digest."""
    for record in archive.records():
        del record["calibration_sha256"]
    verified = archive.verified()
    assert verified["calibration_status"] == "historically_unverifiable"
    assert verified["calibration_verified_bands"] == []
    # Recorded only to notice later changes, never as original evidence.
    assert verified["calibration_current_sha256"] == archive.tables
    table(archive.root, "VV").unlink()
    verified = archive.verified()
    assert verified["calibration_status"] == "historically_unverifiable"
    assert verified["calibration_current_sha256"]["VV"] is None


@pytest.mark.parametrize("kept", BANDS)
def test_partial_table_evidence(archive: Archive, kept: str) -> None:
    lost = next(band for band in BANDS if band != kept)
    for number, record in enumerate(archive.records()):
        tables = record["calibration_sha256"]
        if number:
            del tables[lost]
        else:
            tables[lost] = None
    verified = archive.verified()
    assert verified["calibration_status"] == "partially_verified"
    assert verified["calibration_verified_bands"] == [kept]
    table(archive.root, kept).write_bytes(b"other")
    with pytest.raises(ValueError, match=f"{kept} calibration SHA-256 mismatch"):
        archive.replay()


def test_redirected_tables_are_refused(archive: Archive) -> None:
    folder = table(archive.root, "VV").parent
    other = archive.root / "elsewhere"
    folder.rename(other)
    try:
        folder.symlink_to(other, target_is_directory=True)
    except OSError:
        importlib.import_module("_winapi").CreateJunction(str(other), str(folder))
    with pytest.raises(ValueError, match="Unsafe"):
        archive.replay()
    for record in archive.records():
        del record["calibration_sha256"]
    with pytest.raises(ValueError, match="Unsafe"):
        archive.replay()


# Verification carried through the replayed mission

Runner = Callable[..., Row]


@pytest.fixture
def run(archive: Archive, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Runner:
    """Replay with the stage processes replaced by their recorded contract."""
    work = tmp_path / "execution"
    work.mkdir()
    monkeypatch.setattr(pipeline, "mission_directory", lambda _: work)

    def execute(
        during: Callable[[], None] = lambda: None,
        before: Callable[[], None] = lambda: None,
        calls: list[str] | None = None,
        **changes: Any,
    ) -> Row:
        payload = archive.replay()
        before()

        def stage(args: list[str], **kwargs: Any) -> CompletedProcess[str]:
            current = json.loads(kwargs["input"])
            name = args[2].split(".")[1]
            if calls is not None:
                calls.append(name)
            if name == "inference":
                current["processing"] = {
                    "acquisition_time": current.get("acquisition_time"),
                    "input_sha256": {
                        b: sha256_file(p) for b, p in current["sar_bands"].items()
                    },
                    "calibration_sha256": {
                        b: sha256_file(table(archive.root, b)) for b in BANDS
                    },
                    **changes,
                }
                during()
            return CompletedProcess(args, 0, json.dumps(current))

        monkeypatch.setattr(pipeline.subprocess, "run", stage)
        return pipeline.run_pipeline(payload, env={"TRITONEYE_TRACKING": "off"})

    return execute


def test_verified_evidence_reaches_the_completed_mission(
    archive: Archive, run: Runner
) -> None:
    calls: list[str] = []
    verified = run(calls=calls)["replay_verified_inputs"]
    assert calls == ["inference", "correlation", "evaluate", "report"]
    assert verified["calibration_status"] == "verified"
    assert verified["acquisition_time_status"] == "verified"


def test_historical_replay_stays_distinguishable(archive: Archive, run: Runner) -> None:
    for record in archive.records():
        del record["calibration_sha256"], record["acquisition_time"]
    result = run()
    # The new run recorded digests, but they cannot vouch for the original run.
    assert result["processing"]["calibration_sha256"] == archive.tables
    verified = result["replay_verified_inputs"]
    assert verified["calibration_status"] == "historically_unverifiable"
    assert verified["acquisition_time_status"] == "historically_unverifiable"


@pytest.mark.parametrize("historical", [False, True])
@pytest.mark.parametrize("band", BANDS)
def test_table_changed_after_preflight_stops_before_inference(
    archive: Archive, run: Runner, band: str, historical: bool
) -> None:
    if historical:
        for record in archive.records():
            del record["calibration_sha256"]
    calls: list[str] = []
    with pytest.raises(ValueError, match="Calibration tables changed"):
        run(before=lambda: _write(archive, band), calls=calls)
    assert calls == []


@pytest.mark.parametrize("band", BANDS)
def test_table_changed_during_inference(
    archive: Archive, run: Runner, band: str
) -> None:
    calls: list[str] = []
    with pytest.raises(ValueError, match="Calibration tables changed"):
        run(during=lambda: _write(archive, band), calls=calls)
    assert calls == ["inference"]


def _write(archive: Archive, band: str) -> None:
    table(archive.root, band).write_bytes(b"different gains")


@pytest.mark.parametrize(
    "used", [None, {"VV": "a" * 64, "VH": "a" * 64}, {"VV": "a" * 64}]
)
def test_inference_must_confirm_the_verified_tables(run: Runner, used: Any) -> None:
    with pytest.raises(ValueError, match="did not use the verified calibration"):
        run(calibration_sha256=used)


@pytest.mark.parametrize("used", [None, "2026-08-01T12:04:00.250000Z"])
def test_inference_must_confirm_the_verified_time(run: Runner, used: Any) -> None:
    with pytest.raises(ValueError, match="did not use the verified acquisition time"):
        run(acquisition_time=used)


def test_bad_time_is_rejected_before_any_stage(archive: Archive, run: Runner) -> None:
    archive.payload["acquisition_time"] = "2026-08-01T12:04:00.250000Z"
    calls: list[str] = []
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        run(calls=calls)
    assert calls == []


def test_changed_radar_input_is_still_detected(run: Runner) -> None:
    with pytest.raises(ValueError, match="Verified radar input changed"):
        run(input_sha256={"VV": "a" * 64, "VH": "a" * 64})


# Every record beside the mission counts, whichever stage wrote it

LATE = "2026-08-01T12:04:00.250000Z"
ADJACENT = (
    "mission.json",
    "inference_payload.json",
    "correlation.json",
    "evaluate.json",
    "report.json",
    "replay_input.json",
    "failure.json",
    "detections.geojson",
    "outside_study_area.geojson",
)


def _beside(archive: Archive, name: str, path: str, value: Any) -> None:
    """Add one more stage record that states ``value`` at a nested place."""
    for key in reversed(path.split(".")):
        value = {key: value}
    write_json(archive.root / MISSION / name, value)


@pytest.mark.parametrize("name", ADJACENT)
@pytest.mark.parametrize(
    "path",
    [
        "acquisition_time",
        "processing.acquisition_time",
        "catalogue_content_date.Start",
        "source_run_provenance.dataset.acquisition_time",
        "replay_verified_inputs.acquisition_time",
    ],
)
def test_adjacent_record_with_another_time(
    archive: Archive, name: str, path: str
) -> None:
    _beside(archive, name, path, TIME)
    assert archive.verified()["acquisition_time_status"] == "verified"
    _beside(archive, name, path, LATE)
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


@pytest.mark.parametrize("name", ADJACENT)
@pytest.mark.parametrize("band", BANDS)
def test_adjacent_record_with_another_table(
    archive: Archive, name: str, band: str
) -> None:
    path = "processing.calibration_sha256"
    _beside(archive, name, path, archive.tables)
    assert archive.verified()["calibration_status"] == "verified"
    _beside(archive, name, path, {**archive.tables, band: "a" * 64})
    with pytest.raises(ValueError, match=f"Contradictory {band} calibration"):
        archive.replay()


@pytest.mark.parametrize("name", ADJACENT)
@pytest.mark.parametrize(
    "path,value,message",
    [
        ("processing.input_sha256", {"VV": "a" * 64, "VH": "a" * 64}, "SAR SHA-256"),
        ("processing.input_sha256", {"VV": "a" * 64}, "SAR SHA-256"),
        ("run_provenance.dataset.ais_sha256", "a" * 64, "AIS SHA-256"),
        ("attempt.filtered_ais_sha256", "a" * 64, "AIS SHA-256"),
        ("sar_product_id", "66d3167d-240a-459a-8066-75b9d2a458f2", "product"),
        ("selected_product_id", "66d3167d-240a-459a-8066-75b9d2a458f2", "product"),
        ("mission_id", "run2", "mission"),
        ("sar_bands", {"VV": "other.tiff", "VH": "other.tiff"}, "band paths"),
    ],
)
def test_adjacent_record_with_another_identity_or_input(
    archive: Archive, name: str, path: str, value: Any, message: str
) -> None:
    _beside(archive, name, path, value)
    with pytest.raises(ValueError, match=message):
        archive.replay()


@pytest.mark.parametrize("place", ["catalogue", "source_product"])
def test_both_catalogue_dates_in_one_record_are_compared(
    archive: Archive, place: str
) -> None:
    record: Row = {
        "catalogue_content_date": {"Start": TIME},
        place: {"ContentDate": {"Start": TIME}},
    }
    write_json(archive.root / MISSION / "mission.json", record)
    assert archive.verified()["acquisition_time_status"] == "verified"
    record[place]["ContentDate"]["Start"] = LATE
    write_json(archive.root / MISSION / "mission.json", record)
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


def test_time_inside_a_detection_feature_is_evidence(archive: Archive) -> None:
    properties = {"properties": {"acquisition_time": LATE}}
    _beside(archive, "detections.geojson", "features", [properties])
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()


def test_other_attempts_at_the_same_product_must_agree(archive: Archive) -> None:
    other: Row = {
        "execution_dir": str(OLD / "missions/run0"),
        "selected_product_id": PRODUCT,
        "processed_product_id": PRODUCT,
        "filtered_ais_sha256": "c" * 64,  # A later run may use a newer AIS file.
        "actual_processing": copy.deepcopy(archive.processing),
    }
    archive.watch["attempts"].insert(0, other)
    assert archive.verified()["acquisition_time_status"] == "verified"
    other["actual_processing"]["acquisition_time"] = LATE
    with pytest.raises(ValueError, match="Contradictory archived acquisition times"):
        archive.replay()
    other["actual_processing"] = {"calibration_sha256": {"VV": "a" * 64}}
    with pytest.raises(ValueError, match="Contradictory VV calibration"):
        archive.replay()


@pytest.mark.parametrize("text", ["{", "[]", "null", '"text"'])
def test_unusable_adjacent_record(archive: Archive, text: str) -> None:
    (archive.root / MISSION / "mission.json").write_text(text)
    with pytest.raises(ValueError):
        archive.replay()


def test_repeated_key_cannot_hide_a_contradiction(archive: Archive) -> None:
    text = json.dumps({"acquisition_time": TIME})
    repeated = '{"acquisition_time": "%s", %s' % (LATE, text[1:])
    assert json.loads(repeated) == {"acquisition_time": TIME}
    (archive.root / MISSION / "mission.json").write_text(repeated)
    with pytest.raises(ValueError, match="Repeated key"):
        archive.replay()


def test_adjacent_records_do_not_upgrade_missing_evidence(archive: Archive) -> None:
    for record in archive.records():
        del record["acquisition_time"], record["calibration_sha256"]
    for name in ADJACENT:
        _beside(archive, name, "acquisition_time", TIME)
    verified = archive.verified()
    assert verified["acquisition_time_status"] == "historically_unverifiable"
    assert verified["calibration_status"] == "historically_unverifiable"
    (archive.root / MISSION / "notes.txt").write_text("not a record")
    archive.replay()


# Only the mission's own processing records show what the mission used

OTHER = "66d3167d-240a-459a-8066-75b9d2a458f2"


def _other_run(archive: Archive, **processing: Any) -> Row:
    """Add a run of the same product from another checkout to the watcher record."""
    run: Row = {
        "execution_dir": r"F:\elsewhere\missions\run0",
        "selected_product_id": PRODUCT,
        "processed_product_id": PRODUCT,
        "filtered_ais_sha256": "c" * 64,
        "actual_processing": {
            "sar_product_id": PRODUCT,
            "mission_id": "run0",
            "input_paths": {
                "VV": r"F:\elsewhere\vv.tiff",
                "VH": r"F:\elsewhere\vh.tiff",
            },
            **processing,
        },
    }
    archive.watch["attempts"].insert(0, run)
    return run


def _elsewhere(archive: Archive, place: str, key: str, value: Any) -> None:
    """State ``value`` in a record that is not this mission's own processing."""
    if place == "other run":
        _other_run(archive, **{key: value})
    elif place in {"payload", "watch", "attempt", "inference"}:
        getattr(archive, place)[key] = value
    elif place == "payload processing":
        archive.payload["processing"] = {key: value}
    else:
        _beside(archive, place, f"processing.{key}", value)
        _beside(archive, "summary.json", key, value)


ELSEWHERE = (
    "other run",
    "payload",
    "payload processing",
    "watch",
    "attempt",
    "inference",
    *ADJACENT,
)


@pytest.mark.parametrize("place", ELSEWHERE)
def test_other_records_cannot_establish_the_tables(
    archive: Archive, place: str
) -> None:
    for record in archive.records():
        del record["calibration_sha256"]
    _elsewhere(archive, place, "calibration_sha256", dict(archive.tables))
    verified = archive.verified()
    assert verified["calibration_status"] == "historically_unverifiable"
    assert verified["calibration_verified_bands"] == []
    # They still show that a table on disk is not the one they describe.
    _write(archive, "VH")
    with pytest.raises(ValueError, match="VH calibration SHA-256 mismatch"):
        archive.replay()


@pytest.mark.parametrize("place", ELSEWHERE)
def test_other_records_cannot_complete_partial_evidence(
    archive: Archive, place: str
) -> None:
    for record in archive.records():
        del record["calibration_sha256"]["VH"]
    _elsewhere(archive, place, "calibration_sha256", dict(archive.tables))
    verified = archive.verified()
    assert verified["calibration_status"] == "partially_verified"
    assert verified["calibration_verified_bands"] == ["VV"]


@pytest.mark.parametrize("place", ELSEWHERE)
def test_other_records_cannot_establish_the_time(archive: Archive, place: str) -> None:
    for record in archive.records():
        del record["acquisition_time"]
    _elsewhere(archive, place, "acquisition_time", TIME)
    verified = archive.verified()
    assert verified["acquisition_time_status"] == "historically_unverifiable"
    assert verified["acquisition_time"] is None


@pytest.mark.parametrize("place", range(3))
def test_each_own_processing_record_is_sufficient(archive: Archive, place: int) -> None:
    for number, record in enumerate(archive.records()):
        if number != place:
            del record["calibration_sha256"], record["acquisition_time"]
    verified = archive.verified()
    assert verified["calibration_status"] == "verified"
    assert verified["calibration_verified_bands"] == ["VH", "VV"]
    assert verified["acquisition_time_status"] == "verified"


def test_unverified_tables_stay_unverified_through_a_replay(
    archive: Archive, run: Runner
) -> None:
    for record in archive.records():
        del record["calibration_sha256"]
    _other_run(archive, calibration_sha256=dict(archive.tables))
    # Nothing shows that this mission used tables, so none are demanded.
    verified = run(calibration_sha256=None)["replay_verified_inputs"]
    assert verified["calibration_status"] == "historically_unverifiable"


ANOTHER: Row = {
    "sar_product_id": OTHER,
    "selected_product_id": OTHER,
    "processed_product_id": OTHER,
    "mission_id": "run2",
    "sar_product": "other.SAFE",
    "sar_bands": {"VV": "other.tiff", "VH": "other.tiff"},
    "input_paths": {"VV": "other.tiff", "VH": "other.tiff"},
    "ais_telemetry": "other.csv",
}


@pytest.mark.parametrize(
    "name,path,key",
    [
        ("summary.json", path, key)
        for path in ("processing", "source_run_provenance.dataset")
        for key in ANOTHER
    ]
    + [(name, "processing", "sar_product_id") for name in ADJACENT],
)
def test_nested_record_of_another_product_or_mission(
    archive: Archive, name: str, path: str, key: str
) -> None:
    """Its digests may be right, but they describe something else."""
    tables = {"calibration_sha256": archive.tables}
    _beside(archive, name, path, tables)
    assert archive.verified()["calibration_status"] == "verified"
    _beside(archive, name, path, {**tables, key: ANOTHER[key]})
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()


@pytest.mark.parametrize("place", ["payload", "list"])
def test_nested_record_in_the_manifest_or_a_list(archive: Archive, place: str) -> None:
    wrong = {"sar_product_id": OTHER, "calibration_sha256": archive.tables}
    if place == "payload":
        archive.payload["processing"] = wrong
    else:
        _beside(archive, "summary.json", "runs", [{"processing": wrong}])
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()


@pytest.mark.parametrize("key", [k for k in ANOTHER if k.endswith("product_id")])
@pytest.mark.parametrize("own", [False, True])
def test_watcher_attempt_that_contains_another_product(
    archive: Archive, own: bool, key: str
) -> None:
    attempt = _other_run(archive, calibration_sha256=archive.tables)
    # Another run has its own mission and paths. That contradicts nothing.
    assert archive.verified()["calibration_status"] == "verified"
    if own:
        attempt = archive.attempt
    attempt["provenance"] = {"dataset": {key: OTHER}}
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()
    del attempt["provenance"]
    attempt["actual_processing"][key] = OTHER
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()


@pytest.mark.parametrize("path", ["catalogue", "acquisition.source"])
@pytest.mark.parametrize("key", [k for k in ANOTHER if k.endswith("product_id")])
def test_watcher_record_that_contains_another_product(
    archive: Archive, path: str, key: str
) -> None:
    value: Row = {key: PRODUCT, "calibration_sha256": dict(archive.tables)}
    _set(archive.watch, path, value)
    assert archive.verified()["calibration_status"] == "verified"
    value[key] = OTHER
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()


@pytest.mark.parametrize("key", [k for k in ANOTHER if k != "processed_product_id"])
def test_stage_record_that_lost_a_mission_fact(archive: Archive, key: str) -> None:
    """Each stage repeats the manifest, so a null there is a contradiction."""
    archive.payload["sar_product"] = "scene.SAFE"
    archive.replay()
    folder = archive.root / MISSION
    write_json(folder / "correlation.json", {**archive.payload, key: None})
    with pytest.raises(ValueError, match="Contradictory replay mission, product"):
        archive.replay()


@pytest.mark.parametrize("name", ["summary.json", *ADJACENT])
def test_nested_null_states_nothing(archive: Archive, name: str) -> None:
    """It neither contradicts this mission nor verifies its tables."""
    for record in archive.records():
        del record["calibration_sha256"]
    unknown = {**dict.fromkeys(ANOTHER), "calibration_sha256": archive.tables}
    _beside(archive, name, "processing", unknown)
    archive.payload["processing"] = unknown
    archive.watch["processing"] = unknown
    verified = archive.verified()
    assert verified["calibration_status"] == "historically_unverifiable"


def test_completed_replay_can_be_relocated_again(
    archive: Archive,
    run: Runner,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path_factory: pytest.TempPathFactory,
) -> None:
    """Its records also describe the source mission. That is no contradiction."""

    def directory(name: str) -> Path:
        path = archive.root / "missions" / name
        path.mkdir()
        return path

    monkeypatch.setattr(pipeline, "mission_directory", directory)
    for record in archive.records():
        del record["calibration_sha256"]
    archive.payload["run_provenance"] = {
        "dataset": {
            "sar_product_id": PRODUCT,
            "ais_sha256": archive.attempt["filtered_ais_sha256"],
        }
    }
    inputs = {band: str(raster(archive.root, band)) for band in BANDS}
    first = run(sar_product_id=PRODUCT, input_paths=inputs)
    status = first["replay_verified_inputs"]["calibration_status"]
    assert status == "historically_unverifiable"

    moved = tmp_path_factory.mktemp("moved").resolve() / "checkout"
    shutil.copytree(archive.root, moved)
    manifest = moved / "missions" / first["mission_id"] / "mission.json"
    payload = json.loads(manifest.read_bytes())
    assert payload["source_mission_id"] == "run1"
    again = rebase_inputs(payload, manifest, str(archive.root), moved)
    # This run recorded its own tables, unlike the mission it replayed.
    assert again["replay_verified_inputs"]["calibration_status"] == "verified"
    assert again["sar_bands"] == {b: str(raster(moved, b)) for b in BANDS}


# No stage may restate what an earlier step established


FIXED: dict[str, Any] = {
    "acquisition_time": LATE,
    "catalogue_content_date": {"Start": LATE},
    "mission_id": "execution_other",
    "source_mission_id": "other",
    "sar_product_id": "66d3167d-240a-459a-8066-75b9d2a458f2",
    "sar_bands": {"VV": "other.tiff", "VH": "other.tiff"},
    "ais_telemetry": "other.csv",
    "spatial_bounds": {"ais_coverage": "none"},
    "replay_verified_inputs": {"acquisition_time_status": "verified"},
}
STAGES = ("inference", "correlation", "evaluate", "report")


def _stages(
    monkeypatch: pytest.MonkeyPatch,
    work: Path,
    change: Callable[[str, Row], None],
    first: Row | None = None,
) -> list[str]:
    """Run each stage as a copy of its input with optional changes."""
    calls: list[str] = []

    def stage(args: list[str], **kwargs: Any) -> CompletedProcess[str]:
        name = args[2].split(".")[1]
        calls.append(name)
        current = json.loads(kwargs["input"])
        if name == "ingest":
            current.update(first or {})
        if name == "inference":
            current.setdefault("processing", {"complete": True})
        change(name, current)
        return CompletedProcess(args, 0, json.dumps(current))

    monkeypatch.setattr(pipeline, "mission_directory", lambda _: work)
    monkeypatch.setattr(pipeline.subprocess, "run", stage)
    return calls


@pytest.mark.parametrize("culprit", STAGES)
def test_reviewer_counterexample_stops_at_the_changed_time(
    archive: Archive, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, culprit: str
) -> None:
    """Processing still says 12:00, but the mission itself now says 12:04."""
    payload = archive.replay()
    work = tmp_path / "execution"
    work.mkdir()

    def change(name: str, current: Row) -> None:
        if name == "inference":
            current["processing"] = copy.deepcopy(archive.processing)
        if name == culprit:
            current["acquisition_time"] = LATE

    calls = _stages(monkeypatch, work, change)
    with pytest.raises(ValueError, match="acquisition"):
        pipeline.run_pipeline(payload, env={"TRITONEYE_TRACKING": "off"})
    assert calls == list(STAGES[: STAGES.index(culprit) + 1])
    assert json.loads((work / "failure.json").read_bytes())["status"] == "failed"
    assert not (work / f"{culprit}.json").exists()
    assert not (work / "mission.json").exists()


@pytest.mark.parametrize("fresh", [False, True])
@pytest.mark.parametrize("culprit", STAGES)
@pytest.mark.parametrize("key", FIXED)
def test_no_stage_may_change_a_mission_fact(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    key: str,
    culprit: str,
    fresh: bool,
) -> None:
    """The rule also covers new missions and replays without --rebase-from."""
    ais = tmp_path / "source.csv"
    ais.write_text("mmsi,lon,lat,timestamp\n")
    start: Row = {
        "mission_id": "run1",
        "sar_product_id": PRODUCT,
        "sar_bands": {"VV": "vv.tiff", "VH": "vh.tiff"},
        "ais_telemetry": str(ais),
        "acquisition_time": TIME,
        "catalogue_content_date": {"Start": TIME},
        "spatial_bounds": {"ais_coverage": "partial"},
    }

    def change(name: str, current: Row) -> None:
        # Inference may describe the scene, which is not a change of a fact.
        current["spatial_bounds"]["scene_bbox"] = [0, 0, 1, 1]
        if name == culprit:
            current[key] = FIXED[key]

    calls = _stages(monkeypatch, tmp_path, change, start)
    with pytest.raises(ValueError, match=f"{culprit} changed"):
        pipeline.run_pipeline(
            None if fresh else start, env={"TRITONEYE_TRACKING": "off"}
        )
    assert calls[-1] == culprit
    assert not (tmp_path / "mission.json").exists()


def test_a_missing_time_is_not_filled_in_by_a_stage(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def change(name: str, current: Row) -> None:
        current["acquisition_time"] = TIME

    _stages(monkeypatch, tmp_path, change)
    with pytest.raises(ValueError, match="inference changed acquisition_time"):
        pipeline.run_pipeline({"mission_id": "a"}, env={"TRITONEYE_TRACKING": "off"})


@pytest.mark.parametrize("key", ["processing", "detections_geojson", "evaluation"])
def test_later_stage_cannot_rewrite_an_earlier_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, key: str
) -> None:
    def change(name: str, current: Row) -> None:
        if name == "inference":
            current["detections_geojson"] = "first.geojson"
        if name == "evaluate":
            current["evaluation"] = {"scored": False}
        if name == "report":
            current[key] = {"acquisition_time": LATE}

    _stages(monkeypatch, tmp_path, change)
    with pytest.raises(ValueError, match=f"report changed {key}"):
        pipeline.run_pipeline({"mission_id": "a"}, env={"TRITONEYE_TRACKING": "off"})


@pytest.mark.parametrize("place", ["evaluation", "landmask", "correlation_summary"])
def test_contradictory_time_inside_a_new_output(
    archive: Archive, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, place: str
) -> None:
    payload = archive.replay()
    work = tmp_path / "execution"
    work.mkdir()

    def change(name: str, current: Row) -> None:
        if name == "inference":
            current["processing"] = copy.deepcopy(archive.processing)
        if name == "correlation":
            current[place] = {"scene": {"acquisition_time": LATE}}

    calls = _stages(monkeypatch, work, change)
    with pytest.raises(ValueError, match="acquisition time"):
        pipeline.run_pipeline(payload, env={"TRITONEYE_TRACKING": "off"})
    assert calls == ["inference", "correlation"]


@pytest.mark.parametrize("culprit", STAGES)
def test_ais_snapshot_changed_during_a_replay(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, culprit: str
) -> None:
    ais = tmp_path / "source.csv"
    ais.write_text("mmsi,lon,lat,timestamp\n")

    def change(name: str, current: Row) -> None:
        if name == culprit:
            Path(current["ais_telemetry"]).write_text("mmsi,lon\n")

    calls = _stages(monkeypatch, tmp_path, change)
    with pytest.raises(ValueError, match="AIS snapshot changed"):
        pipeline.run_pipeline(
            {"mission_id": "a", "ais_telemetry": str(ais)},
            env={"TRITONEYE_TRACKING": "off"},
        )
    assert calls[-1] == culprit


@pytest.mark.parametrize(
    "key,value",
    [
        ("mission_id", "run0"),
        ("ais_telemetry", r"E:\TritonEye\missions\run0\ais_filtered.csv"),
        ("input_paths", {"VV": "another.tiff"}),
        ("ais_sha256", "c" * 64),
        ("filtered_ais_sha256", "c" * 64),
    ],
)
def test_matching_attempt_cannot_contradict_its_own_mission(
    archive: Archive, key: str, value: Any
) -> None:
    other = _other_run(archive)
    other["provenance"] = {"dataset": {key: value}}
    assert archive.verified()["calibration_status"] == "verified"
    archive.attempt["provenance"] = {"dataset": {key: value}}
    with pytest.raises(ValueError, match="Contradictory"):
        archive.replay()


def test_stage_cannot_replace_a_boolean_with_a_number(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def change(name: str, current: Row) -> None:
        if name == "evaluate":
            current["evaluation"] = {"scored": False}
        if name == "report":
            current["evaluation"]["scored"] = 0

    _stages(monkeypatch, tmp_path, change)
    with pytest.raises(ValueError, match="report changed evaluation"):
        pipeline.run_pipeline({"mission_id": "a"}, env={"TRITONEYE_TRACKING": "off"})


def test_stage_cannot_change_the_study_area(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from shapely.geometry import box, mapping

    def change(name: str, current: Row) -> None:
        if name == "correlation":
            current["spatial_bounds"]["analysis_region"] = mapping(
                box(-52.3, 47.9, -52.1, 48.1)
            )

    _stages(monkeypatch, tmp_path, change)
    with pytest.raises(ValueError, match="correlation changed analysis_region"):
        pipeline.run_pipeline(
            {"mission_id": "a", "spatial_bounds": {}},
            env={"TRITONEYE_TRACKING": "off"},
        )
