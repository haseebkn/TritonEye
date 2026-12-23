"""Keep the first attempt and require independent acceptance before V8 scoring."""

import argparse
import secrets
from collections import Counter
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np

from agents import phase8d as d
from agents import phase8d_sources as ds
from agents import v7_review

launcher = v7_review

Row = dict[str, Any]

NAME = "V8-01"
MANIFEST = "f4cee9f3395e581ff84d84504f7b6d6436d0e10656e38f643742ab835f117bcf"
ROSTER = "b52e6ecf2d6f8dba46919c8451ff6c860d5c035b15f0af735d8f70e2822f01d0"


def verify(root: Path) -> Row:
    source = root / NAME
    seal = d.lock()
    receipt = d.b.read(root / "receipt.json")
    d.b.require(
        receipt == dict(protocol=seal, manifest=MANIFEST, roster=ROSTER, entries=81),
        "Receipt drift",
    )
    d.b.require(launcher.sha256_file(root / "roster.json") == ROSTER, "Roster drift")
    launcher.pack_files(source, MANIFEST)
    return receipt  # type: ignore[no-any-return]


def launch(root: Path) -> str:
    verify(root)
    source = root / NAME
    log = launcher.direct(root / "operator" / NAME)
    d.b.require(not log.exists(), "An attempt already exists")
    launcher.check_cli()
    session = str(uuid4())
    dest = launcher.direct(root.parent.parent / ("Radar-" + secrets.token_hex(12)))
    log.mkdir(parents=True, exist_ok=False)
    launcher.record(
        log / "start.json", dict(session=session, copy=dest.name, manifest=MANIFEST)
    )
    launcher.stage(source, dest, MANIFEST)
    try:
        code = launcher.launch(dest, log, MANIFEST, session)
        launcher.record(log / "exit.json", dict(exit_code=code))
        d.b.require(code == 0, "Review stopped. Preserve first attempt.")
        return launcher.validate(source, dest, MANIFEST, log, session)
    finally:
        launcher.pack_files(source, MANIFEST)


def handoff(root: Path) -> Row:
    receipt = verify(root)
    logs = root / "operator"
    log = logs / NAME
    d.b.require(d.b.read(log / "exit.json") == dict(exit_code=0), "Incomplete review")
    pin = launcher.preserved(NAME, root / NAME, MANIFEST, logs, root)
    return dict(
        **receipt,
        review=pin,
        transcript=launcher.sha256_file(log / "session.jsonl"),
        session=d.b.read(log / "start.json")["session"],
    )


def require_acceptance(record: Row, expected: Row) -> None:
    d.b.require(
        record.get("accepted") is True
        and record.get("handoff") == expected
        and isinstance(record.get("decision"), str)
        and record["decision"].strip(),
        "Explicit audit decision for this handoff required",
    )


def accept(root: Path, review: str, transcript: str, decision: str) -> Row:
    expected = handoff(root)
    d.b.require(
        review == expected["review"] and transcript == expected["transcript"],
        "Approval does not match audited attempt",
    )
    record = dict(accepted=True, handoff=expected, decision=decision)
    require_acceptance(record, expected)
    launcher.record(root / "operator" / "acceptance.json", record)
    return record


def score(root: Path) -> Counter[str]:
    expected = handoff(root)
    path = root / "operator" / "acceptance.json"
    decision = d.b.read(path)
    require_acceptance(decision, expected)
    start = d.b.read(root / "operator" / NAME / "start.json")
    reviews = d.b.blind.load_review(root.parent.parent / start["copy"], MANIFEST)
    roster = d.b.read(root / "roster.json")["rows"]
    totals: Counter[str] = Counter()
    windows = []
    for i, row in enumerate(roster, 1):
        key = f"A{i:02}"
        image = np.load(root / NAME / (key + ".npy"), allow_pickle=False)
        result = d.compare(image, reviews[key], row["target"])
        windows.append(dict(window=key, group=row["group"], **result))
        totals.update(result["counts"])
    d.b.require(
        len(windows) == 40 and handoff(root) == expected and decision == d.b.read(path),
        "Drift during scoring",
    )
    ds.src.save(
        root / "agreement.json",
        dict(
            handoff=expected,
            acceptance=d.b.digest(decision),
            windows=windows,
            counts=totals,
            decision="descriptive_only_retain_7.5",
            documented_pairs=0,
            labels_admitted=0,
        ),
    )
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    actions = {f.__name__: f for f in (verify, launch, handoff, score)}
    parser.add_argument("action", choices=[*actions, "accept"])
    parser.add_argument("--review")
    parser.add_argument("--transcript")
    parser.add_argument("--decision")
    args = parser.parse_args()
    if args.action == "accept":
        print(accept(ds.storage(), args.review, args.transcript, args.decision))
    else:
        print(actions[args.action](ds.storage()))
