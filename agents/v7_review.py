"""Run four isolated, sequential Claude reviews on disposable G: copies.

No scoring, promotion, or writes to Phase 8A. Transcript checks support a
separate operator audit. CLI tool restrictions are not an OS sandbox for Python.
"""

import argparse
import json
import os
import re
import secrets as secrets
import shutil
import socket
import subprocess as subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any
from uuid import uuid4

from agents import phase8b, phase76_review
from agents.artifacts import sha256_file as sha256_file
from agents.public_cache import read_metadata

cli = phase76_review
protocol = phase8b

Row = dict[str, Any]

SEAL = "3f41971a6f3c91b7a3432bffa41bca24748bc74d252986ea6416b33d366900a6"
IDS = {f"A{n:02d}" for n in range(1, 41)}
PROMPT = (
    "Verify this pack against the supplied manifest digest {digest}. "
    "Follow REVIEW.md for every image. Work only inside this folder, offline, "
    "and create review.json once. Disclose any unexpected context or access "
    "in your method. Stop on unexpected files, prior work, or contamination. "
    "Use Read on REVIEW.md and individually on every original PNG. Use python "
    "with the installed NumPy to measure both full native bands of every array. "
    "Choose your own method and perform the required second pass. Use relative "
    "paths in python, no network or external data, and keep scratch calculations "
    "in memory. Verify input hashes before and after. Use only integers for JSON "
    "numbers. Put measurements and units in text. Use unique object IDs. "
    "Use Write once for review.json, never overwrite it. Report its SHA-256. "
    "Environment: you already start in the pack folder. Begin every Bash command "
    "with the word python, as in python -c or python - with a heredoc. Do not use "
    "cd, ls, sha256sum, python3, py, pipes to other programs or any other shell "
    "command. List and hash files from python. NumPy is found through the "
    "environment, so never pass -I, -E or -S to python. Do not print or write "
    "drive letters or absolute paths in commands. Keep every command well under "
    "10 minutes by splitting long calculations into smaller groups of arrays, "
    "and never use background tasks."
)
# The first return stopped on an audit rule, not on its content. Its exact bytes
# are pinned, so recovery can accept only that attempt and never a new one.
PRESERVED = {
    "V7-01": dict(
        session="a70d3332-8dc8-44c6-939d-178b26d97cc7",
        review="68a1b4ae7dd4609cbeae4aea2d9430620a527d784f6fe661a611b02d14a5cee5",
        transcript="ebfac1f11ce2d19df4a417f05186e1a3802b66893fc036d4d9468f8b74fe0e87",
    )
}
SUSPECT = re.compile(
    r"(?i)(?:https?://|requests\b|socket\b|urllib\b|subprocess\b|"
    r"os\.(?:system|popen|environ)|\.\.[/\\]|[a-z]:[/\\]|(?:^|\s)/[a-z]+/|"
    r"private\.json|predictions[/\\]|phase[78]|SAR-Blind|TritonEye|"
    r"\b(?:curl|wget|powershell|cmd\.exe)\b)"
)
# Text a reviewer receives must not name the project, a phase, a pack, another
# review or a network source. Paths are checked separately by exposed().
CONTEXT = re.compile(
    r"(?i)(?:https?:/|private\.json|predictions?/|phase[5-9]|SAR-Blind|Triton|"
    r"(?<![a-z0-9])V[0-9]-[0-9]{2}(?![0-9])|(?:^|/)operator/|"
    r"(?:CLAUDE|AGENTS)\.md)"
)
ROOTED = re.compile(r"(?i)(?<![a-z0-9])[a-z]:/|(?<![\w./])/[a-z]/")


def check(ok: object, reason: str) -> None:
    if not ok:
        raise ValueError(reason)


def direct(path: Path) -> Path:
    check(path.is_absolute() and path.resolve() == path, "Unsafe redirected path")
    return path


def record(path: Path, data: Row) -> None:
    with direct(path).open("xb") as stream:
        stream.write(protocol.collection.p._json(data))


def pack_files(source: Path, digest: str) -> list[Path]:
    """The external output sentinel prevents accepting a review in an original."""
    direct(source)
    files = protocol.blind._inputs(source, digest, source.parent / "unused")
    check(set(files) == IDS, "Unexpected window IDs")
    return sorted(source.iterdir())


def stage(source: Path, dest: Path, digest: str) -> None:
    files = pack_files(source, digest)
    direct(dest).mkdir()
    for f in files:
        with direct(f).open("rb") as src, (dest / f.name).open("xb") as dst:
            shutil.copyfileobj(src, dst)
    pack_files(dest, digest)


def check_cli() -> None:
    check(cli.CLAUDE.is_file(), "Claude Code was not found")
    check(all(Path(d).is_dir() for d in cli.DEPS), "Python libraries missing")
    check(sys.version_info[:2] == (3, 14), "Use the Python 3.14 environment")
    env = cli.environment(Path(os.environ["TEMP"]))
    cwd = Path(os.environ["TEMP"])
    status = subprocess.run(
        [str(cli.CLAUDE), "auth", "status", "--json"],
        capture_output=True,
        cwd=cwd,
        env=env,
        timeout=30,
        check=True,
    )
    login = json.loads(status.stdout)
    check(
        login.get("loggedIn") is True and login.get("authMethod") == "claude.ai",
        "Claude subscription sign-in required",
    )
    socket.getaddrinfo("api.anthropic.com", 443)


def launch(folder: Path, log: Path, digest: str, session: str) -> int:
    # Timeout notices can echo the entire temporary path to the reviewer.
    # Keep scratch beside the anonymous copy, outside both pack and operator log.
    direct(folder)
    check(not CONTEXT.search(folder.as_posix() + "/"), "Identifying reviewer path")
    scratch = direct(folder.parent / ("Temp-" + secrets.token_hex(12)))
    command = [str(cli.CLAUDE), *cli.FLAGS, "--session-id", session]
    record(
        log / "settings.json",
        dict(
            flags=command[1:], prompt=PROMPT.format(digest=digest), scratch=scratch.name
        ),
    )
    scratch.mkdir()
    env = cli.environment(scratch)
    env["TMPDIR"] = str(scratch)
    with (
        (log / "session.jsonl").open("xb") as stdout,
        (log / "stderr.log").open("xb") as stderr,
    ):
        done = subprocess.run(
            command,
            input=PROMPT.format(digest=digest).encode(),
            cwd=folder,
            env=env,
            stdout=stdout,
            stderr=stderr,
            check=False,
        )
    return done.returncode


def texts(value: Any) -> Iterator[str]:
    """Every string in one returned message, except encoded image data."""
    if isinstance(value, str):
        yield value
    elif isinstance(value, list):
        for item in value:
            yield from texts(item)
    elif isinstance(value, dict) and value.get("type") not in ("image", "base64"):
        for item in value.values():
            yield from texts(item)


def exposed(value: Any, folder: Path) -> list[str]:
    """Name identifying terms and outside paths without quoting the message."""
    found: set[str] = set()
    drive, rest = folder.as_posix()[:1], folder.as_posix()[2:]
    libraries = "|".join(map(re.escape, cli.DEPS))
    allowed = re.compile(
        rf"(?i)(?:{drive}:|/{drive}){re.escape(rest)}(?![\w.-])|"
        rf"(?:C:/Program Files/Python314|{libraries})(?![\w.-])"
    )
    for text in texts(value):
        text = re.sub(r"[\\/]+", "/", text)
        found.update(m.group().strip("/").lower() for m in CONTEXT.finditer(text))
        if any(not allowed.match(text, m.start()) for m in ROOTED.finditer(text)):
            found.add("path outside the pack")
    return sorted(found)


def audit(transcript: Path, folder: Path, session: str) -> Row:
    """Check session identity, tool calls, returned text and visual coverage."""
    calls, successes, paths, flags = {}, set(), {}, set()
    exposures = []
    init = final = wakeup = None
    background, stopped = set(), set()
    with transcript.open(encoding="utf-8") as stream:
        for number, line in enumerate(stream):
            if not line.strip():
                continue
            event = json.loads(line)
            # Tool results, errors and CLI notices all reach the reviewer.
            seen = None
            if event.get("type") == "user":
                seen = (event.get("message") or {}).get("content")
            elif event.get("subtype") == "task_notification":
                seen = event
            terms = exposed(seen, folder)
            if terms:
                flags.add("unexpected context in tool output")
                exposures.append(dict(event=number, terms=terms))
            if event.get("session_id") not in (None, session):
                flags.add("unexpected session")
            if event.get("type") == "system" and event.get("subtype") == "init":
                if init is None:
                    init = event
                else:
                    # The CLI reports a stopped background task in one more
                    # turn of the same process, with its own init and result.
                    wrote = any(
                        v == "Write" and k in successes and paths[k] == "review.json"
                        for k, v in calls.items()
                    )
                    check(
                        wakeup is None
                        and final
                        and final.get("subtype") == "success"
                        and not final.get("is_error")
                        and event.get("session_id") == session
                        and all(
                            event.get(k) == init.get(k)
                            for k in ("session_id", "cwd", "tools", "mcp_servers")
                        )
                        and background
                        and background <= stopped
                        and wrote,
                        "Multiple initializations",
                    )
                    wakeup, final = event, None
            if event.get("subtype") == "task_updated":
                if (event.get("patch") or {}).get("is_backgrounded"):
                    background.add(event.get("task_id"))
            if (
                event.get("subtype") == "task_notification"
                and event.get("status") == "stopped"
            ):
                stopped.add(event.get("task_id"))
            if event.get("type") == "result":
                check(final is None, "Multiple results")
                final = event
            msg = event.get("message")
            if not isinstance(msg, dict):
                continue
            for part in msg.get("content") or []:
                if not isinstance(part, dict):
                    continue
                if part.get("type") == "tool_result" and not part.get("is_error"):
                    successes.add(part.get("tool_use_id"))
                if part.get("type") != "tool_use":
                    continue
                if wakeup or final:
                    flags.add("tool call after the review ended")
                key, tool, data = part["id"], part["name"], part["input"]
                calls[key] = tool
                if tool in ("Read", "Write"):
                    path = Path(data["file_path"])
                    if not path.is_absolute():
                        path = folder / path
                    if path.parent != folder or (
                        tool == "Write" and path.name != "review.json"
                    ):
                        flags.add("unexpected file access")
                    paths[key] = path.name
                elif tool == "Bash":
                    command = data.get("command", "").strip()
                    if not command.startswith("python ") or SUSPECT.search(command):
                        flags.add("inspect Python command")
                else:
                    flags.add("unexpected tool")
    check(
        init
        and final
        and init.get("session_id") == session
        and final.get("session_id") == session
        and final.get("subtype") == "success"
        and not final.get("is_error"),
        "Incomplete or failed Claude session",
    )
    if init.get("mcp_servers") or Path(init.get("cwd", "")) != folder:  # type: ignore[union-attr]
        flags.add("unexpected session context")
    reads = {paths[k] for k, v in calls.items() if v == "Read" and k in successes}
    if not {"REVIEW.md", *(i + ".png" for i in IDS)} <= reads:
        flags.add("missing successful image or instruction reads")
    if sum(v == "Write" and k in successes for k, v in calls.items()) != 1:
        flags.add("unexpected number of successful writes")
    if not any(v == "Bash" and k in successes for k, v in calls.items()):
        flags.add("no successful numerical tool call")
    return dict(
        flags=sorted(flags),
        exposures=exposures,
        tool_calls=len(calls),
        model=init.get("model"),  # type: ignore[union-attr]
        stopped_background_tasks=len(background) if wakeup else 0,
        unsuccessful_calls=len(set(calls) - successes),
        transcript_sha256=sha256_file(transcript),
    )


def usage(transcript: Path) -> tuple[Row, Row] | None:
    """Subscription use at the start and end of one session. Reads no findings."""
    rows = []
    with transcript.open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line) if line.strip() else {}
            if event.get("type") == "rate_limit_event":
                limits = event["rate_limit_info"].get("unifiedWindows") or {}
                if {"five_hour", "seven_day"} <= limits.keys():
                    rows.append(limits)
    return (rows[0], rows[-1]) if rows else None


def pace(
    transcript: Path,
    *,
    now: Callable[[], float] = time.time,
    sleep: Callable[[float], object] = time.sleep,
) -> None:
    """Wait or stop before a session that the plan would probably cut short."""
    seen = usage(transcript)
    check(seen, "Plan usage unknown. Stop before the next session.")
    for key in ("seven_day", "five_hour"):
        first, last = (s[key] for s in seen)  # type: ignore[union-attr]
        used = last["utilization"]
        # A reset during the session makes the difference negative.
        need = 1.3 * max(used - first["utilization"], 0.02)
        if first["resetsAt"] != last["resetsAt"]:
            need = max(need, 1.3 * used)
        if used + need < 0.97 or now() >= last["resetsAt"]:
            continue
        check(key == "five_hour", "Weekly plan limit is too close. Not started.")
        print("Waiting for the 5-hour plan limit to reset", flush=True)
        while now() < last["resetsAt"] + 120:
            sleep(60)


def validate(source: Path, dest: Path, digest: str, log: Path, session: str) -> str:
    pack_files(source, digest)
    rows = protocol.blind.load_review(dest, digest)
    check(
        set(rows) == IDS and all(w["coverage"] == "full" for w in rows.values()),
        "Incomplete coverage",
    )
    report = audit(log / "session.jsonl", dest, session)
    record(log / "audit.json", report)
    check(not report["flags"], "Transcript requires investigation")
    raw = read_metadata(dest / "review.json")
    pin = protocol.sha(raw)
    check({w["review_sha256"] for w in rows.values()} == {pin}, "Return changed")
    with (log / "review.json").open("xb") as out:
        out.write(raw)
    record(
        log / "complete.json",
        dict(
            session=session,
            manifest=digest,
            review_sha256=pin,
            transcript_sha256=report["transcript_sha256"],
        ),
    )
    return pin  # type: ignore[no-any-return]


def preserved(name: str, source: Path, digest: str, logs: Path, root: Path) -> str:
    """Accept one existing return, or refuse. Never start or repeat a review."""
    log = direct(logs / name)
    check((log / "start.json").is_file(), "Unexplained operator record")
    start = protocol.read(log / "start.json")
    check(
        start.get("manifest") == digest
        and re.fullmatch(r"Radar-[0-9a-f]{24}", start.get("copy", "")),
        "Unexpected start record",
    )
    session = start["session"]
    dest = direct(root.parent.parent / start["copy"])
    if not (log / "complete.json").exists():
        pin = PRESERVED.get(name)
        check(
            pin
            and protocol.read(log / "exit.json") == dict(exit_code=0)
            and session == pin["session"]
            and sha256_file(dest / "review.json") == pin["review"]
            and sha256_file(log / "session.jsonl") == pin["transcript"],
            f"{name} started without completing. Never relaunch it.",
        )
        return validate(source, dest, digest, log, session)
    done = protocol.read(log / "complete.json")
    rows = protocol.blind.load_review(dest, digest)
    report = audit(log / "session.jsonl", dest, session)
    check(
        done["session"] == session
        and done["manifest"] == digest
        and set(rows) == IDS
        and all(w["coverage"] == "full" for w in rows.values())
        and not report["flags"]
        and report["transcript_sha256"] == done["transcript_sha256"]
        and sha256_file(dest / "review.json") == done["review_sha256"]
        and sha256_file(log / "review.json") == done["review_sha256"],
        f"{name} no longer matches its completed record",
    )
    return done["review_sha256"]  # type: ignore[no-any-return]


def run(
    root: Path, plan: Row, *, preflight: bool = False, resume: bool = False
) -> None:
    pack_root = direct(root / "validation" / plan["inventory"] / "packs")
    output = direct(root.parent / "phase8b")
    logs = direct(output / "operator")
    check(not (output / "returns").exists(), "Prior handoff exists")
    check(
        {d.name for d in pack_root.iterdir()} == set(protocol.PACKS), "Unexpected packs"
    )
    for name in protocol.PACKS:
        pack_files(pack_root / name, plan["manifests"][name])
    if resume:
        check(
            protocol.read(logs / "protocol.json")
            == dict(seal=SEAL, manifests=plan["manifests"]),
            "Operator record belongs to another protocol",
        )
        check(not (logs / "handoff.json").exists(), "All reviews already completed")
        check(
            {p.name for p in logs.iterdir()}
            <= {"protocol.json", "recovery.json", *protocol.PACKS},
            "Unexpected operator files",
        )
    else:
        check(
            not logs.exists(),
            "Existing operator record. Preserve it and inspect before recovery.",
        )
    check_cli()
    print("Four sealed inventories verified. Claude available.", flush=True)
    if preflight:
        return
    pins = {}
    previous = None
    if resume:
        # Judge every earlier attempt before starting anything new.
        for name in protocol.PACKS:
            if (logs / name).exists():
                pins[name] = preserved(
                    name, pack_root / name, plan["manifests"][name], logs, root
                )
                previous = logs / name / "session.jsonl"
                print(name, "existing return verified, not rerun", flush=True)
    else:
        logs.mkdir(parents=True)
        record(logs / "protocol.json", dict(seal=SEAL, manifests=plan["manifests"]))
    for name in protocol.PACKS:
        if name in pins:
            continue
        if previous:
            pace(previous)
        source = pack_root / name
        digest = plan["manifests"][name]
        session = str(uuid4())
        # No project, version, pack number or matching hints in the reviewer cwd.
        dest = direct(root.parent.parent / ("Radar-" + secrets.token_hex(12)))
        log = logs / name
        log.mkdir()
        record(
            log / "start.json", dict(session=session, copy=dest.name, manifest=digest)
        )
        stage(source, dest, digest)
        print(name, "starting fresh session", flush=True)
        try:
            exit_code = launch(dest, log, digest, session)
            record(log / "exit.json", dict(exit_code=exit_code))
            check(
                exit_code == 0, "Claude stopped. Keep first attempt and inspect logs."
            )
            pins[name] = validate(source, dest, digest, log, session)
        finally:
            pack_files(source, digest)
        previous = log / "session.jsonl"
        print(name, "return preserved for operator audit", flush=True)
    for name in protocol.PACKS:
        pack_files(pack_root / name, plan["manifests"][name])
        check(sha256_file(logs / name / "review.json") == pins[name], "Return changed")
    check(len(set(pins.values())) == 4, "Duplicate return")
    record(
        logs / "handoff.json",
        dict(
            seal=SEAL,
            review_sha256=pins,
            original_inputs_verified=324,
            operator_approval_pending=True,
        ),
    )
    print("Four returns ready for isolation audit. No scoring performed.")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("check", "run", "resume"))
    args = parser.parse_args()
    plan, seal = protocol.lock()
    check(seal == SEAL, "Unexpected Phase 8B protocol")
    run(
        protocol.collection.src.storage(),
        plan,
        preflight=args.action == "check",
        resume=args.action == "resume",
    )


if __name__ == "__main__":
    main()
