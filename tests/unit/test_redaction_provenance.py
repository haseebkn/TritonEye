"""Digest conventions and redaction checks. Synthetic originals only.

The real originals name vessels and need full Git history, so no test reads
them. `python -m scripts.redaction_provenance` checks them locally.
"""

import copy
import hashlib
import json
import re
from typing import Any

import pytest

from agents.artifacts import REPO_ROOT
from scripts import redaction_provenance as provenance

Row = dict[str, Any]
NAMES = ["316000001", "316000002"]
ORIGINAL: Row = {
    "dataset_version": "synthetic",
    "reviewed_validation_cases": 0,
    "validation_cases": [
        {
            "case_id": "a",
            "candidate_pool": {"count": 2, "scope": "shared", "mmsis": NAMES},
            "assignments": [{"target_id": "t", "geometric_mmsi": NAMES[0]}],
            "uncertainty_edges": [[0, NAMES[1]]],
        },
        {
            "case_id": "b",
            "candidate_pool": {"count": 0, "scope": "shared", "mmsis": []},
            "assignments": [],
            "uncertainty_edges": [],
        },
    ],
}
NOTE: Row = json.loads(provenance.NOTE.read_bytes())


def text(value: Row) -> bytes:
    return (json.dumps(value, indent=2) + "\n").encode()


def ledger_for(original: bytes) -> tuple[Row, Row]:
    public, _ = provenance.redact(json.loads(original))
    digests = provenance.forms(original)
    public.update(
        export_note="synthetic",
        export_scope="aggregate",
        private_source_sha256=digests["crlf_sha256"],
    )
    ledger_digest = provenance.forms(text(public))["lf_sha256"]
    return public, {"ledger_lf_sha256": ledger_digest, "original": digests}


def test_both_digests_are_reproduced_from_either_form() -> None:
    lf = b'{\n  "a": 1\n}\n'
    crlf = b'{\r\n  "a": 1\r\n}\r\n'
    expected = {
        "lf_sha256": hashlib.sha256(lf).hexdigest(),
        "crlf_sha256": hashlib.sha256(crlf).hexdigest(),
    }
    assert expected["lf_sha256"] != expected["crlf_sha256"]
    # A second conversion must not produce a third digest.
    for body in (lf, crlf, crlf.replace(b"\r\n", b"\n")):
        assert provenance.forms(body) == expected


@pytest.mark.parametrize("body", [b"{\r}\n", b"{\r\r\n}\n", b"{}\r"])
def test_ambiguous_line_endings_are_refused(body: bytes) -> None:
    with pytest.raises(ValueError, match="carriage return"):
        provenance.forms(body)


@pytest.mark.parametrize("ending", [b"\n", b"\r\n"])
def test_redacted_ledger_matches_its_original(ending: bytes) -> None:
    original = text(ORIGINAL)
    public, entry = ledger_for(original)
    provenance.check(
        entry,
        text(public).replace(b"\n", ending),
        original.replace(b"\n", ending),
    )
    assert not any(name.encode() in text(public) for name in NAMES)
    counts = [c["candidate_pool"]["count"] for c in public["validation_cases"]]
    assert counts == [2, 0]


def test_substantive_change_in_the_original_is_detected() -> None:
    original = text(ORIGINAL)
    public, entry = ledger_for(original)
    for old, new in ((b"316000001", b"316000003"), (b"  ", b"   ")):
        with pytest.raises(ValueError, match="recorded digests"):
            provenance.check(entry, text(public), original.replace(old, new, 1))


def test_changed_ledger_is_detected() -> None:
    original = text(ORIGINAL)
    public, entry = ledger_for(original)
    with pytest.raises(ValueError, match="ledger changed"):
        provenance.check(entry, text({**public, "extra": 1}), original)


@pytest.mark.parametrize(
    "change,message",
    [
        (lambda p: p.update(private_source_sha256="a" * 64), "another original"),
        (lambda p: p.update(reviewed_validation_cases=1), "more than the identity"),
        (
            lambda p: p["validation_cases"][0]["candidate_pool"].update(count=3),
            "more than the identity",
        ),
        (lambda p: p["validation_cases"].pop(), "more than the identity"),
        (lambda p: p.update(export_note=NAMES[0]), "still names a vessel"),
    ],
)
def test_altered_aggregates_or_identities_are_detected(
    change: Any, message: str
) -> None:
    """Even a note rewritten to match the altered ledger must not pass."""
    original = text(ORIGINAL)
    public, entry = ledger_for(original)
    public = copy.deepcopy(public)
    change(public)
    entry["ledger_lf_sha256"] = provenance.forms(text(public))["lf_sha256"]
    with pytest.raises(ValueError, match=message):
        provenance.check(entry, text(public), original)


def test_original_count_must_match_its_identities() -> None:
    wrong = copy.deepcopy(ORIGINAL)
    wrong["validation_cases"][0]["candidate_pool"]["count"] = 3
    with pytest.raises(ValueError, match="Candidate count"):
        provenance.redact(wrong)


@pytest.mark.parametrize("entry", NOTE["ledgers"], ids=lambda e: e["ledger"][28:39])
def test_published_ledgers_are_unchanged_and_named(entry: Row) -> None:
    body = (REPO_ROOT / entry["ledger"]).read_bytes()
    assert provenance.forms(body)["lf_sha256"] == entry["ledger_lf_sha256"]
    public = json.loads(body)
    assert public["private_source_sha256"] == entry["original"]["crlf_sha256"]
    assert entry["original"]["lf_sha256"] != entry["original"]["crlf_sha256"]
    sizes = [c["candidate_pool"]["count"] for c in public["validation_cases"]]
    assert sorted(sizes) == [0, 0, 0, 0, 26, 26]
    assert public["reviewed_validation_cases"] == 0


def test_note_and_documentation_hold_no_identity() -> None:
    page = (REPO_ROOT / "docs/TARGET_CORRELATION.md").read_text(encoding="utf-8")
    note = provenance.NOTE.read_text(encoding="utf-8")
    for body in (page, note):
        assert not re.search(r"(?<![\w.])\d{9}(?![\w.])", body)
    for entry in NOTE["ledgers"]:
        assert entry["original"]["crlf_sha256"][:16] in page
        assert entry["original"]["lf_sha256"][:16] in page


def test_unavailable_history_is_reported_not_passed(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    class Missing:
        returncode = 128
        stdout = b""

    monkeypatch.setattr("subprocess.run", lambda *a, **k: Missing())
    assert provenance.main() == 2
    assert "unavailable" in capsys.readouterr().out
