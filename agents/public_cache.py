"""Small, append-only cache for public PANGAEA tables and Copernicus metadata."""

import hashlib
import json
import os
import re
import tempfile
import time
from contextlib import closing
from datetime import UTC, datetime
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from typing import Any
from urllib.parse import parse_qsl, urljoin, urlsplit

_LIMIT = 8 * 1024 * 1024
_DOIS = {
    f"https://doi.pangaea.de/10.1594/PANGAEA.{number}?format={mode}"
    for number in (967497, 987138, 993376)
    for mode in ("textfile", "html&full=yes")
}
_CATALOGUE = "https://catalogue.dataspace.copernicus.eu/odata/v1/Products?"
_KEYS = {
    "$filter",
    "$top",
    "$skip",
    "$count",
    "$orderby",
    "$expand",
    "$select",
    "$skiptoken",
}


class PublicCacheError(ValueError):
    """The request or existing evidence could not be verified."""


def _validate(url: str) -> None:
    if url in _DOIS:
        return
    if (
        url.startswith(_CATALOGUE)
        and len(url) <= 32768
        and re.fullmatch(r"[!-~]+", url)
        and "#" not in url
        and "\\" not in url
    ):
        try:
            pairs = parse_qsl(
                urlsplit(url).query, strict_parsing=True, keep_blank_values=True
            )
        except ValueError:
            pairs = []
        if pairs and all(key in _KEYS and value for key, value in pairs):
            return
    raise PublicCacheError("URL outside approved public metadata endpoints")


def _digest(body: bytes) -> str:
    return hashlib.sha256(body).hexdigest()


def read_metadata(path: Path, limit: int = _LIMIT) -> bytes:
    if not path.is_file() or path.is_symlink():
        raise PublicCacheError("Missing or unsafe metadata file")
    with path.open("rb") as stream:
        body = stream.read(limit + 1)
    if not body or len(body) > limit:
        raise PublicCacheError("Empty or oversized metadata file")
    return body


def publish_once(path: Path, data: bytes) -> None:
    """Publish a fully written file exclusively, including across racing writers."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, name = tempfile.mkstemp(dir=path.parent)
    tmp = Path(name)
    try:
        with os.fdopen(fd, "wb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        try:
            # Windows rename refuses existing files. POSIX rename replaces them.
            if os.name == "nt":
                os.rename(tmp, path)
            else:
                os.link(tmp, path)
        except FileExistsError:
            if read_metadata(path) != data:
                raise PublicCacheError("Conflicting immutable cache entry")
    finally:
        tmp.unlink(missing_ok=True)


def _name(stamp: datetime, data: bytes) -> str:
    # Shorten receipt and URL identifiers for Windows. The full URL and
    # the full SHA-256 of the response are always checked on lookup.
    micros = int(stamp.timestamp() * 1_000_000)
    return f"{micros:014x}_{_digest(data)[:24]}.json"


class PublicCache:
    """Fetch verified bytes and record the receipt used by each successful call."""

    def __init__(
        self, root: Path, *, offline: bool = False, refresh: bool = False
    ) -> None:
        if offline and refresh:
            raise PublicCacheError("Offline mode cannot refresh public requests")
        self.root = root
        self.offline = offline
        self.refresh = refresh
        self.receipts: list[dict[str, Any]] = []
        self._next_request = 0.0

    def _download(self, url: str) -> bytes:
        for attempt in range(3):
            delay = self._next_request - time.monotonic()
            if delay > 0:
                time.sleep(delay)
            self._next_request = time.monotonic() + 0.75
            parts = urlsplit(url)
            try:
                # Catalogue interval queries can take over a minute.
                timeout = 120 if url.startswith(_CATALOGUE) else 20
                with closing(HTTPSConnection(parts.netloc, timeout=timeout)) as conn:
                    conn.request(
                        "GET",
                        f"{parts.path}?{parts.query}",
                        headers={"User-Agent": "TritonEye/public-metadata"},
                    )
                    with conn.getresponse() as response:
                        code = response.status
                        if code in {301, 302, 303, 307, 308}:
                            location = response.getheader("Location")
                            if not location:
                                raise PublicCacheError("Missing redirect location")
                            target = urljoin(url, location)
                            _validate(target)
                            dest = urlsplit(target)
                            if (
                                dest.netloc != parts.netloc
                                or dest.path != parts.path
                                or parse_qsl(dest.query) != parse_qsl(parts.query)
                            ):
                                raise PublicCacheError("Unexpected metadata redirect")
                            url = target
                            continue
                        if code == 200:
                            data = response.read(_LIMIT + 1)
                            length = response.getheader("Content-Length")
                            if (
                                not data
                                or len(data) > _LIMIT
                                or (length is not None and length != str(len(data)))
                            ):
                                raise PublicCacheError(
                                    "Empty, truncated or oversized metadata response"
                                )
                            return data
                        if attempt == 2 or (code != 429 and not 500 <= code < 600):
                            raise PublicCacheError(f"Public metadata HTTP {code}")
            except PublicCacheError:
                raise
            except (OSError, HTTPException, ValueError) as exc:
                raise PublicCacheError(
                    f"Public metadata request failed ({type(exc).__name__})"
                ) from None
            time.sleep(2**attempt)
        raise PublicCacheError("Too many public metadata redirects")

    def _lookup(self, url: str, folder: Path) -> tuple[bytes, dict[str, Any]] | None:
        try:
            latest = max(
                (p for p in folder.iterdir() if p.suffix == ".json"), default=None
            )
        except FileNotFoundError:
            return None
        if latest is None:
            return None
        data = read_metadata(latest, 65536)
        try:
            receipt = json.loads(data)
            stamp = datetime.fromisoformat(receipt["retrieved_at"])
            digest = receipt["sha256"]
            if (
                latest.name != _name(stamp, data)
                or receipt["url"] != url
                or receipt["method"] not in {"download", "import_file"}
                or not re.fullmatch("[0-9a-f]{64}", digest)
            ):
                raise ValueError
            body = read_metadata(self.root / "bodies" / f"{digest}.bin")
            if len(body) != receipt["bytes"] or _digest(body) != digest:
                raise ValueError
        except (KeyError, TypeError, ValueError, RecursionError):
            raise PublicCacheError("Corrupt public cache receipt or body") from None
        return body, receipt

    def _get(self, url: str, source: Path | None) -> bytes:
        _validate(url)
        folder = self.root / "requests" / _digest(url.encode())[:24]
        existing = self._lookup(url, folder)
        if existing is not None and source is None and not self.refresh:
            body, receipt = existing
            self.receipts.append(receipt)
            return body
        if source is not None:
            body = read_metadata(source)
        elif self.offline:
            raise PublicCacheError("Public metadata cache miss in offline mode")
        else:
            body = self._download(url)
        digest = _digest(body)
        stamp = datetime.now(UTC)
        receipt = {
            "url": url,
            "sha256": digest,
            "bytes": len(body),
            "retrieved_at": stamp.isoformat(),
            "method": "import_file" if source is not None else "download",
        }
        data = json.dumps(receipt, sort_keys=True).encode()
        publish_once(self.root / "bodies" / f"{digest}.bin", body)
        publish_once(folder / _name(stamp, data), data)
        self.receipts.append(receipt)
        return body

    def fetch(self, url: str) -> bytes:
        return self._get(url, None)

    def import_file(self, url: str, path: Path) -> bytes:
        """Import a user-supplied download without claiming a network retrieval."""
        return self._get(url, path)
