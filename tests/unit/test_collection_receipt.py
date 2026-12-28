import json
from pathlib import Path

import pytest

from scripts.collection_receipt import MANIFEST, build_receipt


def _put(path: Path, content: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")


@pytest.fixture
def archive(tmp_path: Path) -> Path:
    polygon = {
        "type": "Polygon",
        "coordinates": [[[0, 0], [0, 0.1], [0.1, 0.1], [0.1, 0], [0, 0]]],
    }
    start = "2026-10-20T09:00:00Z"
    end = "2026-10-20T09:02:00Z"
    plan = {
        "id": "test",
        "collection_start_utc": start,
        "collection_end_utc": end,
        "target_cell": {"grid": [0, 0], "geometry": polygon},
        "planned_native_group": "S1D_005097_009A65",
    }
    _put(tmp_path / MANIFEST, json.dumps({"version": "0.1.0", "passes": [plan]}))
    _put(
        tmp_path / "configs/reservations/targeted_collection_v010.json",
        '{"minimum_speed_knots":1}',
    )
    product = {
        "Name": "S1D_IW_GRDH_1SDH_20261020T090000_20261020T090200_005097_009A62_AAAA",
        "ContentDate": {"Start": start, "End": end},
        "GeoFootprint": polygon,
    }
    _put(
        tmp_path / "data/watch/records/newfoundland_labrador/product.json",
        json.dumps({"catalogue": product}),
    )
    folder = tmp_path / "data/raw/ais_stream"
    _put(
        folder / "coverage_test.jsonl",
        '{"time":"2026-10-20T09:00:30Z","event":"heartbeat","connected":true}\n'
        '{"time":"2026-10-20T09:01:30Z","event":"heartbeat","connected":false}\n',
    )
    _put(
        folder / "ais_stream_2026-10-20.csv",
        "timestamp,lat,lon,mmsi,speed_knots\n"
        f"{start},0.023,0.02,123456789,1\n"
        f"{start},0.023,0.02,123456789,1\n"
        f"{end},0.023,0.02,123456789,102.3\n"
        f"{end},0.123,0.02,223456789,10\n",
    )
    return tmp_path


def test_aggregate_only_and_changed_datatake_held(archive: Path) -> None:
    receipt = build_receipt(archive)
    row = receipt["windows"][0]
    assert row["status"] == "held_datatake_mismatch"
    assert row["cached_candidate_groups"] == ["S1D_005097_009A62"]
    assert row["window_reports"] == 3
    assert row["cell_reports"] == 2
    assert row["cell_distinct_id_count"] == 1
    assert row["cell_moving_reports"] == row["cell_unknown_speed_reports"] == 1
    assert row["connected_heartbeats"] == 1
    assert row["max_heartbeat_gap_seconds_including_edges"] == 90
    assert receipt["training_approved"] is False
    assert receipt["ignore_for_accuracy"] is True
    for private in ("123456789", "223456789", "0.023", "ais_stream", "coverage_test"):
        assert private not in json.dumps(receipt)


def test_group_match_does_not_approve_training(archive: Path) -> None:
    plan = archive / MANIFEST
    plan.write_text(plan.read_text().replace("009A65", "009A62"), encoding="utf-8")
    receipt = build_receipt(archive)
    assert receipt["windows"][0]["status"] == "group_match_only"
    assert receipt["training_approved"] is False


def test_missing_ais_is_never_a_zero(archive: Path) -> None:
    (archive / "data/raw/ais_stream/ais_stream_2026-10-20.csv").unlink()
    with pytest.raises(ValueError, match="AIS window is missing"):
        build_receipt(archive)
