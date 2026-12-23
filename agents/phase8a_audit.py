"""Read-only integrity and leak audit of the sealed Phase 8A V7 packs.

For every pack named in the run receipt this checks the file set, the
manifest schema, every manifest SHA-256 entry against the bytes on disk,
the PNG chunk layout and NPY headers, and searches all reviewer-visible
text for acquisition, vessel, voyage, source and date metadata.

Only one kind of value is exempt from the metadata search: a value of the
manifest's ``sha256`` map whose key names a file in the pack and which is
exactly the lowercase SHA-256 of that file's bytes. Year-like digits can
occur by chance inside such digests. Any other hex string, including a
malformed or mismatched digest, is searched like the rest of the text.

Nothing is written. Run with ``python -m agents.phase8a_audit``.
"""

from __future__ import annotations

import copy
import hashlib
import json
import re
import struct
import sys
from pathlib import Path
from typing import Any

import numpy as np

MANIFEST_KEYS = {
    "bands",
    "ids",
    "nodata",
    "preview_range_db",
    "schema",
    "sha256",
    "shape_chw",
    "support_xyxy_half_open",
    "units",
}
_IMAGE = re.compile(r"A\d{2}\.(npy|png)")
_HEX64 = re.compile(r"[0-9a-f]{64}")
_PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
_PNG_CHUNKS = {b"IHDR", b"IDAT", b"IEND"}
_NPY_HEADER = "{'descr': '<f4', 'fortran_order': False, 'shape': (2, 512, 512), }"
# Generic coordinate words are matched as whole words only.
_WORDS = ("lon", "lat", "latitude", "longitude", "mmsi", "imo")
YEARS = tuple(str(y) for y in range(2014, 2028))


def forbidden_terms(entries: list[dict[str, Any]]) -> list[str]:
    """Identifying strings from the sealed roster that a pack must not show."""
    terms = {"S1A", "S1B", "S1C", "S1D", "erddap", "pangaea", "rvdata", "ncei", *YEARS}
    for e in entries:
        c = e["candidate"]
        group = e["acquisition_group"]
        terms.update(
            {
                group,
                group.rsplit("_", 1)[0],
                group.split("_")[1],
                c["product_name"],
                c.get("product_id", ""),
                e["vessel_group"],
                e["voyage"],
                c["midpoint_utc"][:10],
                c["midpoint_utc"][:10].replace("-", ""),
            }
        )
        src = e["source"]
        for key in ("doi", "product_doi", "cruise_doi", "ncei_accession", "r2r_cruise"):
            if src.get(key):
                terms.add(str(src[key]))
    return sorted(t for t in terms if t and len(t) >= 3)


def _search(text: str, terms: list[str]) -> list[str]:
    low = text.lower()
    hits = [t for t in terms if t.lower() in low]
    hits += [w for w in _WORDS if re.search(rf"(?<![a-z0-9]){w}(?![a-z0-9])", low)]
    return hits


def _png_chunks(data: bytes) -> list[bytes]:
    if not data.startswith(_PNG_SIGNATURE):
        raise ValueError("not a PNG")
    chunks, i = [], 8
    while i < len(data):
        if i + 12 > len(data):
            raise ValueError("truncated PNG")
        (n,) = struct.unpack(">I", data[i : i + 4])
        chunks.append(data[i + 4 : i + 8])
        i += 12 + n
    if i != len(data):
        raise ValueError("trailing PNG bytes")
    return chunks


def audit_pack(pack: Path, terms: list[str]) -> tuple[list[str], int]:
    """Return (findings, number of verified manifest SHA-256 entries)."""
    findings: list[str] = []
    names = {f.name for f in pack.iterdir()}
    if any(not (pack / n).is_file() for n in names):
        findings.append("pack contains a directory or special file")
    manifest = json.loads((pack / "manifest.json").read_bytes())
    if set(manifest) != MANIFEST_KEYS:
        findings.append(
            f"unexpected manifest keys {sorted(set(manifest) ^ MANIFEST_KEYS)}"
        )
    ids = manifest.get("ids", [])
    expected = {"manifest.json", "REVIEW.md"} | {
        f"{i}.{ext}" for i in ids for ext in ("npy", "png")
    }
    if ids != [f"A{k:02d}" for k in range(1, len(ids) + 1)] or not ids:
        findings.append("ids are not the anonymous sequence A01..")
    for extra in sorted(names - expected):
        findings.append(f"unexpected file {extra}")
    for missing in sorted(expected - names):
        findings.append(f"missing file {missing}")

    table = manifest.get("sha256")
    verified: set[str] = set()
    if not isinstance(table, dict) or set(table) != expected - {"manifest.json"}:
        findings.append("manifest sha256 map does not list every pack file")
        table = table if isinstance(table, dict) else {}
    for name, value in table.items():
        path = pack / name
        if (
            name in names
            and name != "manifest.json"
            and path.is_file()
            and isinstance(value, str)
            and _HEX64.fullmatch(value)
            and hashlib.sha256(path.read_bytes()).hexdigest() == value
        ):
            verified.add(name)
        else:
            findings.append(f"sha256 entry {name} does not verify")

    redacted = copy.deepcopy(manifest)
    for name in verified:
        redacted["sha256"][name] = "<verified-sha256>"
    text = "\n".join(
        [
            json.dumps(redacted, sort_keys=True),
            (
                (pack / "REVIEW.md").read_text(encoding="utf-8")
                if "REVIEW.md" in names
                else ""
            ),
            *sorted(names),
        ]
    )
    for hit in _search(text, terms):
        findings.append(f"metadata leak {hit!r}")

    for name in sorted(names):
        data = (pack / name).read_bytes()
        if name.endswith(".png"):
            try:
                chunks = _png_chunks(data)
            except ValueError as exc:
                findings.append(f"{name}: {exc}")
                continue
            if (
                set(chunks) - _PNG_CHUNKS
                or chunks[0] != b"IHDR"
                or chunks[-1] != b"IEND"
            ):
                findings.append(f"{name}: unexpected PNG chunks {sorted(set(chunks))}")
        elif name.endswith(".npy"):
            header_len = struct.unpack("<H", data[8:10])[0] if len(data) > 10 else 0
            header = data[10 : 10 + header_len].decode("latin1").strip()
            if not data.startswith(b"\x93NUMPY\x01\x00") or header != _NPY_HEADER:
                findings.append(f"{name}: unexpected NPY header")
                continue
            arr = np.load(pack / name, allow_pickle=False)
            if arr.dtype != np.float32 or arr.shape != (2, 512, 512):
                findings.append(f"{name}: unexpected array")
            elif not np.isfinite(arr).any():
                findings.append(f"{name}: no finite values")
    return findings, len(verified)


def audit_run(root: Path) -> dict[str, Any]:
    study = json.loads((root / "validation" / "current.json").read_bytes())
    run = root / "validation" / study["inventory"]
    receipt = json.loads((run / "receipt.json").read_bytes())
    terms = forbidden_terms(study["entries"])
    packs = sorted((run / "packs").iterdir())
    digests = {
        hashlib.sha256((p / "manifest.json").read_bytes()).hexdigest(): p for p in packs
    }
    findings, report = [], {}
    if sorted(digests) != sorted(receipt["packs"]) or len(packs) != len(
        receipt["packs"]
    ):
        findings.append("pack manifests differ from the receipt")
    total = images = 0
    for digest in receipt["packs"]:
        pack = digests.get(digest)
        if pack is None:
            continue
        found, n = audit_pack(pack, terms)
        ids = json.loads((pack / "manifest.json").read_bytes())["ids"]
        images += len(ids)
        total += n
        report[pack.name] = dict(
            manifest_sha256=digest, sha256_entries_verified=n, findings=found
        )
        findings += [f"{pack.name}: {f}" for f in found]
    if images != receipt["windows"]:
        findings.append("pack image count differs from the receipt")
    return dict(
        packs=report,
        sha256_entries_verified=total,
        images=images,
        terms_checked=len(terms) + len(_WORDS),
        findings=findings,
    )


if __name__ == "__main__":
    from agents.phase8a_sources import ROOT

    result = audit_run(Path(sys.argv[1]) if len(sys.argv) > 1 else ROOT)
    print(json.dumps(result, indent=2))
    sys.exit(1 if result["findings"] else 0)
