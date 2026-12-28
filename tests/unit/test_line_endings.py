"""Evidence compared byte for byte must check out identically everywhere.

Each test builds a throwaway repository under the test directory, with system
and user Git settings disabled. The real repository and its settings are only
read. No Git history is needed, so shallow checkouts and exports work.
"""

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path
from typing import Any

import pytest

from agents import m184_station
from agents.artifacts import REPO_ROOT
from agents.public_cache import PublicCacheError, publish_once, read_metadata
from agents.public_navigation import _json

EVIDENCE = "docs/evidence/"
# Canonical size and SHA-256 of the committed LF content. These four files are
# read back byte for byte by the station check and three Phase 4 publishers.
PHASE4 = {
    EVIDENCE + "m184_station_20261212.json": 908,
    EVIDENCE + "hh_hv_phase4_20261212.json": 22869,
    EVIDENCE + "hh_hv_persistence_20261212.json": 3994,
    EVIDENCE + "hh_hv_berth_20261212.json": 1307,
}
# Older summaries that `publish_once` also compares byte for byte.
TRIAL = (
    EVIDENCE + "hh_hv_trial_20261212.json",
    EVIDENCE + "hh_hv_trial_fresh_20261212.json",
    EVIDENCE + "hh_hv_trial_return_20261212.json",
    EVIDENCE + "hh_hv_return_context_20261212.json",
)
PROTECTED = (
    EVIDENCE + "navigation_motion_20261212.json",
    EVIDENCE + "m184_validation_20261212.json",
    EVIDENCE + "phase7.json",
    EVIDENCE + "phase8b_preregistration.json",
    EVIDENCE + "phase8d_preregistration.json",
    EVIDENCE + "phase8d_agreement.json",
    "agents/phase8c.py",
)
# Compared as parsed JSON, so its line endings do not matter and have no rule.
PARSED = EVIDENCE + "collection_receipt_20261211.json"
EXACT = (*PHASE4, *TRIAL, *PROTECTED)
FROZEN_8C = "5800c37002413c12caa90537742837ac76ddf1132dad680ec4c4eabb44e5d4d3"


def _git(folder: Path, *args: str) -> bytes:
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("GIT_")},
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_CONFIG_GLOBAL": os.devnull,
    }
    return subprocess.run(
        ["git", *args], cwd=folder, env=env, check=True, stdout=subprocess.PIPE
    ).stdout


@pytest.fixture(scope="module")
def repository(tmp_path_factory: pytest.TempPathFactory) -> Path:
    if shutil.which("git") is None:
        pytest.skip("Git is not installed")
    if not (REPO_ROOT / ".gitattributes").is_file():
        pytest.skip("Not a source checkout: the image omits .gitattributes")
    folder = tmp_path_factory.mktemp("repository")
    _git(folder, "init", "-q")
    for name in (".gitattributes", *EXACT, PARSED):
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        # This checkout may hold CRLF text. The committed content is LF.
        body = (REPO_ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        target.write_bytes(body)
    _git(folder, "-c", "core.autocrlf=false", "add", ".")
    return folder


def _checkout(repository: Path, target: Path, *settings: str) -> Path:
    options = [part for item in settings for part in ("-c", item)]
    _git(repository, *options, "checkout-index", "-a", f"--prefix={target}/")
    return target


@pytest.fixture(params=["windows", "linux"])
def checkout(request: pytest.FixtureRequest, repository: Path, tmp_path: Path) -> Path:
    settings = {
        "windows": ("core.autocrlf=true", "core.eol=crlf"),
        "linux": ("core.autocrlf=false", "core.eol=lf"),
    }
    return _checkout(repository, tmp_path / "out", *settings[request.param])


@pytest.mark.parametrize("name", EXACT)
def test_checkout_equals_the_git_blob(
    repository: Path, checkout: Path, name: str
) -> None:
    blob = _git(repository, "cat-file", "blob", f":{name}")
    assert b"\r" not in blob
    assert (checkout / name).read_bytes() == blob
    if name in PHASE4:
        assert len(blob) == PHASE4[name]


def test_windows_settings_do_convert_unprotected_text(
    repository: Path, tmp_path: Path
) -> None:
    """Shows that the comparison above could fail in this environment."""
    out = _checkout(repository, tmp_path / "out", "core.autocrlf=true")
    assert b"\r\n" in (out / PARSED).read_bytes()


@pytest.mark.parametrize("name", EXACT)
def test_effective_attributes(repository: Path, name: str) -> None:
    found = _git(repository, "check-attr", "text", "eol", "--", name).decode()
    assert f"{name}: text: set" in found
    assert f"{name}: eol: lf" in found


@pytest.mark.parametrize("name", [*PHASE4, *TRIAL])
def test_repeat_publication_accepts_the_checkout(checkout: Path, name: str) -> None:
    path = checkout / name
    before = path.read_bytes()
    record = json.loads(before)
    publish_once(path, _json(record))
    assert path.read_bytes() == before
    with pytest.raises(PublicCacheError, match="Conflicting"):
        publish_once(path, _json({**record, "changed": True}))
    assert path.read_bytes() == before


def test_station_verification_accepts_the_checkout(
    checkout: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    path = checkout / EVIDENCE / "m184_station_20261212.json"
    record: dict[str, Any] = json.loads(path.read_bytes())
    monkeypatch.setattr(
        m184_station,
        "read_metadata",
        lambda p: read_metadata(p) if p == path else b"{}",  # No private station files.
    )
    monkeypatch.setattr(m184_station, "context", lambda *_: record)
    assert m184_station.main(["--verify", str(path)]) == 0
    record["changed"] = True
    assert m184_station.main(["--verify", str(path)]) == 1
    assert "Station context differs" in capsys.readouterr().err


def test_frozen_algorithm_hash_is_unchanged(checkout: Path) -> None:
    body = (checkout / "agents/phase8c.py").read_bytes()
    assert hashlib.sha256(body).hexdigest() == FROZEN_8C
