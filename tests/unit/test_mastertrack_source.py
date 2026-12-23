"""Pinned mastertrack releases, using little synthetic bodies and no network."""

import hashlib
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agents import mastertrack_source as source
from agents.public_cache import PublicCacheError

BODY = b"PK\x03\x04synthetic"


@pytest.fixture(autouse=True)
def network(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    monkeypatch.setattr(source, "HTTPSConnection", client)
    monkeypatch.setattr(source, "require_space", MagicMock())
    monkeypatch.setattr(source.time, "sleep", MagicMock())
    return client


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    archive = replace(
        source.ARCHIVES["M212"],
        size=len(BODY),
        sha256=hashlib.sha256(BODY).hexdigest(),
    )
    monkeypatch.setitem(source.ARCHIVES, "M212", archive)
    monkeypatch.setattr(source, "_CHUNK", 5)
    return tmp_path / archive.filename


def reply(data: bytes = BODY, code: int = 200, size: str | None = None) -> MagicMock:
    response = MagicMock(status=code)
    response.__enter__.return_value = response
    response.read.side_effect = BytesIO(data).read
    response.getheader.return_value = size
    return response


def test_release_list() -> None:
    expected = {
        "MSM123": (967498, 127757853),
        "M212": (987139, 132205019),
        "M213": (993377, 120679296),
    }
    assert source.ARCHIVES.keys() == expected.keys()
    for voyage, (number, size) in expected.items():
        release = source.ARCHIVES[voyage]
        assert release.doi == f"10.1594/PANGAEA.{number}"
        assert release.size == size
        assert len(bytes.fromhex(release.sha256)) == 32
        assert release.filename == f"{voyage}_mastertrack.zip"
        assert release.url == (
            f"https://download.pangaea.de/dataset/{number}/files/{release.filename}"
        )


def test_local_only(target: Path, network: MagicMock) -> None:
    with pytest.raises(PublicCacheError, match="Unknown"):
        source.ensure_archive("../M212", target.parent, offline=False)
    with pytest.raises(PublicCacheError, match="offline"):
        source.ensure_archive("M212", target.parent)
    target.write_bytes(BODY)
    assert source.ensure_archive("M212", target.parent) == target
    for data in (BODY[:-1], BODY[::-1]):
        target.write_bytes(data)
        with pytest.raises(PublicCacheError):
            source.ensure_archive("M212", target.parent, offline=False)
        assert target.read_bytes() == data
    network.assert_not_called()


def test_stream_and_reuse(target: Path, network: MagicMock) -> None:
    response = reply(size=str(len(BODY)))
    network.return_value.getresponse.return_value = response
    for _ in range(2):
        assert source.ensure_archive("M212", target.parent, offline=False) == target
    network.assert_called_once_with("download.pangaea.de", timeout=60)
    assert network.return_value.request.call_args.args == (
        "GET",
        "/dataset/987139/files/M212_mastertrack.zip",
    )
    assert len(response.read.call_args_list) > 2
    assert all(0 < call.args[0] <= 5 for call in response.read.call_args_list)
    assert target.read_bytes() == BODY
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize(
    ("data", "size", "message"),
    [
        (BODY, "999", "size"),
        (BODY[:-1], None, "Truncated"),
        (BODY + b"!", None, "Oversized"),
        (BODY[::-1], None, "SHA-256"),
    ],
)
def test_invalid_body(
    target: Path, network: MagicMock, data: bytes, size: str | None, message: str
) -> None:
    network.return_value.getresponse.return_value = reply(data, size=size)
    with pytest.raises(PublicCacheError, match=message):
        source.ensure_archive("M212", target.parent, offline=False)
    assert not list(target.parent.iterdir())


@pytest.mark.parametrize(("status", "calls"), [(302, 1), (429, 3), (503, 3)])
def test_http_failure(
    target: Path, network: MagicMock, status: int, calls: int
) -> None:
    network.return_value.getresponse.return_value = reply(code=status)
    with pytest.raises(PublicCacheError, match=f"HTTP {status}"):
        source.ensure_archive("M212", target.parent, offline=False)
    assert network.call_count == calls
    assert not list(target.parent.iterdir())


def test_interruption(target: Path, network: MagicMock) -> None:
    response = reply()
    response.read.side_effect = [BODY[:3], TimeoutError("private")]
    network.return_value.getresponse.return_value = response
    with pytest.raises(PublicCacheError, match="TimeoutError") as failure:
        source.ensure_archive("M212", target.parent, offline=False)
    assert "private" not in str(failure.value)
    assert not list(target.parent.iterdir())


def test_racing_writer(target: Path, network: MagicMock) -> None:
    def competing_response() -> MagicMock:
        target.write_bytes(b"existing")
        return reply()

    network.return_value.getresponse.side_effect = competing_response
    with pytest.raises(PublicCacheError):
        source.ensure_archive("M212", target.parent, offline=False)
    assert target.read_bytes() == b"existing"
    assert list(target.parent.iterdir()) == [target]
