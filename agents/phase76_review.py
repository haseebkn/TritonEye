"""Launch a fresh, isolated Claude Code reviewer inside an anonymous pack.

The reviewer starts with the pack as its working directory, a minimal
environment that carries no host-session identifiers, no inherited
conversation, no CLAUDE.md, plugins, hooks, skills or MCP servers, and only
the Read, Write and Bash tools. File tools are confined to the pack by
--restricted. Anything that would need a permission prompt is denied.
Permission checks are never bypassed. Bash can still reach the network or
other folders through Python, so this is not an operating-system sandbox:
the transcript is logged outside the pack and audited afterwards.
"""

import argparse
import hashlib
import json
import os
import re
import secrets
import subprocess
from pathlib import Path
from typing import Any

Row = dict[str, Any]

CLAUDE = Path.home() / ".local/bin/claude.exe"
# Library tracebacks show this path to the reviewer, so it must stay neutral.
DEPS = ("D:/pylib",)
PYTHON = Path("C:/Program Files/Python314")
GIT = Path("C:/Program Files/Git")
KEEP = (
    "SYSTEMROOT",
    "SYSTEMDRIVE",
    "WINDIR",
    "COMSPEC",
    "PATHEXT",
    "OS",
    "PROCESSOR_ARCHITECTURE",
    "NUMBER_OF_PROCESSORS",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "USERNAME",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
)
FLAGS = (
    "-p",
    "--safe-mode",
    "--restricted",
    "--strict-mcp-config",
    "--disable-slash-commands",
    "--no-chrome",
    "--no-session-persistence",
    "--permission-prompts",
    "none",
    "--tools",
    "Read,Write,Bash",
    "--allowedTools",
    "Read,Edit(./review.json),Bash(python *)",
    "--output-format",
    "stream-json",
    "--verbose",
)
PROMPT = "\n\n".join(
    (
        "Work exclusively in the current anonymous radar review directory.",
        "Read REVIEW.md and perform the entire review it specifies.",
        "Verify manifest.json against the supplied SHA-256 {manifest} and verify"
        " every input before and after analysis.",
        "Stop if review.json already exists, an input differs, or you are exposed"
        " to detector predictions or previous results.",
        "Inspect every original PNG and both numeric radar bands.",
        "Choose your own independent quantitative and visual analysis method.",
        "Perform a second pass over weak, ambiguous, closely spaced and edge returns.",
        "Assume no expected vessel location, count or presence.",
        "Document numerical evidence, alternative interpretations, confidence,"
        " coverage limitations and methodological uncertainty.",
        "Do not calculate detector accuracy or create ground-truth labels.",
        "Write review.json in create-only mode.",
        "Validate its schema, object IDs, support coordinates and input checksums.",
        "Report its SHA-256 and any methodological limitations.",
        "Environment notes: Python 3.14 is available as `python` with NumPy on"
        " its path; use them only as an interpreter and libraries. Do not use"
        " the network, other folders, web research or contacts. Numeric JSON"
        " fields in review.json must be integers or booleans only (put measured"
        " values inside the evidence text). Keep any scratch files outside this"
        " directory, in the folder named by the TEMP environment variable.",
    )
)
SUSPECT = re.compile(
    r"TritonEye|SAR-Blind-V[0-5]|phase7|phase8|private\.json|forecast|"
    r"public_navigation|https?://|curl|wget|urllib|requests|socket",
    re.IGNORECASE,
)


def environment(scratch: Path) -> dict[str, str]:
    env = {k: os.environ[k] for k in KEEP if k in os.environ}
    env["PATH"] = os.pathsep.join(
        str(p)
        for p in (
            PYTHON,
            PYTHON / "Scripts",
            GIT / "cmd",
            GIT / "usr/bin",
            Path(env.get("SYSTEMROOT", "C:/WINDOWS")) / "system32",
            Path(env.get("SYSTEMROOT", "C:/WINDOWS")),
        )
    )
    env.update(
        TEMP=str(scratch),
        TMP=str(scratch),
        PYTHONPATH=os.pathsep.join(DEPS),
        PYTHONNOUSERSITE="1",
        PYTHONDONTWRITEBYTECODE="1",
        CLAUDE_CODE_DISABLE_AUTO_MEMORY="1",
        CLAUDE_CODE_GIT_BASH_PATH=str(GIT / "bin/bash.exe"),
    )
    if any(k.startswith(("CLAUDE_CODE_SESSION", "CLAUDE_CODE_HOST")) for k in env):
        raise ValueError("Host session identifiers leaked into the reviewer")
    return env


def audit(log: Path) -> Row:
    """Flag every tool call whose input mentions paths or network outside the pack."""
    calls, flagged, result = 0, [], None
    for line in log.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        event = json.loads(line)
        if event.get("type") == "result":
            result = event.get("result")
        message = event.get("message")
        if not isinstance(message, dict):
            continue
        for part in message.get("content") or []:
            if isinstance(part, dict) and part.get("type") == "tool_use":
                calls += 1
                text = json.dumps(part.get("input"))
                if SUSPECT.search(text):
                    flagged.append(dict(tool=part.get("name"), input=text[:400]))
    return dict(tool_calls=calls, flagged=flagged, final=result)


def launch(
    folder: Path, prompt: str, log: Path, debug: Path, model: str | None = None
) -> Row:
    folder = folder.resolve()
    if (folder / "review.json").exists():
        raise ValueError("Review already exists")
    if not CLAUDE.is_file():
        raise ValueError("Claude Code executable not found")
    scratch = Path(os.environ["LOCALAPPDATA"]) / "Temp" / f"v6r-{secrets.token_hex(6)}"
    scratch.mkdir(parents=True)
    command = [str(CLAUDE), *FLAGS, "--debug-file", str(debug)]
    if model:
        command += ["--model", model]
    with log.open("xb") as out:
        done = subprocess.run(
            command,
            input=prompt.encode(),
            stdout=out,
            stderr=subprocess.STDOUT,
            cwd=folder,
            env=environment(scratch),
            check=False,
        )
    report = audit(log)
    report.update(exit_code=done.returncode, scratch=str(scratch))
    review = folder / "review.json"
    if review.exists():
        report["review_sha256"] = hashlib.sha256(review.read_bytes()).hexdigest()
    return report


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--folder", type=Path, default=Path("D:/workspace/SAR-Blind-V6")
    )
    parser.add_argument("--logs", type=Path, required=True)
    parser.add_argument("--prompt-file", type=Path, help="Isolation tests only")
    parser.add_argument("--model")
    args = parser.parse_args()
    if args.prompt_file:
        prompt = args.prompt_file.read_text(encoding="utf-8")
    else:
        from agents import phase76_collect as collect

        seal, _ = collect.check(args.folder)
        prompt = PROMPT.format(manifest=seal["manifest"])
    args.logs.mkdir(parents=True, exist_ok=True)
    report = launch(
        args.folder,
        prompt,
        args.logs / "reviewer.jsonl",
        args.logs / "reviewer-debug.log",
        args.model,
    )
    audit_text = json.dumps(report, indent=1)
    (args.logs / "audit.json").write_text(audit_text, encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "final"}, indent=1))
    print(report.get("final"))
    raise SystemExit(report["exit_code"])


if __name__ == "__main__":
    main()
