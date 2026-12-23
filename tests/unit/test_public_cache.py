"""Metadata cache tests with no network access."""

import hashlib
import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from agents import public_cache
from agents.public_cache import PublicCache, PublicCacheError

DOI = "https://doi.pangaea.de/10.1594/PANGAEA.987138?format=textfile"
QUERY = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?%24top=1"


@pytest.fixture(autouse=True)
def network(monkeypatch: pytest.MonkeyPatch) -> MagicMock:
    client = MagicMock()
    monkeypatch.setattr(public_cache, "HTTPSConnection", client)
    return client


def reply(code: int = 200, data: bytes = b"rows", **headers: str) -> MagicMock:
    response = MagicMock(status=code)
    response.__enter__.return_value = response
    response.read.side_effect = lambda limit: data[:limit]
    response.getheader.side_effect = headers.get
    return response


def test_fetch_and_reuse(tmp_path: Path, network: MagicMock) -> None:
    network.return_value.getresponse.return_value = reply()
    cache = PublicCache(tmp_path)
    assert cache.fetch(DOI) == cache.fetch(DOI) == b"rows"
    offline = PublicCache(tmp_path, offline=True)
    assert offline.fetch(DOI) == b"rows"
    assert network.call_count == 1
    assert cache.receipts == offline.receipts * 2
    receipt = offline.receipts[0]
    assert receipt["url"] == DOI
    assert receipt["sha256"] == hashlib.sha256(b"rows").hexdigest()
    assert receipt["bytes"] == 4
    assert receipt["method"] == "download"
    with pytest.raises(PublicCacheError, match="offline"):
        offline.fetch(QUERY)
    with pytest.raises(PublicCacheError, match="Offline"):
        PublicCache(tmp_path, refresh=True, offline=True)
    assert network.call_count == 1


def test_seed_and_refresh(tmp_path: Path, network: MagicMock) -> None:
    local = tmp_path / "table.tsv"
    local.write_bytes(b"observations")
    cache = PublicCache(tmp_path, offline=True)
    assert cache.import_file(DOI, local) == cache.fetch(DOI) == b"observations"
    network.assert_not_called()
    old = next(tmp_path.rglob("*.json"))
    receipt = old.read_bytes()
    assert json.loads(receipt)["method"] == "import_file"
    network.return_value.getresponse.return_value = reply()
    assert PublicCache(tmp_path, refresh=True).fetch(DOI) == b"rows"
    assert old.read_bytes() == receipt
    assert cache.fetch(DOI) == b"rows"
    assert len(list(tmp_path.rglob("*.bin"))) == 2
    assert len(list(tmp_path.rglob("*.json"))) == 2
    cache.import_file(QUERY, local)
    assert len(list(tmp_path.rglob("*.bin"))) == 2


@pytest.mark.parametrize("suffix", [".json", ".bin"])
def test_corruption(tmp_path: Path, network: MagicMock, suffix: str) -> None:
    network.return_value.getresponse.return_value = reply()
    PublicCache(tmp_path).fetch(DOI)
    path = next(tmp_path.rglob("*" + suffix))
    path.write_bytes(b"oops")
    for refresh in (False, True):
        with pytest.raises(PublicCacheError, match="Corrupt"):
            PublicCache(tmp_path, refresh=refresh).fetch(DOI)
    assert network.call_count == 1
    assert path.read_bytes() == b"oops"


@pytest.mark.parametrize(
    "url",
    [
        DOI.replace("https", "http"),
        DOI.replace("doi.", "a@doi."),
        DOI.replace("987138", "123456"),
        QUERY.replace(".eu/", ".eu.evil/"),
        QUERY.replace("Products", "Products/other"),
        QUERY + "&token=secret",
        QUERY + "#secret",
    ],
)
def test_disallowed_urls(tmp_path: Path, network: MagicMock, url: str) -> None:
    cache = PublicCache(tmp_path)
    with pytest.raises(PublicCacheError):
        cache.fetch(url)
    network.assert_not_called()
    network.return_value.getresponse.return_value = reply(302, Location=url)
    with pytest.raises(PublicCacheError):
        cache.fetch(DOI)
    assert network.call_count == 1
    assert not list(tmp_path.iterdir())


def test_retry_and_pacing(tmp_path: Path, network: MagicMock) -> None:
    network.return_value.getresponse.side_effect = [
        reply(429),
        reply(503),
        reply(),
        reply(),
    ]
    with patch.object(public_cache.time, "sleep") as delay:
        cache = PublicCache(tmp_path)
        assert cache.fetch(QUERY) == b"rows"
        assert cache.fetch(DOI) == b"rows"
        assert delay.call_count >= 3
    assert network.call_count == 4


def test_request_failure(tmp_path: Path, network: MagicMock) -> None:
    network.return_value.getresponse.return_value = reply(500)
    with (
        patch.object(public_cache.time, "sleep"),
        pytest.raises(PublicCacheError, match="HTTP 500"),
    ):
        PublicCache(tmp_path).fetch(QUERY)
    assert network.call_count == 3
    network.side_effect = TimeoutError("secret")
    with pytest.raises(PublicCacheError, match="TimeoutError") as failure:
        PublicCache(tmp_path).fetch(DOI)
    assert "secret" not in str(failure.value)
    assert not list(tmp_path.iterdir())


def test_failed_refresh_preserves_snapshot(tmp_path: Path, network: MagicMock) -> None:
    url = DOI.replace("textfile", "html&full=yes")
    network.return_value.getresponse.side_effect = [reply(), reply(data=b"new")]
    cache = PublicCache(tmp_path, refresh=True)
    assert cache.fetch(url) == b"rows"
    with patch.object(public_cache.os, "fsync", side_effect=OSError("disk full")):
        with pytest.raises(OSError, match="disk full"):
            cache.fetch(url)
    assert len(cache.receipts) == 1
    assert len(list((tmp_path / "bodies").iterdir())) == 1
    assert PublicCache(tmp_path, offline=True).fetch(url) == b"rows"


def test_large_import(tmp_path: Path, network: MagicMock) -> None:
    source = tmp_path / "download.txt"
    with source.open("wb") as handle:
        handle.truncate(8 * 1024 * 1024 + 1)
    with pytest.raises(PublicCacheError, match="oversized"):
        PublicCache(tmp_path).import_file(DOI, source)
    network.assert_not_called()
    assert not list(tmp_path.rglob("*.json"))


def test_size_and_truncation(
    tmp_path: Path, network: MagicMock, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(public_cache, "_LIMIT", 4)
    for response in [reply(data=b"abcde"), reply(**{"Content-Length": "80"})]:  # type: ignore[arg-type]
        network.return_value.getresponse.return_value = response
        with pytest.raises(PublicCacheError, match="truncated"):
            PublicCache(tmp_path).fetch(DOI)
        response.read.assert_called_once_with(5)
    assert not list(tmp_path.iterdir())
