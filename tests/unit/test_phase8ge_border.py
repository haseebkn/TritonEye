"""In-memory mock forms and checksums only. No images or real readers."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agents import phase8gb_pack as pack
from agents import phase8gc
from agents import phase8gc_review as review
from agents import phase8ge as study
from agents import phase8ge_border as border
from agents import phase8ge_optical as optical
from agents.artifacts import digest

Row = dict[str, Any]


def _obj(x: int, y: int, label: str = "ice") -> Row:
    return dict(
        object_id=f"mock-{x}-{y}",
        center_xy=[x, y],
        in_support=30 <= x < 482 and 30 <= y < 482,
        classification=label,
        confidence="high",
        evidence="synthetic only",
        alternatives="clutter",
    )


def _forms() -> tuple[bytes, Row, Row]:
    hashes = {
        key + ext: pack._sha((key + ext).encode())
        for key in pack.IDS
        for ext in (".npy", ".png")
    }
    hashes["REVIEW.md"] = pack._sha(pack.REVIEW.encode())
    template = pack._template(hashes)
    hashes["template.json"] = pack._sha(template)
    manifest = pack._json(
        dict(
            schema="independent_sar_packet.v1",
            sha256=hashes,
            bands=["HH", "HV"],
            shape_chw=[2, 512, 512],
            support_xyxy_half_open=[30, 30, 482, 482],
            units="sigma0_db",
            nodata=-60,
            preview_range_db=[-32, 8],
        )
    )
    a, b = json.loads(template), json.loads(template)
    for role, row in zip(review.ROLES, (a, b), strict=True):
        row.update(
            role=role,
            reader_code="mock-" + role,
            qualifications="mock",
            method="mock",
            worked_independently=True,
            blind_to_predictions=True,
            prior_exposure=False,
            manifest_sha256=pack._sha(manifest),
        )
        for w in row["windows"]:
            w.update(
                coverage="full",
                second_pass_complete=True,
                unresolved_in_support=0,
                verified_vessel_free_support=True,
                absence_evidence="mock core only",
            )
    return manifest, a, b


def _inputs(manifest: bytes, a: Row, b: Row) -> Row:
    readings = {row["role"]: pack._json(row) for row in (a, b)}
    commitments = {k: pack._sha(v) for k, v in readings.items()}
    right = {w["id"]: w for w in b["windows"]}
    queue = dict(
        schema="tritoneye.phase8gc.adjudication.v1",
        manifest_sha256=pack._sha(manifest),
        readings=commitments,
        radius_px=10,
        windows=[review._compare(w, right[w["id"]]) for w in a["windows"]],
        labels_admitted=0,
    )
    return dict(
        manifest=manifest,
        packet_sha256=pack._sha(manifest),
        readings=readings,
        reading_sha256=commitments,
        queue=pack._json(queue),
    )


def test_every_native_pixel_belongs_to_one_zone() -> None:
    policy = border.public()
    assert policy["core_pixels"] == 8 * 452**2
    assert policy["border_pixels"] == 8 * (4 * 30 * 452 + 4 * 30**2)
    assert policy["required_area_checks"] == 8 * 9
    assert not policy["absence_transfers_to_border"]
    seen = bytearray(512**2)
    for name, (x0, y0, x1, y1) in policy["zones_xyxy_half_open"].items():
        for y in range(y0, y1):
            for x in range(x0, x1):
                assert border.zone([x, y]) == name
                seen[y * 512 + x] += 1
    assert min(seen) == max(seen) == 1


@pytest.mark.parametrize(
    "bad", [[True, 20], [30.0, 10], [12], [-1, 0], [512, 511], [0, 572]]
)
def test_invalid_native_coordinates(bad: list[int]) -> None:
    with pytest.raises(ValueError, match="native centre"):
        border.zone(bad)


def test_unmodified_return_queue_and_cross_boundary_pairs() -> None:
    manifest, a, b = _forms()
    # A pair exactly at the closed ten-pixel gate must stay together. The
    # second pair changes edge zone without changing original support.
    a["windows"][0]["objects"] = [_obj(29, 30), _obj(481, 511)]
    b["windows"][0]["objects"] = [_obj(39, 30), _obj(482, 511)]
    b["windows"].reverse()
    inputs = _inputs(manifest, a, b)
    before = dict(inputs["readings"])
    result = border.prepare(**inputs)
    assert result == border.prepare(**inputs)
    assert result["protocol_sha256"] == digest(border.public())
    assert result["queue_sha256"] == pack._sha(inputs["queue"])
    assert before == inputs["readings"]
    w = result["windows"][0]
    assert "in_support" in w["flags"]
    assert "zone_disagreement" in w["flags"]
    assert w["cross_zone_pairs"] == [
        dict(pair_index=0, zones=["left", "core"], crosses_original_support=True),
        dict(
            pair_index=1,
            zones=["bottom", "bottom_right"],
            crosses_original_support=False,
        ),
    ]
    assert w["zones_by_object"]["annotator"]["mock-29-30"] == "left"
    assert w["zones_by_object"]["reviewer"]["mock-39-30"] == "core"
    assert "mock core only" not in json.dumps(result)


def test_no_absence_inheritance_or_admission_on_agreement() -> None:
    manifest, a, b = _forms()
    # Both original declarations of a vessel-free core remain valid even
    # if both readers report a vessel in the newly supported border.
    for row in (a, b):
        row["windows"][0]["objects"] = [_obj(0, 0, "vessel")]
        row["windows"][1]["objects"] = [_obj(511, 481, "unresolved")]
    a["windows"][2].update(
        coverage="partial", limitations="gap", verified_vessel_free_support=None
    )
    b["windows"][3]["objects"] = [_obj(511, 511, "vessel")]
    a["windows"][4]["objects"] = [_obj(28, 50), _obj(30, 50)]
    b["windows"][4]["objects"] = [_obj(29, 50)]
    result = border.prepare(**_inputs(manifest, a, b))
    windows = result["windows"]
    assert not windows[0]["flags"]
    assert "uncertain" in windows[1]["flags"]
    assert "incomplete" in windows[2]["flags"]
    assert "unmatched" in windows[3]["flags"]
    assert "competing_matches" in windows[4]["flags"]
    assert len(windows) == 8
    for w in windows:
        assert w["area_checks"].keys() == border.public()["zones_xyxy_half_open"].keys()
        for check in w["area_checks"].values():
            assert check["status"] == "withheld"
            assert (
                check["independent_evidence"] is check["verified_vessel_free"] is None
            )
            assert check["adjudication"] is None
    assert result["labels_admitted"] == result["area_checks_completed"] == 0
    assert result["independently_measured_water_km2"] == 0
    assert result["regional_scoring"] is False


def test_no_comparison_without_independent_commitments(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    manifest, a, b = _forms()
    b["reader_code"] = "MOCK Annotator"
    alias = _inputs(manifest, a, b)
    data = _inputs(*_forms())

    def forbidden(*args: Any) -> None:
        pytest.fail("Comparison attempted before integrity checks")

    monkeypatch.setattr(review, "_compare", forbidden)
    with pytest.raises(ValueError, match="distinct"):
        border.prepare(**alias)
    with pytest.raises(ValueError, match="manifest"):
        border.prepare(**dict(data, manifest=data["manifest"] + b" "))
    with pytest.raises(ValueError, match="commitments"):
        border.prepare(**dict(data, reading_sha256={}))
    data["readings"]["reviewer"] += b" "
    with pytest.raises(ValueError, match="SHA-256"):
        border.prepare(**data)


def test_reject_modified_queue_form_and_support_flag() -> None:
    manifest, a, b = _forms()
    args = _inputs(manifest, a, b)
    with pytest.raises(ValueError, match="queue"):
        border.prepare(**dict(args, queue=args["queue"] + b" "))
    header = json.loads(manifest)
    header["sha256"]["template.json"] = "0" * 64
    with pytest.raises(ValueError, match="form"):
        border.prepare(**_inputs(pack._json(header), a, b))
    a["windows"][0]["objects"] = [dict(_obj(482, 481), in_support=True)]
    with pytest.raises(ValueError, match="support declaration"):
        border.prepare(**_inputs(manifest, a, b))


def test_future_coordinator_keeps_packet_and_queue_immutable(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    manifest, a, b = _forms()
    packet = tmp_path / "packet"
    packet.mkdir()
    (packet / "manifest.json").write_bytes(manifest)
    header = json.loads(manifest)
    (packet / "template.json").write_bytes(pack._template(header["sha256"]))
    (packet / "REVIEW.md").write_bytes(pack.REVIEW.encode())
    for key in pack.IDS:
        for ext in (".npy", ".png"):
            (packet / (key + ext)).write_bytes((key + ext).encode())
    returns = tmp_path / "returns"
    returns.mkdir()
    args = _inputs(manifest, a, b)
    for role in review.ROLES:
        (returns / (role + ".json")).write_bytes(args["readings"][role])
        (returns / (role + ".sha256")).write_bytes(
            args["reading_sha256"][role].encode()
        )
    (returns / review.QUEUE).write_bytes(args["queue"])
    monkeypatch.setattr(phase8gc, "PACKET", packet)
    monkeypatch.setattr(phase8gc, "ROOT", tmp_path)
    monkeypatch.setattr(optical, "ROOT", tmp_path / "coordinator")
    monkeypatch.setattr(study, "_handoff", lambda: pack._sha(manifest))
    originals = {p: p.read_bytes() for d in (returns, packet) for p in d.iterdir()}
    study.worklist()
    study.worklist()
    worklist = optical.ROOT / "border_worklist.json"
    assert json.loads(worklist.read_bytes())["area_checks_completed"] == 0
    assert originals == {
        p: p.read_bytes() for d in (returns, packet) for p in d.iterdir()
    }
    worklist.write_bytes(b"changed")
    with pytest.raises(ValueError, match="Conflicting"):
        study.worklist()
