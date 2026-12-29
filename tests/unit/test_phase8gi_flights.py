"""Synthetic bilingual summary and bulletin tests. No online catalogue needed."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

from agents import phase8gi_flights as f


@pytest.fixture
def result(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(f, "TOTAL", 3)
    monkeypatch.setattr(f, "OFFSETS", range(0, 1))
    rows = [
        dict(_id=i, year="2026", month="2", summary_en=en, summary_fr=fr)
        for i, (en, fr) in enumerate(
            [
                ("police service", "CONDITIONS"),
                ("", "survol des glaces"),
                ("Canadian Ice Service budget", ""),
            ]
        )
    ]
    return dict(
        resource_id=f.RESOURCE,
        filters={"year": "2026"},
        sort="_id asc",
        total=3,
        total_was_estimated=False,
        limit=1000,
        offset=0,
        records=rows,
    )


def test_bilingual_and_redaction(result: dict[str, Any]) -> None:
    raw = json.dumps(dict(success=True, result=result)).encode()
    projected = f.project(raw, 0)
    assert "police" not in json.dumps(projected)
    assert f._summaries([projected]) == dict(
        summaries=3, agency=1, agency_budget=1, ice=2, icebergs=0, ice_and_air=1
    )
    with pytest.raises(ValueError):
        f._summaries([projected, projected])


@pytest.mark.parametrize(
    "change", ["partial", "order", "scope", "estimate", "repeat", "blank"]
)
def test_integrity(result: dict[str, Any], change: str) -> None:
    rows = result["records"]
    if change == "partial":
        rows.pop()
    elif change == "order":
        rows.reverse()
    elif change == "scope":
        rows[0]["year"] = "2025"
    elif change == "estimate":
        result["total_was_estimated"] = True
    elif change == "repeat":
        rows[0]["_id"] = rows[1]["_id"]
    else:
        rows[1]["summary_fr"] = ""
    with pytest.raises(ValueError):
        f.project(json.dumps(dict(success=True, result=result)).encode(), 0)


def test_types_and_changed_file(tmp_path: Path) -> None:
    raw = b'<OPTION Value="IBCN1">IBCN1 - ICEBERG REPORT\n'
    assert f._types(raw)["ibcn_or_ibus_choices"] == 1
    assert f._types(raw)["iceberg_choices"] == 1
    with pytest.raises(ValueError):
        f._types(raw + b"<option malformed>")
    (tmp_path / "counts.json").write_bytes(b"[]")
    (tmp_path / "types.txt").write_bytes(raw)
    with pytest.raises(ValueError):
        f.screen(tmp_path)
