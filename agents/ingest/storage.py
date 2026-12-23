"""Local storage checks for acquisition, shared with the pipeline and watcher."""

import errno
import shutil as shutil
from collections.abc import Iterable
from pathlib import Path
from zipfile import ZipFile

STORAGE_BLOCKED_EXIT = 75
STORAGE_MARGIN_BYTES = 512 * 1024**2
_RECHECK_BYTES = 64 * 1024**2


class StorageBlockedError(RuntimeError):
    """An acquisition may be retried after local storage becomes available."""


def is_storage_error(exc: BaseException) -> bool:
    """Classify only a known shortage, never permissions or generic I/O errors."""
    return isinstance(exc, StorageBlockedError) or (
        isinstance(exc, OSError)
        and (
            exc.errno == errno.ENOSPC
            or (hasattr(errno, "EDQUOT") and exc.errno == errno.EDQUOT)
            or getattr(exc, "winerror", None) in (39, 112)
        )
    )


def require_space(path: str | Path, additional_bytes: int, *, phase: str) -> None:
    """Check the actual staging volume, reserving room for metadata and logs."""
    if additional_bytes < 0:
        raise ValueError("Expected a nonnegative storage requirement")
    required = additional_bytes + STORAGE_MARGIN_BYTES
    free = shutil.disk_usage(path).free
    if free < required:
        raise StorageBlockedError(
            f"Insufficient disk space for {phase} in {path}: "
            f"need {required} bytes including {STORAGE_MARGIN_BYTES} bytes "
            f"of reserve, have {free}. Free space or change storage and retry."
        )


def check_download_space(directory: str | Path, catalogue_size: object) -> int:
    """Estimate the ZIP plus its extracted copy before requesting the payload."""
    size = catalogue_size if type(catalogue_size) is int and catalogue_size > 0 else 0
    require_space(directory, 2 * size, phase="satellite download and extraction")
    return size


def write_download(
    path: Path,
    chunks: Iterable[bytes],
    content_length: str | None,
    catalogue_size: int,
) -> None:
    """Check the streamed response, including chunked downloads of unknown size."""
    declared = int(content_length) if content_length is not None else None
    if declared is not None and declared <= 0:
        raise ValueError("Invalid satellite archive Content-Length")
    size = max(catalogue_size, declared or 0)
    if size:
        require_space(path.parent, 2 * size, phase="satellite download and extraction")
    received = 0
    # Check periodically to catch concurrent disk use. If no size was published,
    # reserve a growing estimate for extraction until we can inspect the ZIP.
    next_check = _RECHECK_BYTES if size else 0
    with path.open("wb") as output:
        for chunk in chunks:
            end = received + len(chunk)
            if declared is not None and end > declared:
                raise RuntimeError("Satellite product exceeds declared length")
            if end > next_check or end > size:
                if end > size:
                    size = end + _RECHECK_BYTES
                require_space(
                    path.parent, 2 * size - received, phase="streaming satellite ZIP"
                )
                next_check = end + _RECHECK_BYTES
            output.write(chunk)
            received = end
    if not received or (declared is not None and received != declared):
        raise RuntimeError("Incomplete satellite product download")


def extract_download(archive: ZipFile, staging: Path) -> None:
    """The ZIP already occupies disk. Count every uncompressed member once."""
    root = staging.resolve()
    uncompressed = 0
    for member in archive.infolist():
        target = (root / member.filename).resolve()
        if not target.is_relative_to(root) or "\\" in member.filename:
            raise RuntimeError("Unsafe path in satellite product archive")
        uncompressed += member.file_size
    require_space(root, uncompressed, phase="satellite archive extraction")
    # CRC failures leave any partially extracted data in disposable staging.
    archive.extractall(root)
