"""Stage two offline reviews and require an operator decision on both returns.

The operator provisions and inspects the OS boundaries. The portable reader
neither launches services nor attests to its own isolation. See PHASE8E_REVIEW.md.
"""

from __future__ import annotations

import argparse
import hashlib
import inspect
import io
import json
import re
import secrets
from pathlib import Path
from typing import Any

import numpy as np

from agents import hh_hv_blind_pack as pack_format
from agents import hh_hv_blind_return as blind
from agents.public_cache import read_metadata

Row = dict[str, Any]
MAX_REPLY = 24 * 1024
MAX_EVENT = 36 * 1024
INSTRUCTIONS = (
    "This addendum fixes the method and replaces the file-handling steps "
    "above. The reader verifies the inputs and writes the final return. "
    "Use only the supplied material. Inspect both complete panels twice. "
    "On pass two reconsider ambiguous and closely spaced objects. Both passes "
    "use the same full-band statistics in hundredths of dB, excluding nodata. "
    "Read local dB values on the native array as needed. Use only the "
    "supplied numerical method. No other tools or context. "
    "Return one JSON object per view with coverage, limitations and objects "
    "as in REVIEW.md. Keep each reply under 24 KiB, use unique JSON keys, "
    "and avoid heavy escaping. Report any incomplete coverage. If exposed to personal "
    "information or outside context, stop immediately. The reader creates "
    "review.json once after all second-pass responses."
)
RULES: Row = {
    "reviewers": 2,
    "isolation": "Distinct offline OS sandboxes or accounts, operator verified",
    "passes": 2,
    "max_reply_bytes": MAX_REPLY,
    "max_session_event_bytes": MAX_EVENT,
    "procedure": INSTRUCTIONS,
    "both_bands_each_pass": ["valid_count", "min", "median", "p99", "max"],
    "decision": "Two complete first returns and a separate manual audit required",
}


# Only these portable functions and neutral constants go to the review station.
def _require(ok: object, message: str) -> None:
    if not ok:
        raise ValueError(message)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _encode(data: Any) -> bytes:
    return json.dumps(data, sort_keys=True, allow_nan=False).encode() + b"\n"


def _reply(raw: str) -> Row:
    def unique(items: list[tuple[str, Any]]) -> Row:
        row = dict(items)
        _require(len(row) == len(items), "Duplicate JSON field")
        return row

    _require(len(raw.encode()) <= MAX_REPLY, "Reply exceeds 24 KiB")
    row = json.loads(raw, object_pairs_hook=unique)
    if not isinstance(row, dict) or not row.get("coverage"):
        raise ValueError("Enter a JSON object with coverage")
    # Account for non-ASCII and nested JSON escaping in the return and log.
    _require(
        len(_encode(row)) <= MAX_REPLY and len(_encode(raw)) <= 32 * 1024,
        "Reply too large after JSON escaping",
    )
    return row


def _view(folder: Path, key: str, number: int, hashes: Row) -> tuple[Row, bytes, bytes]:
    # Reopen both sources for every view, including the complete second pass.
    png = (folder / (key + ".png")).read_bytes()
    data = (folder / (key + ".npy")).read_bytes()
    for suffix, body in ((".png", png), (".npy", data)):
        _require(_sha(body) == hashes[key + suffix], "Changed input")
    values = np.load(io.BytesIO(data), allow_pickle=False)
    _require(
        values.shape == (2, 512, 512)
        and values.dtype == np.dtype("<f4")
        and np.isfinite(values).all(),
        "Invalid bands",
    )
    statistics = {}
    for band, name in zip(values, ("HH", "HV"), strict=True):
        samples = np.sort(band[band != -60])
        _require(samples.size, "Missing band")
        last = len(samples) - 1
        statistics[name] = {
            "valid_count": len(samples),
            "centidB": {
                label: round(float(samples[(last * pct + 50) // 100]) * 100)
                for label, pct in (
                    ("min", 0),
                    ("median", 50),
                    ("p99", 99),
                    ("max", 100),
                )
            },
        }
    return (
        dict(
            id=key,
            pass_number=number,
            source_sha256=_sha(data),
            png_sha256=_sha(png),
            statistics=statistics,
        ),
        png,
        data,
    )


def _human(context: str) -> Any:
    import tkinter as tk
    from tkinter import messagebox

    app = tk.Tk()
    app.title("Radar review")

    def instructions() -> None:
        dialog = tk.Toplevel(app)
        dialog.title("Review instructions")
        body = tk.Text(dialog, width=88, height=27, wrap="word")
        body.insert("1.0", context)
        body.configure(state="disabled")
        body.pack()
        tk.Button(dialog, text="Close", command=dialog.destroy).pack()
        app.wait_window(dialog)

    instructions()
    label = tk.Label(app, wraplength=1000)
    label.pack()
    image = tk.Label(app, borderwidth=0, highlightthickness=0)
    image.pack()
    status = tk.Label(app, text="Move pointer over either panel for native dB.")
    status.pack()
    text = tk.Text(app, width=120, height=6)
    text.pack()
    done = tk.BooleanVar(app)
    app.protocol("WM_DELETE_WINDOW", app.destroy)
    tk.Button(app, text="Instructions", command=instructions).pack(side="left")
    tk.Button(app, text="Record view", command=lambda: done.set(True)).pack(
        side="right"
    )

    def read(view: Row, png: bytes, array: bytes, previous: Row | None) -> bytes:
        values = np.load(io.BytesIO(array), allow_pickle=False)

        def point(event: Any) -> None:
            x, y = event.x % 512, event.y
            if 0 <= y < 512:
                hh, hv = values[:, y, x]
                status.configure(text=f"[{x},{y}] HH {hh:.2f} dB, HV {hv:.2f} dB")

        image.bind("<Motion>", point)
        photo = tk.PhotoImage(data=png)
        image.configure(image=photo)
        label.configure(
            text=f"{view['id']}   Pass {view['pass_number']}   "
            + json.dumps(view["statistics"])
        )
        text.delete("1.0", "end")
        template = previous or dict(coverage="", limitations="", objects=[])
        text.insert("1.0", json.dumps(template, indent=2))
        while True:
            app.wait_variable(done)
            try:
                raw = text.get("1.0", "end")
                _reply(raw)
                return raw.encode()
            except ValueError as exc:
                messagebox.showerror("Check response", str(exc))

    return read


def _context() -> str:
    return REVIEW + "\n" + INSTRUCTIONS


def _run() -> None:
    import base64
    import sys

    _require(sys.flags.isolated, "Start with python -I -B")
    _require(sys.argv[1:] in ([], ["--pipe"]), "Unknown mode")
    folder = Path("input")
    launch = json.loads(Path("start.json").read_bytes())
    body = (folder / "manifest.json").read_bytes()
    _require(_sha(body) == launch["manifest"], "Manifest mismatch")
    metadata = json.loads(body)
    hashes = metadata["sha256"]
    _require((folder / "REVIEW.md").read_bytes() == REVIEW.encode(), "Instructions")
    output = Path("return")
    output.mkdir(exist_ok=False)
    mode = "pipe" if sys.argv[1:] else "human"
    first = dict(
        **launch,
        initial_context=_context(),
        mode=mode,
        reader=_sha(Path(__file__).read_bytes()),
    )
    with (output / "session.jsonl").open("xb") as log:
        log.write(_encode(first))
        log.flush()
        read = _human(_context()) if mode == "human" else None
        responses: dict[str, Row] = {}
        for number in (1, 2):
            for key in metadata["ids"]:
                view, png, array = _view(folder, key, number, hashes)
                previous = responses.get(key)
                if read is None:
                    request = dict(
                        context=_context(),
                        view=view,
                        previous=previous,
                        png_base64=base64.b64encode(png).decode(),
                        npy_base64=base64.b64encode(array).decode(),
                    )
                    print(json.dumps(request), flush=True)
                    answer = sys.stdin.buffer.readline(MAX_REPLY)
                    _require(answer.endswith(b"\n"), "Missing or oversized reply")
                else:
                    answer = read(view, png, array, previous)
                # Both modes log the original text, without a JSON round trip.
                raw_reply = answer.decode("utf-8")
                event = _encode(dict(view=view, reply=raw_reply))
                _require(len(event) <= MAX_EVENT, "Oversized session event")
                log.write(event)
                log.flush()
                responses[key] = _reply(raw_reply)
        report = dict(
            schema="blind_sar_review.v1",
            manifest_sha256=launch["manifest"],
            blind_to_predictions=True,
            independent_review=False,
            accuracy_truth_admitted=False,
            method=INSTRUCTIONS,
            windows=[
                dict(
                    id=key,
                    source_sha256=hashes[key + ".npy"],
                    verified_empty=None,
                    **reply,
                )
                for key, reply in responses.items()
            ],
        )
        raw = _encode(report)
        with (output / "review.json").open("xb") as stream:
            stream.write(raw)
        log.write(_encode(dict(review=_sha(raw))))


REVIEW = pack_format.REVIEW


def _script() -> bytes:
    header = (
        "from __future__ import annotations\n"
        "import hashlib, io, json\nfrom pathlib import Path\n"
        "import numpy as np\n"
        f"MAX_REPLY = {MAX_REPLY}\nMAX_EVENT = {MAX_EVENT}\n"
        f"REVIEW = {REVIEW!r}\nINSTRUCTIONS = {INSTRUCTIONS!r}\n"
    )
    functions = (_require, _sha, _encode, _reply, _view, _human, _context, _run)
    body = "\n".join(inspect.getsource(f) for f in functions)
    return (header + body + "\n_run()\n").encode()


def _direct(path: Path) -> Path:
    _require(path.absolute() == path.resolve(), "Direct path required")
    return path.absolute()


def _record(path: Path, body: bytes) -> None:
    with _direct(path).open("xb") as stream:
        stream.write(body)


def _slot(root: Path, slot: int) -> Path:
    _require(slot in (1, 2), "Invalid reviewer slot")
    return _direct(root / "operator" / f"reader-{slot}")


def _check_start(record: Row, manifest: str) -> None:
    _require(
        set(record) == {"reviewer", "environment", "isolation", "challenge", "manifest"}
        and record["manifest"] == manifest
        and record["isolation"] in ("account", "sandbox")
        and all(
            isinstance(record[k], str) and re.fullmatch("[a-f0-9]{32}", record[k])
            for k in ("reviewer", "environment", "challenge")
        ),
        "Invalid assignment or manifest",
    )


def _distinct(left: Row, right: Row) -> None:
    for key in ("reviewer", "environment", "challenge"):
        _require(left[key] != right[key], f"Reused {key}")


def _pack(pack: Path, manifest: str) -> Row:
    _direct(pack)
    blind._inputs(pack, manifest, pack.parent / "unused")
    _require(read_metadata(pack / "REVIEW.md") == REVIEW.encode(), "Unexpected prompt")
    return blind._parse(read_metadata(pack / "manifest.json"))


def stage(
    root: Path,
    pack: Path,
    manifest: str,
    slot: int,
    destination: Path,
    reviewer: str,
    environment: str,
    isolation: str,
) -> None:
    """Reserve a reader once and export an anonymous bundle for offline use."""
    _pack(pack, manifest)
    dest = _direct(destination)
    _require(
        not dest.exists()
        and not dest.is_relative_to(_direct(root))
        and not dest.is_relative_to(_direct(pack)),
        "Use a fresh directory outside the study",
    )
    assignment = dict(
        reviewer=reviewer,
        environment=environment,
        isolation=isolation,
        challenge=secrets.token_hex(16),
        manifest=manifest,
    )
    _check_start(assignment, manifest)
    log = _slot(root, slot)
    other = _slot(root, 3 - slot)
    if other.exists():
        partner = blind._parse(read_metadata(other / "assignment.json"))
        _check_start(partner, manifest)
        _distinct(assignment, partner)
    log.mkdir(parents=True, exist_ok=False)
    _record(log / "assignment.json", _encode(assignment))
    dest.mkdir()
    inputs = dest / "input"
    inputs.mkdir()
    for source in pack.iterdir():
        _record(inputs / source.name, read_metadata(source))
    _pack(inputs, manifest)
    _record(dest / "reader.py", _script())
    public = dict(manifest=manifest, challenge=assignment["challenge"])
    _record(dest / "start.json", _encode(public))


def submit(root: Path, slot: int, source: Path) -> None:
    """Retain the first submission, even if the subsequent audit rejects it."""
    log = _slot(root, slot)
    read_metadata(log / "assignment.json")
    source = _direct(source)
    first = log / "first"
    first.mkdir()
    names = {"review.json", "session.jsonl"}
    for name in sorted(names):
        _record(first / name, read_metadata(source / name))
    _require({p.name for p in source.iterdir()} == names, "Unexpected return files")
    pins = {k: _sha(read_metadata(first / k)) for k in sorted(names)}
    _record(log / "receipt.json", _encode(pins))


def _answer(raw: str, seen: set[str]) -> Row:
    _reply(raw)
    response = blind._parse(raw.encode())
    _require(
        set(response) == {"coverage", "limitations", "objects"}
        and response["coverage"] == "full"
        and isinstance(response["limitations"], str)
        and isinstance(response["objects"], list),
        "Each view requires complete coverage",
    )
    blind._objects(response["objects"], seen)
    _require(
        not re.search(
            r"(?i)@|https?://|[a-z]:[/\\]|/(?:home|users)/|triton|phase[5-9]"
            r"|agents\.md|claude\.md|\bV[78]-\d\d\b|\.\.[/\\]",
            json.dumps(response, ensure_ascii=False),
        ),
        "Unexpected personal or project context",
    )
    return response


def _audit_one(
    log: Path, pack: Path, manifest: str, metadata: Row
) -> tuple[Row, dict[str, Row]]:
    assignment = blind._parse(read_metadata(log / "assignment.json"))
    _check_start(assignment, manifest)
    first = _direct(log / "first")
    pins = blind._parse(read_metadata(log / "receipt.json"))
    raw = read_metadata(first / "session.jsonl")
    review = read_metadata(first / "review.json")
    _require(
        pins == {"session.jsonl": _sha(raw), "review.json": _sha(review)},
        "First return changed",
    )
    ids = metadata["ids"]
    count = 2 * len(ids) + 2
    # Check framing before expanding JSON. Even 200 full events fit in 8 MiB.
    _require(
        raw.endswith(b"\n") and raw.count(b"\n") == count,
        "Missing or extra session events",
    )
    stream = io.BytesIO(raw)
    events = []
    for _ in range(count):
        line = stream.readline(MAX_EVENT)
        _require(line.endswith(b"\n"), "Oversized session event")
        events.append(blind._parse(line))
    mode = events[0].get("mode")
    _require(
        mode in ("human", "pipe")
        and events[0]
        == dict(
            mode=mode,
            manifest=manifest,
            challenge=assignment["challenge"],
            initial_context=_context(),
            reader=_sha(_script()),
        )
        and events[-1] == dict(review=_sha(review)),
        "Session context, start or end mismatch",
    )
    rows = blind.load_review(pack, manifest, review_path=first / "review.json")
    _require(blind._parse(review)["method"] == INSTRUCTIONS, "Method mismatch")
    index = 1
    for number in (1, 2):
        seen: set[str] = set()
        for key in ids:
            event = events[index]
            index += 1
            view, _, _ = _view(pack, key, number, metadata["sha256"])
            _require(
                set(event) == {"view", "reply"}
                and _encode(event["view"]) == _encode(view)
                and isinstance(event["reply"], str),
                "View order, bands or numerical coverage mismatch",
            )
            response = _answer(event["reply"], seen)
            if number == 2:
                _require(
                    rows[key]["review_sha256"] == _sha(review)
                    and all(rows[key][k] == v for k, v in response.items()),
                    "Return differs from second pass",
                )
    return dict(assignment=assignment, pins=pins, mode=mode), rows


def _audit(root: Path, pack: Path, manifest: str) -> tuple[Row, list[dict[str, Row]]]:
    metadata = _pack(pack, manifest)
    pair = [_audit_one(_slot(root, i), pack, manifest, metadata) for i in (1, 2)]
    left, right = (info for info, _ in pair)
    _distinct(left["assignment"], right["assignment"])
    handoff = dict(
        manifest=manifest,
        windows=len(metadata["ids"]),
        reviewers=[left, right],
        rules=RULES,
    )
    return handoff, [rows for _, rows in pair]


def audit(root: Path, pack: Path, manifest: str) -> str:
    return _sha(_encode(_audit(root, pack, manifest)[0]))


def _approval(digest: str, decision: str, confirmed: bool) -> Row:
    _require(
        confirmed is True and isinstance(decision, str) and decision.strip(),
        "Explicit external isolation audit and decision required",
    )
    return dict(accepted=True, audit=digest, decision=decision, isolation_checked=True)


def accept(
    root: Path, pack: Path, manifest: str, digest: str, decision: str, confirmed: bool
) -> None:
    record = _approval(digest, decision, confirmed)
    _require(audit(root, pack, manifest) == digest, "Audit digest changed")
    _record(root / "operator" / "acceptance.json", _encode(record))


def verified_reviews(root: Path, pack: Path, manifest: str) -> list[dict[str, Row]]:
    """Repeat both audits. Any drift or absent manual approval blocks scoring."""
    path = _direct(root / "operator" / "acceptance.json")
    record = blind._parse(read_metadata(path))
    handoff, reviews = _audit(root, pack, manifest)
    approved = _approval(
        _sha(_encode(handoff)),
        record.get("decision", ""),
        record.get("isolation_checked", False),
    )
    _require(_encode(record) == _encode(approved), "Manual approval mismatch")
    return reviews


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for name in ("stage", "submit", "audit", "accept"):
        command = actions.add_parser(name)
        command.add_argument("--root", type=Path, required=True)
        if name != "submit":
            command.add_argument("--pack", type=Path, required=True)
            command.add_argument("--manifest", required=True)
        if name in ("stage", "submit"):
            command.add_argument("--slot", type=int, choices=(1, 2), required=True)
        if name == "stage":
            command.add_argument("--destination", type=Path, required=True)
            command.add_argument("--reviewer", required=True)
            command.add_argument("--environment", required=True)
            command.add_argument(
                "--isolation", choices=("sandbox", "account"), required=True
            )
        if name == "submit":
            command.add_argument("--source", type=Path, required=True)
        if name == "accept":
            command.add_argument("--audit", required=True)
            command.add_argument("--decision", required=True)
            command.add_argument("--confirm-isolation", action="store_true")
    args = parser.parse_args()
    if args.action == "stage":
        stage(
            args.root,
            args.pack,
            args.manifest,
            args.slot,
            args.destination,
            args.reviewer,
            args.environment,
            args.isolation,
        )
    elif args.action == "submit":
        submit(args.root, args.slot, args.source)
    elif args.action == "audit":
        print(audit(args.root, args.pack, args.manifest))
    else:
        accept(
            args.root,
            args.pack,
            args.manifest,
            args.audit,
            args.decision,
            args.confirm_isolation,
        )


if __name__ == "__main__":
    main()
