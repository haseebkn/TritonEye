"""Preregister an unseen cohort. Never launch reviews, train or promote a model."""

from __future__ import annotations

import argparse
import hashlib
import json
import secrets
from pathlib import Path
from typing import Any

from agents import hh_hv_blind_pack as pack
from agents import hh_hv_blind_return as blind
from agents import phase5_hh as legacy
from agents import phase8a_audit as audit
from agents import phase8d
from agents import phase8e_cohort as cohort
from agents import phase8e_review as reviews
from agents import phase8e_score as scoring
from agents.artifacts import REPO_ROOT, sha256_file
from agents.phase8e_cohort import direct, read, require
from agents.public_cache import publish_once, read_metadata

Row = dict[str, Any]
EVIDENCE = REPO_ROOT / "docs/evidence"
SEAL = EVIDENCE / "phase8e_preregistration.json"
ROOT = Path("G:/My Drive/TritonEye Dataset/phase8e")
PARENT = "fd484c3964fc2cdd8b603fd64887c4a0b9c870f1bc91c5b5d4aec62587144e04"


def encode(obj: Any) -> bytes:
    return (json.dumps(obj, sort_keys=True, indent=2, allow_nan=False) + "\n").encode()


def sha(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def freeze(create: bool = False) -> str:
    """Bind code, design, discovery audit and the older protocols, before any read."""
    require(phase8d.lock() == PARENT, "Changed Phase 8D parent")
    modules = (
        "phase8e",
        "phase8e_cohort",
        "phase8e_screen",
        "phase8e_encounter",
        "phase8e_review",
        "phase8e_score",
        "phase8e_stress",
        "phase8d_stress",
        "phase8a_audit",
        "phase5_hh",
        "navigation_archive",
        "navigation_measurements",
        "navigation_exposure",
        "navigation_intake",
        "navigation_raster",
        "navigation_window",
        "hh_hv_candidates",
        "phase8d_review",
    )
    paths = [f"agents/{name}.py" for name in modules] + [
        f"docs/evidence/phase8e_{name}.json"
        for name in ("prior", "screen", "encounter")
    ]
    raw = encode(
        dict(
            schema="phase8e.preregistration.v1",
            parent=PARENT,
            sha256_lf={
                k: sha((REPO_ROOT / k).read_bytes().replace(b"\r\n", b"\n"))
                for k in paths
            },
            sampling=cohort.RULES,
            analysis=scoring.RULES,
            review=reviews.RULES,
            reference="Phase 7.5",
            alternative="Phase 8C",
            automatic_promotion=False,
            synthetic="Seeds 12..23, weak, blank, 6/10/15/20 px pairs. Keep separate.",
        )
    )
    if create:
        with SEAL.open("xb") as stream:
            stream.write(raw)
    require(
        read_metadata(SEAL).replace(b"\r\n", b"\n") == raw, "Phase 8E protocol drift"
    )
    return sha(raw)


def discovery() -> Row:
    history = read(EVIDENCE / "phase8e_screen.json")
    lead = read(EVIDENCE / "phase8e_encounter.json")
    return dict(
        schema="phase8e.discovery.v1",
        protocol=freeze(),
        scope="Two public metadata searches only. No images selected.",
        local=history["results"],
        encounter=lead["summary"],
        partner_datasets=lead["partners"]["partner_dataset_counts"],
        admitted_windows=history["windows_admitted"],
        admitted_pairs=lead["admitted_pairs"],
        missing=cohort.balance([])["missing"],
        status="hold_for_independent_evidence",
        reference="7.5",
        labels_admitted=0,
        promoted=False,
    )


def preflight(root: Path) -> tuple[Row, list[Row], Row]:
    protocol = freeze()
    intake = read(root / "intake.json")
    rows, summary = cohort.select(root, intake)
    return intake, rows, dict(protocol=protocol, intake=sha(encode(intake)), **summary)


def _arrange(rows: list[Row], nonce: str) -> list[Row]:
    order = sorted(rows, key=lambda w: sha(encode([nonce, w["group"], w["window"]])))
    return [dict(row, id=f"A{i:02d}") for i, row in enumerate(order, 1)]


def reserve(root: Path, expected: str) -> str:
    """A create-only commitment to selection, context and order before pixel IO."""
    _, rows, summary = preflight(root)
    require(summary["intake"] == expected, "Intake changed since preflight")
    require(
        not summary["missing"], "Incomplete design: " + ", ".join(summary["missing"])
    )
    require(
        not any(
            (root / n).exists()
            for n in ("operator", "pack", "receipt.json", "agreement.json")
        ),
        "Study already in progress",
    )
    nonce = secrets.token_hex(32)
    raw = encode(dict(summary=summary, nonce=nonce, rows=_arrange(rows, nonce)))
    with direct(root / "roster.json").open("xb") as stream:
        stream.write(raw)
    return sha(raw)


def materialize(
    root: Path, expected: str, build: bool = False
) -> tuple[Row, list[Row], Row]:
    """Reconstruct every pixel, source receipt and blind input at verification."""
    path = direct(root / "roster.json")
    roster = read(path)
    require(sha(encode(roster)) == expected == sha256_file(path), "Roster drift")
    intake, rows, summary = preflight(root)
    planned = _arrange(rows, roster["nonce"])
    require(
        not summary["missing"]
        and encode(dict(summary=summary, nonce=roster["nonce"], rows=planned))
        == encode(roster),
        "Selection changed",
    )
    dest = direct(root / "pack")
    receipt_path = direct(root / "receipt.json")
    if build:
        require(
            not (root / "operator").exists() and not receipt_path.exists(),
            "Already staged",
        )
    images, evidence = cohort.native(root, intake, planned)
    require(set(images) == {w["id"] for w in planned}, "Incomplete imagery")
    if build:
        pack.build(images, dest)
    manifest = sha256_file(direct(dest / "manifest.json"))
    hashes = blind._inputs(dest, manifest, root / "unused")
    require(read_metadata(dest / "REVIEW.md") == pack.REVIEW.encode(), "Prompt drift")
    require(
        hashes == {k: evidence[k]["sha256"] for k in images}
        and all(
            read_metadata(dest / (k + ".png")) == pack._preview(image)
            for k, image in images.items()
        ),
        "Imagery drift",
    )
    terms = ["TritonEye", "phase8e", "S1A_", "S1B_", "S1C_", "S1D_", "PANGAEA"]
    findings, n = audit.audit_pack(dest, terms)
    require(not findings and n == 2 * len(images) + 1, "Unexpected blind content")
    receipt = dict(
        protocol=summary["protocol"],
        roster=expected,
        manifest=manifest,
        evidence=evidence,
        windows=len(planned),
        verified_entries=n,
    )
    if build:
        publish_once(receipt_path, encode(receipt))
    require(read_metadata(receipt_path) == encode(receipt), "Source or pack drift")
    return receipt, planned, images


def score(root: Path, expected: str, manifest: str) -> Row:
    """Keep all per-case output private. No result file exists before both audits."""
    receipt, rows, images = materialize(root, expected)
    require(manifest == receipt["manifest"], "Wrong pack")
    decision = direct(root / "operator/acceptance.json")
    approval = sha256_file(decision)
    readers = reviews.verified_reviews(root, root / "pack", manifest)
    require(sha256_file(decision) == approval, "Changed review acceptance")
    cases = [
        dict(w, image=images[w["id"]], reviews=[r[w["id"]] for r in readers])
        for w in rows
    ]
    result = scoring.analyze(cases)
    raw = encode(dict(receipt=sha(encode(receipt)), approval=approval, result=result))
    publish_once(direct(root / "agreement.json"), raw)
    return dict(
        sha256=sha(raw),
        decision=result["comparison"]["decision"],
        protocol=receipt["protocol"],
        reference="7.5",
        windows=len(rows),
        labels_admitted=0,
        promoted=False,
    )


def legacy_check() -> Row:
    """Regression only. Existing exposed development windows never enter 8E."""
    protocol = freeze()
    path, entry, _ = legacy._source("ocean")
    xml = read_metadata(path / "annotation/iw-hh.xml")
    rows = legacy._plan_scene("ocean", path, entry)
    require(len(rows) == 5, "Unexpected development window count")
    for w in rows:
        _, verified = cohort.decode(path, entry["candidate"], w, xml)
        require(
            verified["file_sha256"] == sha256_file(legacy.OUTPUT / w["file"]),
            "Legacy calibration mismatch",
        )
    return dict(protocol=protocol, phase5_arrays_reproduced=len(rows), admitted=0)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    for command in (
        "freeze",
        "verify",
        "discovery",
        "legacy-check",
        "preflight",
        "reserve",
        "build",
        "check",
        "score",
    ):
        p = sub.add_parser(command)
        if command == "reserve":
            p.add_argument("--intake", required=True)
        if command in ("build", "check", "score"):
            p.add_argument("--roster", required=True)
        if command == "score":
            p.add_argument("--manifest", required=True)
    args = parser.parse_args()
    action = args.action
    if action in ("freeze", "verify"):
        print(freeze(action == "freeze"))
        return
    if action == "discovery":
        print(encode(discovery()).decode(), end="")
        return
    if action == "legacy-check":
        print(encode(legacy_check()).decode(), end="")
        return
    require(
        ROOT.is_absolute() and direct(ROOT).is_dir(),
        "Direct Google Drive study root required",
    )
    if action == "preflight":
        print(encode(preflight(ROOT)[2]).decode(), end="")
    elif action == "reserve":
        print(reserve(ROOT, args.intake))
    elif action == "score":
        print(encode(score(ROOT, args.roster, args.manifest)).decode(), end="")
    else:
        receipt, _, _ = materialize(ROOT, args.roster, action == "build")
        print(receipt["manifest"])


if __name__ == "__main__":
    main()
