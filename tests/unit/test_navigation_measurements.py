"""Use only synthetic file bytes and a mock HTTPS client."""

import hashlib
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from unittest.mock import MagicMock

import pytest

from agents import navigation_measurements as source
from agents.ingest.storage import StorageBlockedError
from agents.public_cache import PublicCacheError

BODY = b"synthetic bytes"
ETAG = hashlib.md5(BODY, usedforsecurity=False).hexdigest()
SHA = hashlib.sha256(BODY).hexdigest()


@pytest.fixture(autouse=True)
def network(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    monkeypatch.setattr(source, "HTTPSConnection", client)
    monkeypatch.setattr(source, "require_space", MagicMock())
    monkeypatch.setattr(source.time, "sleep", MagicMock())
    return client


@pytest.fixture
def target(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    item = source.Measurement("iw-vv.tiff", len(BODY), ETAG, SHA)
    monkeypatch.setitem(source.MEASUREMENTS, "VV", item)
    monkeypatch.setattr(source, "_CHUNK", 4)
    return tmp_path / item.filename


def reply(data: bytes = BODY, status: int = 200, **kwargs: str) -> MagicMock:
    headers = {"ETag": f'"{ETAG}"', "Content-Length": str(len(BODY)), **kwargs}
    response = MagicMock(status=status)
    response.__enter__.return_value = response
    response.getheader.side_effect = headers.get
    response.read.side_effect = BytesIO(data).read
    return response


def test_pinned_measurements() -> None:
    expected = {
        "VH": (466792321, "9277f3e65706e2b24b752aeae00874f6"),
        "VV": (649407292, "38c41fdd84a033977b39551ed3b25471"),
    }
    assert source.MEASUREMENTS.keys() == expected.keys()
    for band, item in source.MEASUREMENTS.items():
        assert (item.size, item.etag) == expected[band]
        assert item.sha256 is not None and len(bytes.fromhex(item.sha256)) == 32
        assert item.url == (
            "https://sentinel-s1-l1c.s3.eu-central-1.amazonaws.com/GRD/2023/12/24/IW/DV/"
            "S1A_IW_GRDH_1SDV_20231224T212449_20231224T212517_051802_0641E5_A685/"
            f"measurement/iw-{band.lower()}.tiff"
        )


def test_offline_and_corruption(
    target: Path, network: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    for band in ("vv", "../VV", "HH"):
        with pytest.raises(PublicCacheError, match="pinned"):
            source.ensure_measurement(band, target.parent, offline=False)
    with pytest.raises(PublicCacheError, match="offline"):
        source.ensure_measurement("VV", target.parent)
    target.write_bytes(BODY)
    assert source.ensure_measurement("VV", target.parent) == (target, SHA)
    for body in (BODY[:-1], BODY[::-1]):
        target.write_bytes(body)
        with pytest.raises(PublicCacheError):
            source.ensure_measurement("VV", target.parent, offline=False)
        assert target.read_bytes() == body
    item = source.MEASUREMENTS["VV"]
    target.write_bytes(BODY)
    monkeypatch.setitem(source.MEASUREMENTS, "VV", replace(item, sha256="0" * 64))
    with pytest.raises(PublicCacheError, match="SHA-256"):
        source.ensure_measurement("VV", target.parent, offline=False)
    network.assert_not_called()


def test_opt_in(target: Path, network: MagicMock) -> None:
    response = reply()
    network.return_value.getresponse.side_effect = [reply(status=503), response]
    for _ in range(2):
        assert source.ensure_measurement("VV", target.parent, offline=False) == (
            target,
            SHA,
        )
    assert network.call_count == 2
    request = network.return_value.request.call_args
    assert request.args[0] == "GET"
    host = network.call_args.args[0]
    assert f"https://{host}{request.args[1]}" == source.MEASUREMENTS["VV"].url
    assert request.kwargs["headers"]["If-Match"] == f'"{ETAG}"'
    assert all(1 <= call.args[0] <= 4 for call in response.read.call_args_list)
    assert target.read_bytes() == BODY
    assert list(target.parent.iterdir()) == [target]


@pytest.mark.parametrize(
    ("data", "headers", "reason"),
    [
        (BODY[::-1], {}, "MD5"),
        (BODY + b"!", {}, "Oversized"),
        (BODY[:-1], {}, "Truncated"),
        (BODY, {"ETag": '"other"'}, "ETag"),
        (BODY, {"Content-Length": "1"}, "size"),
    ],
)
def test_failed_verification(
    target: Path, network: MagicMock, data: bytes, headers: dict[str, str], reason: str
) -> None:
    network.return_value.getresponse.return_value = reply(data, **headers)  # type: ignore[arg-type]
    with pytest.raises(PublicCacheError, match=reason):
        source.ensure_measurement("VV", target.parent, offline=False)
    assert not list(target.parent.iterdir())


@pytest.mark.parametrize(("status", "count"), [(302, 1), (412, 1), (429, 3)])
def test_http_rejection(
    target: Path, network: MagicMock, status: int, count: int
) -> None:
    network.return_value.getresponse.return_value = reply(status=status)
    with pytest.raises(PublicCacheError, match=f"HTTP {status}"):
        source.ensure_measurement("VV", target.parent, offline=False)
    assert network.call_count == count
    assert not list(target.parent.iterdir())


def test_network_interruption(target: Path, network: MagicMock) -> None:
    response = reply()
    response.read.side_effect = [BODY[:3], TimeoutError("private details")]
    network.return_value.getresponse.return_value = response
    with pytest.raises(PublicCacheError, match="TimeoutError") as error:
        source.ensure_measurement("VV", target.parent, offline=False)
    assert "private" not in str(error.value)
    assert not list(target.parent.iterdir())


def test_sha_without_external_pin(
    target: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    item = source.MEASUREMENTS["VV"]
    monkeypatch.setitem(source.MEASUREMENTS, "VV", replace(item, sha256=None))
    target.write_bytes(BODY)
    assert source.ensure_measurement("VV", target.parent) == (target, SHA)


def test_no_space(
    target: Path, network: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        source, "require_space", MagicMock(side_effect=StorageBlockedError("full"))
    )
    with pytest.raises(StorageBlockedError):
        source.ensure_measurement("VV", target.parent, offline=False)
    network.assert_not_called()
    assert not list(target.parent.iterdir())


def test_concurrent_writer(target: Path, network: MagicMock) -> None:
    def other_writer() -> MagicMock:
        target.write_bytes(b"unrelated")
        return reply()

    network.return_value.getresponse.side_effect = other_writer
    with pytest.raises(PublicCacheError):
        source.ensure_measurement("VV", target.parent, offline=False)
    assert target.read_bytes() == b"unrelated"
    assert list(target.parent.iterdir()) == [target]
