"""Offline publication checks that do not depend on private AIS or GIS tools."""

import json
import re

from agents.artifacts import REPO_ROOT


def test_historical_public_ledgers_do_not_disclose_identities() -> None:
    evidence = REPO_ROOT / "docs" / "evidence"
    for release in ("shared_pool", "validated"):
        path = evidence / f"association_{release}_20261006.json"
        text = path.read_text(encoding="utf-8")
        assert not re.search(r"(?<![\w.])\d{9}(?![\w.])", text)
        report = json.loads(text)
        assert report["export_scope"] == "aggregate"
        assert report["reviewed_validation_cases"] == 0
        counts = []
        for row in report["validation_cases"]:
            assert "mmsis" not in row["candidate_pool"]
            assert "assignments" not in row and "uncertainty_edges" not in row
            counts.append(row["candidate_pool"]["count"])
        assert sorted(counts) == [0, 0, 0, 0, 26, 26]
