"""The readiness audit must work without private archives or model weights."""

import json
import re
from pathlib import Path
from typing import Any

import pytest

from agents import phase8ga as audit
from agents.artifacts import REPO_ROOT, digest


def test_public_replay(monkeypatch: pytest.MonkeyPatch) -> None:
    receipt = json.loads(audit.RECEIPT.read_bytes())
    read = audit._read

    def public_only(path: Path) -> dict[str, Any]:
        assert path.relative_to(REPO_ROOT).parts[0] in {
            "docs",
            "datasets",
            "reservations",
            "configs",
        }
        assert path.suffix == ".json"
        return read(path)

    monkeypatch.setattr(audit, "_read", public_only)
    result = audit.audit()
    assert set(result) == {"public", "schema"}
    assert result["schema"] == receipt["schema"]
    assert digest(result["public"]) == digest(receipt["public"])
    report = result["public"]
    assert report["benchmark"]["potential_validation_block_sizes"] == [2, 2, 6]
    assert report["benchmark"]["additional_blocks_if_all_qualify"] == 2
    assert report["benchmark"]["measured_blocks"] == 0
    assert report["benchmark"]["validation_water"]["measured"] == 0
    assert report["benchmark"]["blocked_thresholds"] == 9
    assert report["five_collections"]["acquisition_roles"] == {
        "train": 15,
        "validation": 13,
        "test": 1,
    }
    assert report["five_collections"]["products_in_multiple_collections"] == 1
    assert report["five_collections"]["transfer_validation_block_sizes"] == [4, 4]
    assert report["additional_areas"]["register_only"]["accuracy_truth_admitted"] == 0
    windows = report["windows"]
    assert windows["phase5_vv_vh"]["roles"]["test"] == 3
    assert windows["phase5_vv_vh"]["phase6_empty_status_unknown"] == 3
    assert windows["phase7_hh_hv"]["windows"] == 120
    assert windows["phase8a_and_8b_same_collection"]["counts"]["verified_empty"] == 0
    assert report["supporting_evidence"]["ais_subset_slices_shared_with_benchmark"] == 1


def test_private_results_are_aggregate_only() -> None:
    receipt = json.loads(audit.RECEIPT.read_bytes())
    # Pin the published local observations. CI cannot recompute private joins.
    assert digest(receipt["local_metadata"]) == (
        "3dbf97a67c2d44e3c43a37304e04f0032ecd17a91dbd30a0c1cfa09e48c3e0cc"
    )
    text = json.dumps(receipt)
    assert not re.search(
        r"S1[A-D]_|\.SAFE|\.npy|\.tiff?|[A-Za-z]:[/\\]|\bdata/|"
        r"\b[0-9a-f]{8}-[0-9a-f]{4}-|\d{4}-\d\d-\d\dT|"
        r'"(?:geometry|coordinates|bbox_px|mmsi|lat|lon|product_id)"',
        text,
        flags=re.IGNORECASE,
    )


def test_cannot_count_adjacent_crops_as_independent_passes() -> None:
    inputs = audit._inventory()
    e = {Path(k).stem: v for k, v in inputs.items() if k.startswith("docs/evidence/")}
    e["phase7"]["independent_new_passes"] = 1
    with pytest.raises(ValueError, match="Phase 7"):
        audit._windows(e)


@pytest.mark.parametrize("field", ["acquisition_group", "geographic_group"])
def test_split_conflict(field: str) -> None:
    rows = [
        {
            "split": role,
            "product_id": i,
            "collection": "sample",
            "acquisition_group": i,
            "geographic_group": i,
        }
        for i, role in enumerate(("validation", "test"))
    ]
    rows[1][field] = rows[0][field]
    with pytest.raises(ValueError, match="crosses splits"):
        audit._overlap(rows)


def test_intersections_are_not_extra_acquisitions() -> None:
    def area(x: float, group: str, role: str) -> dict[str, Any]:
        ring = [[x, 48], [x + 0.02, 48], [x + 0.02, 48.02], [x, 48.02], [x, 48]]
        return {
            "geometry": {"type": "Polygon", "coordinates": [ring]},
            "split": role,
            "acquisition_group": group,
            "collection": group,
        }

    rows = [
        area(-54, "a", "train"),
        area(-54, "a", "train"),
        area(-54, "b", "train"),
        area(-55, "c", "test"),
    ]
    result = audit._footprints(rows, 1000)
    assert result["overlapping_pairs_same_acquisition"] == 1
    assert result["overlapping_pairs_other_acquisitions"] == 2
    assert result["cross_split_pairs"] == 3
    with pytest.raises(ValueError, match="spatial separation"):
        audit._footprints([*rows, area(-54.001, "d", "test")], 1000)


def test_vessel_box_requires_same_product_and_native_offset() -> None:
    area = {"id": "a", "product_id": "a", "window": [100, 200, 512, 512]}
    label = {
        "roi_id": "a",
        "product_id": "a",
        "bbox_px": [50, 60, 80, 90],
        "class": "vessel",
    }
    boxes = audit._vessel_boxes(
        area,
        [
            label,
            dict(label, product_id="other"),
            dict(label, **{"class": "unresolved"}),
        ],
    )
    assert [b.bounds for b in boxes] == [(150, 260, 180, 290)]
    source = {"id": "b", "product_id": "a", "window": [150, 260, 384, 384]}
    other = {
        "area_id": "b",
        "product_id": "a",
        "bbox_px": [2, 2, 10, 20],
        "interpretation": "provisional_vessel",
    }
    assert boxes[0].covers(audit._vessel_boxes(source, [other])[0])
