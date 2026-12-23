"""Synthetic handoffs only. No model, real imagery, credentials or Drive access."""

import json
import subprocess
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from agents import v7_review as v7

Row = dict[str, Any]


def make_pack(folder: Path, name: str) -> str:
    pack = v7.protocol.blind.pack
    folder.mkdir(parents=True)
    (folder / "REVIEW.md").write_bytes(pack.REVIEW.encode())
    for key in v7.IDS:
        for suffix in (".png", ".npy"):
            (folder / (key + suffix)).write_bytes((name + key + suffix).encode())
    hashes = {p.name: v7.sha256_file(p) for p in folder.iterdir()}
    v7.record(
        folder / "manifest.json",
        dict(
            schema="blind_sar_pack.v1",
            ids=sorted(v7.IDS),
            bands=["HH", "HV"],
            units="sigma0_db",
            shape_chw=pack.SHAPE,
            nodata=pack.NODATA,
            preview_range_db=pack.DISPLAY,
            support_xyxy_half_open=pack.SUPPORT,
            sha256=hashes,
        ),
    )
    return v7.sha256_file(folder / "manifest.json")


def fake_session(folder: Path, log: Path, digest: str, session: str) -> int:
    hashes = json.loads((folder / "manifest.json").read_bytes())["sha256"]
    v7.record(
        folder / "review.json",
        dict(
            schema="blind_sar_review.v1",
            manifest_sha256=digest,
            method="synthetic",
            blind_to_predictions=True,
            independent_review=False,
            accuracy_truth_admitted=False,
            windows=[
                dict(
                    id=i,
                    coverage="full",
                    limitations="",
                    objects=[],
                    verified_empty=None,
                    source_sha256=hashes[i + ".npy"],
                )
                for i in sorted(v7.IDS)
            ],
        ),
    )
    calls = [
        ("Read", dict(file_path=str(folder / f)))
        for f in ["REVIEW.md", *(i + ".png" for i in v7.IDS)]
    ]
    calls.extend(
        [
            ("Bash", dict(command='python -c "import numpy"')),
            ("Write", dict(file_path="review.json")),
        ]
    )
    events: list[Row] = [
        dict(type="system", subtype="init", session_id=session, cwd=str(folder))
    ]
    for i, (name, args) in enumerate(calls):
        events.extend(
            [
                dict(
                    type="assistant",
                    message=dict(
                        content=[
                            dict(type="tool_use", id=str(i), name=name, input=args)
                        ]
                    ),
                ),
                dict(
                    type="user",
                    message=dict(
                        content=[dict(type="tool_result", tool_use_id=str(i))]
                    ),
                ),
            ]
        )
    events.append(dict(type="result", session_id=session, subtype="success"))
    (log / "session.jsonl").write_text(
        "\n".join(map(json.dumps, events)), encoding="utf8"
    )
    return 0


def test_four_private_handoffs(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    root = tmp_path / "dataset" / "phase8a"
    packs = root / "validation" / "inventory" / "packs"
    manifests = {n: make_pack(packs / n, n) for n in v7.protocol.PACKS}
    plan = dict(inventory="inventory", manifests=manifests)
    logs = root.parent / "phase8b" / "operator"
    monkeypatch.setattr(v7, "check_cli", lambda: None)
    monkeypatch.setattr(v7, "launch", fake_session)
    paced: list[Path] = []
    monkeypatch.setattr(v7, "pace", paced.append)
    v7.run(root, plan, preflight=True)
    assert not logs.exists()
    v7.run(root, plan)
    assert [p.parent.name for p in paced] == ["V7-01", "V7-02", "V7-03"]
    receipt = v7.protocol.read(logs / "handoff.json")
    assert len(set(receipt["review_sha256"].values())) == 4
    assert receipt["operator_approval_pending"]
    assert not (logs.parent / "returns").exists()
    starts = [v7.protocol.read(logs / n / "start.json") for n in manifests]
    assert len({s["session"] for s in starts}) == 4
    assert len({s["copy"] for s in starts}) == 4
    for name in manifests:
        assert len(list((packs / name).iterdir())) == 82
        assert not (packs / name / "review.json").exists()
        assert not v7.protocol.read(logs / name / "audit.json")["flags"]
    with pytest.raises(ValueError, match="Existing operator"):
        v7.run(root, plan)


def test_declines_modified_input_and_existing_output(tmp_path: Path) -> None:
    source = tmp_path / "source"
    dest = tmp_path / "dest"
    h = make_pack(source, "x")
    (source / "review.json").write_text("{}")
    with pytest.raises(ValueError, match="inventory"):
        v7.stage(source, dest, h)
    (source / "review.json").unlink()
    (source / "A07.png").write_bytes(b"modified")
    with pytest.raises(ValueError, match="Modified"):
        v7.stage(source, dest, h)
    assert not dest.exists()


def test_transcript_rejects_mixed_context_and_unexpected_tools(tmp_path: Path) -> None:
    session = "synthetic"
    log = tmp_path / "log"
    log.write_text(
        "\n".join(
            map(
                json.dumps,
                [
                    dict(
                        type="system",
                        subtype="init",
                        session_id=session,
                        cwd=str(tmp_path),
                    ),
                    dict(
                        type="assistant",
                        session_id="unrelated",
                        message=dict(
                            content=[
                                dict(
                                    type="tool_use", id="a", name="WebFetch", input={}
                                ),
                                dict(
                                    type="tool_use",
                                    id="b",
                                    name="Bash",
                                    input=dict(command="python -c 'import socket'"),
                                ),
                                dict(
                                    type="tool_use",
                                    id="c",
                                    name="Read",
                                    input=dict(file_path="../x"),
                                ),
                            ]
                        ),
                    ),
                    dict(type="result", subtype="success", session_id=session),
                ],
            )
        ),
        encoding="utf8",
    )
    flags = v7.audit(log, tmp_path, session)["flags"]
    assert {
        "unexpected session",
        "unexpected tool",
        "inspect Python command",
        "unexpected file access",
        "missing successful image or instruction reads",
    } <= set(flags)
    with pytest.raises(ValueError, match="Incomplete"):
        v7.audit(log, tmp_path, "different")


def test_prompt_and_launch_are_anonymous(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "anonymous"
    work.mkdir()
    logs = tmp_path / "TritonEye Dataset" / "phase8b" / "operator"
    log = logs / "V7-01"
    log.mkdir(parents=True)
    scratch_dirs = []
    monkeypatch.setenv("ANTHROPIC_API_KEY", "never")
    monkeypatch.setenv("CLAUDE_CODE_SESSION_ID", "previous")

    def simulated(
        command: list[str],
        *,
        input: bytes,
        cwd: Path,
        env: dict[str, str],
        **kwargs: Any,
    ) -> subprocess.CompletedProcess[bytes]:
        assert cwd == work
        scratch = Path(env["TMP"])
        assert scratch.is_dir() and scratch.parent == work.parent
        assert scratch != work and not list(scratch.iterdir())
        assert env["TEMP"] == env["TMP"] == env["TMPDIR"]
        assert not v7.CONTEXT.search(scratch.as_posix())
        scratch_dirs.append(scratch)
        assert "ANTHROPIC_API_KEY" not in env and "CLAUDE_CODE_SESSION_ID" not in env
        assert "--safe-mode" in command and "--restricted" in command
        assert (
            "--no-session-persistence" in command and "--strict-mcp-config" in command
        )
        assert "--session-id" in command and "--resume" not in command
        expected_digest = {"new": "a" * 64, "different": "b" * 64}[command[-1]]
        assert input.decode() == v7.PROMPT.format(digest=expected_digest)
        assert all(
            x not in input.decode() for x in ("V7-", "TritonEye", "phase8", "7.6")
        )
        return v7.subprocess.CompletedProcess(command, 0)

    monkeypatch.setattr(v7.subprocess, "run", simulated)
    assert v7.launch(work, log, "a" * 64, "new") == 0
    assert v7.protocol.read(log / "settings.json")["scratch"] == scratch_dirs[0].name
    assert not list(work.iterdir()) and not (log / "tmp").exists()
    with pytest.raises(FileExistsError):
        v7.launch(work, log, "a" * 64, "new")
    second = logs / "V7-02"
    second.mkdir()
    assert v7.launch(work, second, "b" * 64, "different") == 0
    assert len(set(scratch_dirs)) == 2
    assert len(list(tmp_path.glob("Temp-*"))) == 2
    # The CLI can echo the temp path. The outside-path audit must still stop.
    path = Path("G:/My Drive") / scratch_dirs[0].name / "claude/tasks/example.output"
    assert v7.exposed(f"Timeout. Output at {path}", Path("G:/My Drive/Radar-123")) == [
        "path outside the pack"
    ]


def test_launch_rejects_identifying_parent_before_start(tmp_path: Path) -> None:
    work = tmp_path / "TritonEye Dataset" / "anonymous"
    work.mkdir(parents=True)
    with pytest.raises(ValueError, match="Identifying reviewer path"):
        v7.launch(work, tmp_path, "a" * 64, "new")
    assert not (tmp_path / "settings.json").exists()


def test_launch_never_reuses_existing_scratch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    work = tmp_path / "anonymous"
    work.mkdir()
    scratch = tmp_path / ("Temp-" + "a" * 24)
    scratch.mkdir()
    monkeypatch.setattr(v7.secrets, "token_hex", lambda n: "a" * (n * 2))
    monkeypatch.setattr(v7.subprocess, "run", lambda *a, **k: pytest.fail("started"))
    with pytest.raises(FileExistsError):
        v7.launch(work, tmp_path, "a" * 64, "new")
    assert not (tmp_path / "session.jsonl").exists()


def test_prompt_matches_command_audit_and_library_path() -> None:
    """An isolated interpreter hides NumPy, and a cd prefix always trips the audit."""
    assert "never pass -I, -E or -S" in v7.PROMPT
    assert "Begin every Bash command with the word python" in v7.PROMPT
    assert not v7.SUSPECT.search(v7.PROMPT)


def limits(path: Path, *rows: tuple[float, float]) -> Path:
    path.write_text(
        "\n".join(
            json.dumps(
                dict(
                    type="rate_limit_event",
                    rate_limit_info=dict(
                        unifiedWindows=dict(
                            five_hour=dict(utilization=five, resetsAt=1000),
                            seven_day=dict(utilization=week, resetsAt=9000),
                        )
                    ),
                )
            )
            for five, week in rows
        )
    )
    return path


def test_pacing_waits_or_stops_before_a_session_that_would_be_cut(
    tmp_path: Path,
) -> None:
    clock: list[float] = [0]

    def sleep(seconds: float) -> None:
        clock[0] += seconds

    log = tmp_path / "session.jsonl"
    v7.pace(limits(log, (0.2, 0.8), (0.5, 0.84)), now=lambda: clock[0], sleep=sleep)
    assert clock[0] == 0
    v7.pace(limits(log, (0.5, 0.8), (0.8, 0.84)), now=lambda: clock[0], sleep=sleep)
    assert clock[0] >= 1120
    with pytest.raises(ValueError, match="Weekly"):
        v7.pace(limits(log, (0.1, 0.88), (0.2, 0.93)), now=lambda: 0, sleep=sleep)
    with pytest.raises(ValueError, match="unknown"):
        v7.pace(limits(log), now=lambda: 0, sleep=sleep)


def wakeup_events(folder: Path, session: str) -> list[Row]:
    """The extra events seen when the CLI stops a timed-out command at the end."""
    return [
        dict(
            type="system",
            subtype="task_updated",
            session_id=session,
            task_id="slow",
            patch=dict(is_backgrounded=True),
        ),
        dict(
            type="system",
            subtype="task_notification",
            session_id=session,
            task_id="slow",
            status="stopped",
        ),
        dict(type="system", subtype="init", session_id=session, cwd=str(folder)),
        dict(type="result", session_id=session, subtype="success"),
    ]


def make_transcript(
    tmp_path: Path,
    change: Callable[[list[Row]], list[Row]] = lambda events: events,
) -> tuple[Path, Path]:
    folder, log = tmp_path / "pack", tmp_path / "log"
    digest = make_pack(folder, "x")
    log.mkdir()
    fake_session(folder, log, digest, "s")
    path = log / "session.jsonl"
    events = [json.loads(x) for x in path.read_text(encoding="utf8").splitlines()]
    events = change(events + wakeup_events(folder, "s"))
    path.write_text("\n".join(map(json.dumps, events)), encoding="utf8")
    return path, folder


def test_audit_accepts_only_a_stopped_background_task_wakeup(tmp_path: Path) -> None:
    report = v7.audit(*make_transcript(tmp_path), "s")
    assert report["flags"] == [] and report["stopped_background_tasks"] == 1


def edit(index: int, **values: Any) -> Callable[[list[Row]], list[Row]]:
    def change(events: list[Row]) -> list[Row]:
        events[index].update(values)
        return events

    return change


def unsuccessful_write(events: list[Row]) -> list[Row]:
    for e in events:
        for part in (e.get("message") or {}).get("content", []):
            if part.get("type") == "tool_result" and part["tool_use_id"] == "42":
                part["is_error"] = True
    return events


@pytest.mark.parametrize(
    "change",
    [
        lambda e: e[:-4] + e[-2:],  # no background task
        lambda e: e[:-3] + e[-2:],  # never stopped
        edit(-3, task_id="another"),
        edit(-3, status="completed"),
        edit(-2, cwd="elsewhere"),
        edit(-2, session_id="other"),
        edit(-2, mcp_servers=["x"]),
        lambda e: e[:-5] + e[-4:],  # no first result
        edit(-5, is_error=True),
        unsuccessful_write,
        lambda e: e + e[-2:],  # a third init
    ],
)
def test_audit_still_refuses_other_repeated_inits(
    tmp_path: Path, change: Callable[[list[Row]], list[Row]]
) -> None:
    with pytest.raises(ValueError, match="Multiple init"):
        v7.audit(*make_transcript(tmp_path, change), "s")


def test_audit_flags_late_tools_and_needs_the_last_result(tmp_path: Path) -> None:
    call = dict(
        type="assistant",
        message=dict(
            content=[
                dict(
                    type="tool_use",
                    id="late",
                    name="Bash",
                    input=dict(command="python -c 1"),
                )
            ]
        ),
    )
    (tmp_path / "a").mkdir()
    path, folder = make_transcript(tmp_path / "a", lambda e: [*e[:-1], call, e[-1]])
    assert v7.audit(path, folder, "s")["flags"] == ["tool call after the review ended"]
    (tmp_path / "b").mkdir()
    path, folder = make_transcript(tmp_path / "b", lambda e: e[:-1])
    with pytest.raises(ValueError, match="Incomplete"):
        v7.audit(path, folder, "s")
    (tmp_path / "c").mkdir()
    path, folder = make_transcript(tmp_path / "c", lambda e: [*e, e[-1]])
    with pytest.raises(ValueError, match="Multiple results"):
        v7.audit(path, folder, "s")


def interrupted(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Row, Path, Path, list[str]]:
    """One finished first attempt that the operator audit has not accepted."""
    root = tmp_path / "dataset" / "phase8a"
    packs = root / "validation" / "inventory" / "packs"
    manifests = {n: make_pack(packs / n, n) for n in v7.protocol.PACKS}
    plan = dict(inventory="inventory", manifests=manifests)
    logs = root.parent / "phase8b" / "operator"
    log = logs / "V7-01"
    log.mkdir(parents=True)
    digest, copy = manifests["V7-01"], "Radar-" + "a" * 24
    v7.record(logs / "protocol.json", dict(seal=v7.SEAL, manifests=manifests))
    v7.record(log / "start.json", dict(session="s", copy=copy, manifest=digest))
    v7.record(log / "exit.json", dict(exit_code=0))
    dest = tmp_path / copy
    v7.stage(packs / "V7-01", dest, digest)
    fake_session(dest, log, digest, "s")
    with (log / "session.jsonl").open("a", encoding="utf8") as stream:
        for event in wakeup_events(dest, "s"):
            stream.write("\n" + json.dumps(event))
    pin = dict(
        session="s",
        review=v7.sha256_file(dest / "review.json"),
        transcript=v7.sha256_file(log / "session.jsonl"),
    )
    monkeypatch.setattr(v7, "PRESERVED", {"V7-01": pin})
    monkeypatch.setattr(v7, "check_cli", lambda: None)
    monkeypatch.setattr(v7, "pace", lambda previous: None)
    started = []

    def launch(folder: Path, log: Path, digest: str, session: str) -> int:
        started.append(log.name)
        return fake_session(folder, log, digest, session)

    monkeypatch.setattr(v7, "launch", launch)
    return root, plan, logs, dest, started


def test_resume_keeps_the_first_return_and_runs_only_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, plan, logs, dest, started = interrupted(tmp_path, monkeypatch)
    before = (dest / "review.json").read_bytes()

    def limit(previous: Path) -> None:
        if previous.parent.name == "V7-02":
            raise ValueError("Weekly")

    monkeypatch.setattr(v7, "pace", limit)
    with pytest.raises(ValueError, match="Weekly"):
        v7.run(root, plan, resume=True)
    assert started == ["V7-02"]
    monkeypatch.setattr(v7, "pace", lambda previous: None)
    v7.run(root, plan, resume=True)
    assert started == ["V7-02", "V7-03", "V7-04"]
    assert (dest / "review.json").read_bytes() == before
    pins = v7.protocol.read(logs / "handoff.json")["review_sha256"]
    assert pins["V7-01"] == v7.PRESERVED["V7-01"]["review"]
    with pytest.raises(ValueError, match="already completed"):
        v7.run(root, plan, resume=True)


def test_resume_refuses_changed_or_unfinished_attempts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, plan, logs, dest, started = interrupted(tmp_path, monkeypatch)
    other = logs / "V7-02"
    other.mkdir()
    with pytest.raises(ValueError, match="Unexplained"):
        v7.run(root, plan, resume=True)
    v7.record(
        other / "start.json",
        dict(
            session="t",
            copy="Radar-" + "b" * 24,
            manifest=plan["manifests"]["V7-02"],
        ),
    )
    with pytest.raises(ValueError, match="V7-02 started without completing"):
        v7.run(root, plan, resume=True)
    with (logs / "V7-01" / "session.jsonl").open("a") as stream:
        stream.write("\n")
    with pytest.raises(ValueError, match="V7-01 no longer matches"):
        v7.run(root, plan, resume=True)
    assert started == []


def test_resume_accepts_only_the_pinned_first_return(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, plan, logs, dest, started = interrupted(tmp_path, monkeypatch)
    v7.PRESERVED["V7-01"]["review"] = "0" * 64
    with pytest.raises(ValueError, match="V7-01 started without completing"):
        v7.run(root, plan, resume=True)
    assert started == [] and not (logs / "V7-01" / "audit.json").exists()


def returned(content: Any, **result: Any) -> Callable[[list[Row]], list[Row]]:
    """Replace what the numerical command sent back to the reviewer."""

    def change(events: list[Row]) -> list[Row]:
        for e in events:
            for part in (e.get("message") or {}).get("content", []):
                if part.get("type") == "tool_result" and part["tool_use_id"] == "41":
                    part.update(content=content, **result)
        return events

    return change


LEAK = (
    "Command moved to the background. Output is being written to: "
    r"G:\My Drive\TritonEye Dataset\phase8b\operator\V7-01\tmp\out.txt"
)
EXPOSED = "unexpected context in tool output"


@pytest.mark.parametrize(
    "change",
    [
        returned(LEAK),
        returned([dict(type="text", text="ok"), dict(type="text", text=LEAK)]),
        returned(LEAK.replace("\\", "\\\\")),
        returned("/g/My Drive/elsewhere/notes.txt"),
        returned("see https://example.org"),
        returned("loaded AGENTS.md"),
        returned("private.json"),
        returned("predictions/01-0.json"),
        returned("pack V7-03"),
        lambda e: [
            *e[:-4],
            dict(type="user", message=dict(content=LEAK)),
            *e[-4:],
        ],
        edit(-3, output_file=LEAK),
    ],
)
def test_audit_flags_context_returned_to_the_reviewer(
    tmp_path: Path, change: Callable[[list[Row]], list[Row]]
) -> None:
    """Every tool input is clean. Only returned text or a CLI notice leaks."""
    report = v7.audit(*make_transcript(tmp_path, change), "s")
    assert report["flags"] == [EXPOSED]
    assert report["exposures"] and "example.org" not in json.dumps(report)


def test_audit_flags_context_in_a_failed_command(tmp_path: Path) -> None:
    report = v7.audit(*make_transcript(tmp_path, returned(LEAK, is_error=True)), "s")
    assert EXPOSED in report["flags"] and len(report["exposures"]) == 1


def test_output_audit_reports_event_and_terms_without_quoting(tmp_path: Path) -> None:
    secret = "Probable vessel at 10,20 "
    path, folder = make_transcript(tmp_path, returned(secret + LEAK))
    report = v7.audit(path, folder, "s")
    lines = path.read_text(encoding="utf8").splitlines()
    event = report["exposures"][0]
    assert "Probable vessel" in lines[event["event"]]
    assert {"triton", "phase8", "operator", "v7-01"} < set(event["terms"])
    assert "path outside the pack" in event["terms"]
    assert "Probable" not in json.dumps(report)


def test_output_audit_allows_ordinary_review_text() -> None:
    clean = Path("G:/My Drive/Radar-0a1b")
    ordinary = [
        rf"{clean}\A01.npy",
        "/g/My Drive/Radar-0a1b/A01.png",
        r'File "C:\Program Files\Python314\Lib\json\__init__.py", line 3',
        "HH:\n -18.5 dB, ratio 3/4, V7 at [103,481], operator error, phase 2",
        dict(type="image", source=dict(type="base64", data="https://V7-01/")),
    ]
    assert v7.exposed(ordinary, clean) == []
    for sibling in ("Radar-0a1b-old/review.json", "Radar-0a1bc/A01.npy", "x"):
        outside = f"G:/My Drive/{sibling}"
        assert v7.exposed(outside, clean) == ["path outside the pack"]


def test_run_stops_on_returned_context(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = tmp_path / "dataset" / "phase8a"
    packs = root / "validation" / "inventory" / "packs"
    manifests = {n: make_pack(packs / n, n) for n in v7.protocol.PACKS}
    started = []

    def launch(folder: Path, log: Path, digest: str, session: str) -> int:
        started.append(log.name)
        fake_session(folder, log, digest, session)
        path = log / "session.jsonl"
        events = [json.loads(x) for x in path.read_text(encoding="utf8").splitlines()]
        path.write_text(
            "\n".join(map(json.dumps, returned(LEAK)(events))), encoding="utf8"
        )
        return 0

    monkeypatch.setattr(v7, "check_cli", lambda: None)
    monkeypatch.setattr(v7, "launch", launch)
    with pytest.raises(ValueError, match="requires investigation"):
        v7.run(root, dict(inventory="inventory", manifests=manifests))
    logs = root.parent / "phase8b" / "operator"
    assert started == ["V7-01"] and not (logs / "handoff.json").exists()
    assert v7.protocol.read(logs / "V7-01" / "audit.json")["flags"] == [EXPOSED]
    assert not (logs / "V7-01" / "complete.json").exists()


def test_library_tracebacks_do_not_identify_the_project(tmp_path: Path) -> None:
    """A NumPy error shows the reviewer where the library lives."""
    if not all(Path(d).is_dir() for d in v7.cli.DEPS):
        pytest.skip("Reviewer libraries are not installed")
    clean = Path("G:/My Drive/Radar-0a1b")
    done = v7.subprocess.run(
        [
            str(v7.cli.PYTHON / "python.exe"),
            "-c",
            "import scipy, numpy as np; np.zeros(0).max()",
        ],
        cwd=tmp_path,
        env=v7.cli.environment(tmp_path),
        capture_output=True,
        text=True,
    )
    assert "ValueError" in done.stderr and "numpy" in done.stderr
    assert not v7.CONTEXT.search(done.stderr.replace("\\", "/"))
    assert v7.exposed(done.stderr, clean) == []
    for outside in (
        "D:/pylib-old/numpy/x.py",
        "D:/workspace/triton-phase1-deps/cp314/numpy/x.py",
        "D:/other/x.py",
    ):
        assert "path outside the pack" in v7.exposed(outside, clean)
