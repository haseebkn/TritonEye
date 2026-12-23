"""Verify the two pinned public Sentinel-1 measurements for the MSM123 crop.

Hashing works on opaque file bytes. Only the separate window reader decodes
pixels. The ETags here are single-part MD5 values specific to these two keys.
"""

import hashlib
import os
import stat
import tempfile
import time as time
from collections.abc import Callable
from contextlib import closing
from dataclasses import dataclass
from http.client import HTTPException, HTTPSConnection
from pathlib import Path
from socket import gaierror
from ssl import SSLError
from typing import BinaryIO

from agents.ingest.storage import require_space
from agents.public_cache import PublicCacheError

_HOST = "sentinel-s1-l1c.s3.eu-central-1.amazonaws.com"
_PREFIX = (
    "/GRD/2023/12/24/IW/DV/"
    "S1A_IW_GRDH_1SDV_20231224T212449_20231224T212517_051802_0641E5_A685/"
    "measurement/"
)
_CHUNK = 1024 * 1024


@dataclass(frozen=True)
class Measurement:
    filename: str
    size: int
    etag: str
    sha256: str | None = None

    @property
    def url(self) -> str:
        return f"https://{_HOST}{_PREFIX}{self.filename}"


MEASUREMENTS = {
    "VH": Measurement(
        "iw-vh.tiff",
        466792321,
        "9277f3e65706e2b24b752aeae00874f6",
        "e166116d51452b018718d79f80b762ebc6fc19d0fa6adf47692b00c40c778244",
    ),
    "VV": Measurement(
        "iw-vv.tiff",
        649407292,
        "38c41fdd84a033977b39551ed3b25471",
        "6785bd2af78529ade07ad87abffd478f95560cc63a6ef5def786fb590fb8d585",
    ),
}


def _verify(
    item: Measurement, read: Callable[[int], bytes], output: BinaryIO | None = None
) -> str:
    md5 = hashlib.md5(usedforsecurity=False)
    sha = hashlib.sha256()
    remaining = item.size
    while chunk := read(min(_CHUNK, remaining + 1)):
        remaining -= len(chunk)
        if remaining < 0:
            raise PublicCacheError("Oversized measurement")
        md5.update(chunk)
        sha.update(chunk)
        if output is not None:
            output.write(chunk)
    if remaining:
        raise PublicCacheError("Truncated measurement")
    if md5.hexdigest() != item.etag:
        raise PublicCacheError(f"Measurement MD5 mismatch for {item.filename}")
    actual = sha.hexdigest()
    if item.sha256 is not None and item.sha256 != actual:
        raise PublicCacheError(f"Measurement SHA-256 mismatch for {item.filename}")
    return actual


def _local(path: Path, item: Measurement) -> str:
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_size != item.size:
        raise PublicCacheError(f"Invalid measurement file or size for {item.filename}")
    with path.open("rb") as stream:
        return _verify(item, stream.read)


def _download(item: Measurement, output: BinaryIO) -> str:
    expected = f'"{item.etag}"'
    for attempt in range(3):
        try:
            with closing(HTTPSConnection(_HOST, timeout=120)) as conn:
                conn.request(
                    "GET",
                    _PREFIX + item.filename,
                    headers={
                        "If-Match": expected,
                        "User-Agent": "TritonEye/public-navigation",
                    },
                )
                with conn.getresponse() as response:
                    status = response.status
                    if status == 200:
                        if response.getheader("ETag") != expected:
                            raise PublicCacheError("Unexpected measurement ETag")
                        if response.getheader("Content-Length") != str(item.size):
                            raise PublicCacheError("Unexpected measurement size")
                        return _verify(item, response.read, output)
                    if status != 429 and not 500 <= status < 600:
                        raise PublicCacheError(f"Measurement HTTP {status}")
        except (
            HTTPException,
            ConnectionError,
            TimeoutError,
            SSLError,
            gaierror,
        ) as exc:
            raise PublicCacheError(
                f"Measurement request failed ({type(exc).__name__})"
            ) from None
        if attempt < 2:
            time.sleep(2**attempt)
    raise PublicCacheError(f"Measurement HTTP {status} after three attempts")


def ensure_measurement(
    band: str, folder: Path, *, offline: bool = True
) -> tuple[Path, str]:
    """Verify a local VV or VH file. Fetch a missing one only with explicit opt-in."""
    if band not in MEASUREMENTS:
        raise PublicCacheError("Expected a pinned VV or VH measurement")
    item = MEASUREMENTS[band]
    path = folder / item.filename
    try:
        return path, _local(path, item)
    except FileNotFoundError:
        if offline:
            raise PublicCacheError(
                f"Missing offline measurement {item.filename}"
            ) from None

    folder.mkdir(parents=True, exist_ok=True)
    require_space(folder, item.size, phase="Sentinel-1 measurement download")
    fd, name = tempfile.mkstemp(dir=folder, suffix=".part")
    staged = Path(name)
    try:
        with os.fdopen(fd, "wb") as output:
            actual = _download(item, output)
            output.flush()
            os.fsync(output.fileno())
        try:
            # Exclusive publication. POSIX rename would replace a concurrent file.
            if os.name == "nt":
                os.rename(staged, path)
            else:
                os.link(staged, path)
        except FileExistsError:
            if _local(path, item) != actual:
                raise PublicCacheError(
                    "Conflicting measurement already exists"
                ) from None
    finally:
        staged.unlink(missing_ok=True)
    return path, actual
