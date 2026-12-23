"""Offline checks on the published V8 result. No Drive, imagery or transcript access."""

import json
import math
import re
from collections.abc import Iterable
from pathlib import Path
from typing import Any

import pytest

from agents import phase8d_report as r

Row = dict[str, Any]


@pytest.fixture(scope="module")
def public() -> Row:
    return json.loads(r.PUBLIC.read_text(encoding="utf-8"))  # type: ignore[no-any-return]


def test_public_result_discloses_no_private_details() -> None:
    text = r.PUBLIC.read_text(encoding="utf-8")
    assert not re.search(r"\bA\d\d-\d\d\b|@|center_|lon|lat\b|Radar-|Temp-", text)
    assert not re.search(r"(?i)[a-z]:[\\/]|https?:|amundsen|\d{4}-\d\d-\d\d", text)
    # Window names appear only as the two published half ranges and exceptions.
    assert set(re.findall(r"\bA\d\d\b", text)) == {"A01", "A20", "A21", "A40"}


def test_public_result_pins_the_accepted_attempt(public: Row) -> None:
    pins = public["integrity"]
    assert pins["protocol"] == r.d.b.sha(r.d.LOCK.read_bytes().replace(b"\r\n", b"\n"))
    assert pins["manifest"] == r.review.MANIFEST and pins["roster"] == r.review.ROSTER
    assert pins["phase8c"] == r.d.GUARD and pins["phase8b_protocol"] == r.d.c.SEAL
    assert pins["review"].startswith("ceb638cb")
    assert pins["transcript"].startswith("7ecb35d7")
    assert public["isolation"]["accepted_before_scoring"] is True
    assert len(public["isolation"]["exceptions"]) == 6


def test_no_truth_claims_or_promotion(public: Row) -> None:
    assert public["decision"] == "descriptive_only_retain_7.5"
    assert public["phase_8c_status"] == "experimental"
    assert public["labels_admitted"] == public["verified_negatives"] == 0
    assert public["precision"] is None and public["recall"] is None


def add(parts: Iterable[Any], *path: str) -> int:
    total = 0
    for part in parts:
        for key in path:
            part = part[key]
        total += part
    return total


def test_strata_partition_the_total(public: Row) -> None:
    total = public["preregistered"]["total"]
    extra = public["exploratory"]
    partitions = (
        list(public["preregistered"]["by_acquisition"].values()),
        [extra["by_stratum"][k] for k in ("track", "unverified_control")],
        [extra["halves"][k + "/all"]["agreement"] for k in ("A01-A20", "A21-A40")],
        [v["agreement"] for k, v in extra["halves"].items() if not k.endswith("/all")],
    )
    assert total["windows"] == 40
    for parts in partitions:
        assert add(parts, "windows") == 40
        assert add(parts, "promoted_in_8c") == total["promoted_in_8c"]
        for name in r.NAMES.values():
            assert add(parts, "queue", name) == total["queue"][name]
            for label, count in total["matched"][name].items():
                assert add(parts, "matched", name, label) == count


def test_equal_budgets_and_reported_outcomes(public: Row) -> None:
    total = public["preregistered"]["total"]
    assert total["queue"]["phase_7_5"] == total["queue"]["phase_8c"]
    for name in r.NAMES.values():
        assert total["queue"][name] + total["deferred"][name] == 4046
        assert total["matched"][name] == total["reviewed"]
    assert total["primary_gains"] == total["primary_losses"] == 0
    assert total["assigned_to_changed_peak"] == total["close_pairs"] == 0


def test_gate_fraction() -> None:
    assert r.gate_fraction([]) == 0
    disc = sum(math.hypot(x, y) <= 10 for x in range(-10, 11) for y in range(-10, 11))
    one = r.gate_fraction([(200, 200)])
    assert one == pytest.approx(disc / 452**2)
    assert r.gate_fraction([(200, 200), (200, 200)]) == one
    assert r.gate_fraction([(30, 30)]) < one


def call(key: str, code: str, text: Any) -> list[Row]:
    use = dict(type="tool_use", id=key, name="Bash", input=dict(command=code))
    result = dict(type="tool_result", tool_use_id=key, content=text)
    return [dict(message=dict(content=[part])) for part in (use, result)]


def test_cfar_trace_separates_the_extra_step() -> None:
    events = [
        dict(type="system", message="Permission denied"),
        *call("a", "def cfar: 'pk=('", "A01 n\n  pk=(50,50)\n  pk=(90,90)"),
        *call("b", "'pk=('", [dict(type="text", text="A01 n\n pk=(52,50)\nA21 n")]),
        *call("c", "unrelated", "A01 n\n pk=(300,300)"),
    ]
    found = r.listed(events)
    assert found == dict(cfar={"A01": [(50, 50), (90, 90)]}, later={"A01": [(52, 50)]})
    centers = ([51, 50], [90, 91], [300, 300])
    items = [dict(window="A01", all_objects=[dict(center_xy=list(c)) for c in centers])]
    assert r.cfar_trace(items, found) == dict(
        both=1, extra_step_only=1, shared_steps_only=0, neither=1
    )


def test_publish_refuses_drift(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    log = tmp_path / "operator" / r.review.NAME
    log.mkdir(parents=True)
    (log / "session.jsonl").write_text("")
    for path in (
        tmp_path / "operator" / "acceptance.json",
        tmp_path / "agreement.json",
    ):
        path.write_text("{}")
    row = dict(
        window="A01",
        group=r.d.GROUPS[0],
        counts=r.Counter(baseline=2, windows=1),
        strata=["track"],
        all_objects=[],
        gate_fraction=dict.fromkeys(r.MODES, 0.0),
    )
    items = [dict(row, group=r.d.GROUPS[i % 2]) for i in range(40)]
    pins = dict.fromkeys(
        ("protocol", "manifest", "roster", "review", "transcript"), "x"
    )
    monkeypatch.setattr(r, "recompute", lambda root: (items, pins, dict(accepted=True)))
    monkeypatch.setattr(r, "PUBLIC", tmp_path / "public.json")
    assert r.publish(tmp_path) == "created"
    assert r.publish(tmp_path) == "reproduced"
    r.PUBLIC.write_text("{}")
    with pytest.raises(ValueError, match="drift"):
        r.publish(tmp_path)
