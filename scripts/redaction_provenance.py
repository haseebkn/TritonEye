"""Tie each redacted association ledger to its original without showing it.

The originals stay in earlier Git history and name vessels. This check reads
them locally, prints digests only and writes nothing. It needs full history, so
a shallow checkout reports the originals as unavailable.

Run python -m scripts.redaction_provenance
"""

import copy
import hashlib
import json
import subprocess
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
NOTE = ROOT / "docs/evidence/association_redaction_provenance.json"
# Redaction removed these fields and added the three below. Nothing else changed.
ADDED = ("export_note", "export_scope", "private_source_sha256")


def forms(body: bytes) -> dict[str, str]:
    """Hash both line-ending forms of one text, whichever form was supplied."""
    lf = body.replace(b"\r\n", b"\n")
    if b"\r" in lf:
        raise ValueError("Unexpected carriage return in a JSON ledger")
    return {
        "lf_sha256": hashlib.sha256(lf).hexdigest(),
        "crlf_sha256": hashlib.sha256(lf.replace(b"\n", b"\r\n")).hexdigest(),
    }


def redact(original: dict[str, Any]) -> tuple[dict[str, Any], set[str]]:
    """Drop the identity fields. Also return the identities that were dropped."""
    result = copy.deepcopy(original)
    identities: set[str] = set()
    for case in result["validation_cases"]:
        pool = case["candidate_pool"]
        names = pool.pop("mmsis")
        if len(set(names)) != pool["count"]:
            raise ValueError("Candidate count differs from the original identities")
        identities.update(str(name) for name in names)
        del case["assignments"], case["uncertainty_edges"]
    return result, identities


def check(entry: dict[str, Any], ledger: bytes, original: bytes) -> None:
    """Fail unless the ledger is exactly this original minus its identities."""
    if forms(ledger)["lf_sha256"] != entry["ledger_lf_sha256"]:
        raise ValueError("Redacted ledger changed")
    if forms(original) != entry["original"]:
        raise ValueError("Original content differs from the recorded digests")
    public = json.loads(ledger)
    if public["private_source_sha256"] != entry["original"]["crlf_sha256"]:
        raise ValueError("Ledger names another original")
    expected, identities = redact(json.loads(original))
    if expected != {k: v for k, v in public.items() if k not in ADDED}:
        raise ValueError("Redaction changed more than the identity fields")
    if any(name.encode() in ledger for name in identities):
        raise ValueError("Redacted ledger still names a vessel")


def main() -> int:
    note = json.loads(NOTE.read_bytes())
    for entry in note["ledgers"]:
        found = subprocess.run(
            ["git", "cat-file", "blob", entry["original_git_blob"]],
            cwd=ROOT,
            capture_output=True,
            check=False,
        )
        if found.returncode:
            print(f"{entry['ledger']}: original unavailable in this checkout")
            return 2
        check(entry, (ROOT / entry["ledger"]).read_bytes(), found.stdout)
        print(f"{entry['ledger']}: verified {entry['original']['crlf_sha256']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
