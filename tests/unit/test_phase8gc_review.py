"""Only synthetic anonymous grids and mock readings. No project archives."""

import json
import sys
from pathlib import Path
from typing import Any

import numpy as np
import pytest

from agents import phase8gb_pack as pack
from agents import phase8gc_review as review
from agents.hh_hv_blind_pack import SHAPE

Row = dict[str, Any]


@pytest.fixture(scope="module")
def packet(tmp_path_factory: pytest.TempPathFactory) -> Path:
    root = tmp_path_factory.mktemp("packet")
    grids = {str(i): np.full(SHAPE, i - 20, dtype="<f4") for i in range(8)}
    pack.package(grids, root, create=True)
    return root / "review"


def _form(packet: Path, role: str) -> Row:
    row: Row = json.loads((packet / "template.json").read_bytes())
    row.update(
        role=role,
        reader_code="mock-" + role,
        qualifications="synthetic only",
        method="mock",
        worked_independently=True,
        blind_to_predictions=True,
        prior_exposure=False,
        manifest_sha256=pack._sha((packet / "manifest.json").read_bytes()),
    )
    for w in row["windows"]:
        w.update(
            coverage="full",
            second_pass_complete=True,
            unresolved_in_support=0,
            verified_vessel_free_support=True,
            absence_evidence="synthetic only",
        )
    return row


def _obj(x: int, label: str = "vessel") -> Row:
    return dict(
        object_id="target" + str(x),
        center_xy=[x, 481],
        in_support=30 <= x < 482,
        classification=label,
        confidence="high",
        evidence="Synthetic HH and HV at -12 dB",
        alternatives="clutter",
    )


def _receive(packet: Path, folder: Path, row: Row) -> None:
    path = folder.parent / (row["role"] + "-mock.json")
    data = pack._json(row)
    path.write_bytes(data)
    review.receive(
        packet,
        folder,
        row["role"],
        path,
        pack._sha(data),
        packet_sha256=row["manifest_sha256"],
    )


def test_pending_does_not_compare_or_write(
    packet: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def forbidden(*args: Any) -> None:
        pytest.fail("Do not compare uncommitted readings")

    monkeypatch.setattr(review, "_compare", forbidden)
    folder = tmp_path / "returns"
    assert review.assess(packet, folder)["readings_bound"] == 0
    assert not folder.exists()
    _receive(packet, folder, _form(packet, "reviewer"))
    assert review.assess(packet, folder, prepare=True)["readings_bound"] == 1
    _receive(packet, folder, _form(packet, "annotator"))
    assert review.assess(packet, folder)["status"] == "both_bound"
    assert not (folder / review.QUEUE).exists()


def test_cli_and_private_adjudication(
    packet: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    folder = tmp_path / "returns"
    a, b = (_form(packet, role) for role in review.ROLES)
    options = [
        "--packet",
        str(packet),
        "--returns",
        str(folder),
        "--packet-sha256",
        a["manifest_sha256"],
    ]
    a["windows"][0].update(
        objects=[_obj(30), _obj(31)], verified_vessel_free_support=False
    )
    b["windows"][0].update(objects=[_obj(40, "ice"), _obj(100, "ice")])
    a["windows"][1].update(
        objects=[_obj(481, "unresolved")],
        unresolved_in_support=1,
        verified_vessel_free_support=None,
    )
    b["windows"][2].update(
        coverage="partial",
        limitations="gaps",
        second_pass_complete=False,
        verified_vessel_free_support=None,
    )
    a["windows"][3]["objects"] = [_obj(482)]
    b["windows"][3].update(objects=[_obj(472)], verified_vessel_free_support=False)
    b["windows"].reverse()
    for row in (a, b):
        path = tmp_path / (row["role"] + "-mock.json")
        data = pack._json(row)
        path.write_bytes(data)
        monkeypatch.setattr(
            sys,
            "argv",
            ["review", "receive", row["role"], str(path), pack._sha(data), *options],
        )
        review.main()
        assert "windows_flagged" not in capsys.readouterr().out
    monkeypatch.setattr(sys, "argv", ["review", "prepare", *options])
    review.main()
    output = capsys.readouterr().out
    assert all(s not in output for s in ("mock", "A01", "target", "ice", "sha256"))
    result = json.loads(output)
    assert result == review.assess(packet, folder)
    assert result["windows_flagged"] == 4
    assert result["labels_admitted"] == result["adjudicated_windows"] == 0
    assert not result["regional_scoring"]
    queue = folder / review.QUEUE
    windows = json.loads(queue.read_bytes())["windows"]
    assert len(windows) == 8 and all(w["adjudication"] is None for w in windows)
    assert windows[0]["pairs"] == [["target31", "target40"]]
    assert windows[0]["annotator_only"] == ["target30"]
    assert windows[0]["reviewer_only"] == ["target100"]
    assert {"competing_matches", "classification", "unmatched"} <= set(
        windows[0]["flags"]
    )
    assert "uncertain" in windows[1]["flags"]
    assert "incomplete" in windows[2]["flags"]
    assert "in_support" in windows[3]["flags"]
    queue.write_bytes(b"{}")
    with pytest.raises(ValueError, match="queue"):
        review.assess(packet, folder, prepare=True)


def test_independence_and_digest_guards(packet: Path, tmp_path: Path) -> None:
    folder = tmp_path / "returns"
    a, b = (_form(packet, role) for role in review.ROLES)
    path = tmp_path / "sample.json"
    path.write_bytes(pack._json(a))
    with pytest.raises(ValueError, match="SHA-256"):
        review.receive(
            packet,
            folder,
            "annotator",
            path,
            "0" * 64,
            packet_sha256=a["manifest_sha256"],
        )
    with pytest.raises(ValueError, match="packet digest"):
        review.assess(packet, folder, packet_sha256="0" * 64)
    with pytest.raises(ValueError, match="separate"):
        review.assess(packet, packet / "returns")
    assert not folder.exists()
    _receive(packet, folder, a)
    with pytest.raises(ValueError, match="already"):
        _receive(packet, folder, a)
    b["reader_code"] = "MOCK Annotator"
    with pytest.raises(ValueError, match="distinct"):
        _receive(packet, folder, b)
    assert not (folder / "reviewer.json").exists()
    (folder / "annotator.json").write_bytes(pack._json(a) + b"\n")
    with pytest.raises(ValueError, match="SHA-256"):
        review.assess(packet, folder)


def test_bad_forms_fail_closed(packet: Path) -> None:
    row = _form(packet, "annotator")
    form = json.loads((packet / "template.json").read_bytes())

    def reject(data: bytes) -> None:
        with pytest.raises(ValueError):
            review._reading(
                data, pack._sha(data), "annotator", row["manifest_sha256"], form
            )

    reject(b'{"role":"annotator",' + pack._json(row)[1:])
    for field, value in [
        ("blind_to_predictions", 1),
        ("worked_independently", False),
        ("prior_exposure", None),
        ("method", " "),
        ("qualifications", ""),
        ("manifest_sha256", "wrong"),
        ("role", "reviewer"),
        ("windows", row["windows"][:-1]),
        ("windows", row["windows"][:1] * 8),
        ("labels_admitted", True),
    ]:
        reject(pack._json({**row, field: value}))
    w = row["windows"][0]
    invalid: list[Row] = [
        dict(objects=[_obj(-1)]),
        dict(objects=[dict(_obj(481), center_xy=[True, 481])]),
        dict(objects=[dict(_obj(482), in_support=True)]),
        dict(objects=[_obj(30)]),
        dict(objects=[_obj(200, "ice"), _obj(200, "ice")]),
        dict(objects=[dict(_obj(31, "ice"), confidence="medium")]),
        dict(objects=[_obj(80, "unresolved")], unresolved_in_support=1),
        dict(verified_vessel_free_support=False),
        dict(verified_vessel_free_support=1),
        dict(coverage="partial", limitations="some gaps"),
        dict(second_pass_complete=False, limitations="no recheck"),
        dict(source_sha256="bad"),
        dict(absence_evidence=""),
        dict(unresolved_in_support=False),
    ]
    for fields in invalid:
        reject(pack._json(dict(row, windows=[{**w, **fields}, *row["windows"][1:]])))
