"""Acquire only the pinned high-rate PANGAEA navigation releases."""

import hashlib
import os
import stat
import tempfile
import time as time
from collections.abc import Generator
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit

from agents.artifacts import sha256_file
from agents.ingest.storage import require_space
from agents.public_cache import PublicCacheError

_HOST = "download.pangaea.de"
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Archive:
    filename: str
    doi: str
    url: str
    size: int
    sha256: str


def _release(voyage: str, dataset: int, size: int, sha256: str) -> Archive:
    name = f"{voyage}_mastertrack.zip"
    return Archive(
        name,
        f"10.1594/PANGAEA.{dataset}",
        f"https://{_HOST}/dataset/{dataset}/files/{name}",
        size,
        sha256,
    )


# Locally measured byte counts and hashes of the original, unmodified ZIPs.
ARCHIVES = {
    "MSM123": _release(
        "MSM123",
        967498,
        127757853,
        "3d4e7a74b0fb9232ab8cf4c82855fa0eafb67e3a9b2962b14addd7b9073a2948",
    ),
    "M212": _release(
        "M212",
        987139,
        132205019,
        "bddfd45e0714fe7fbbdeca4e9f7f3b5ea2aaa2f1f5d2001144224837db3c121e",
    ),
    "M213": _release(
        "M213",
        993377,
        120679296,
        "7aedcd341e31d705ee85228007ab760e16d351758ed491b47e29e28429c7cb57",
    ),
}


def _verify(path: Path, release: Archive) -> None:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != release.size:
        raise PublicCacheError(f"Invalid mastertrack file or size: {path.name}")
    if sha256_file(path) != release.sha256:
        raise PublicCacheError(f"Mastertrack SHA-256 mismatch: {path.name}")


def _download(release: Archive) -> Generator[bytes, None, None]:
    """Read at most one extra byte. Reject all redirects."""
    for attempt in range(3):
        try:
            with closing(HTTPSConnection(_HOST, timeout=60)) as conn:
                conn.request(
                    "GET",
                    urlsplit(release.url).path,
                    headers={"User-Agent": "TritonEye/public-navigation"},
                )
                with conn.getresponse() as response:
                    code = response.status
                    if code == 200:
                        declared = response.getheader("Content-Length")
                        if declared is not None and declared != str(release.size):
                            raise PublicCacheError("Unexpected mastertrack size")
                        remaining = release.size
                        while chunk := response.read(min(_CHUNK, remaining + 1)):
                            remaining -= len(chunk)
                            if remaining < 0:
                                raise PublicCacheError("Oversized mastertrack archive")
                            yield chunk
                        if remaining:
                            raise PublicCacheError("Truncated mastertrack archive")
                        return
                    if attempt == 2 or (code != 429 and not 500 <= code < 600):
                        raise PublicCacheError(f"Mastertrack HTTP {code}")
        except (OSError, HTTPException) as exc:
            raise PublicCacheError(
                f"Mastertrack request failed ({type(exc).__name__})"
            ) from None
        time.sleep(2**attempt)


def ensure_archive(voyage: str, folder: Path, *, offline: bool = True) -> Path:
    """Validate local evidence in place, downloading a missing ZIP only on opt-in."""
    if voyage not in ARCHIVES:
        raise PublicCacheError("Unknown mastertrack voyage")
    release = ARCHIVES[voyage]
    path = folder / release.filename
    try:
        _verify(path, release)
        return path
    except FileNotFoundError:
        if offline:
            raise PublicCacheError(
                f"Missing offline mastertrack: {path.name}"
            ) from None

    folder.mkdir(parents=True, exist_ok=True)
    require_space(folder, release.size, phase="PANGAEA mastertrack download")
    fd, name = tempfile.mkstemp(dir=folder, suffix=".part")
    staged = Path(name)
    try:
        with os.fdopen(fd, "wb") as output, closing(_download(release)) as chunks:
            digest = hashlib.sha256()
            for chunk in chunks:
                output.write(chunk)
                digest.update(chunk)
            if digest.hexdigest() != release.sha256:
                raise PublicCacheError(f"Mastertrack SHA-256 mismatch: {path.name}")
            output.flush()
            os.fsync(output.fileno())
        try:
            # Exclusive publication, even if another process finished first.
            if os.name == "nt":
                os.rename(staged, path)
            else:
                os.link(staged, path)
        except FileExistsError:
            _verify(path, release)
    finally:
        staged.unlink(missing_ok=True)
    return path
