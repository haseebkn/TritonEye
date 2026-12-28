"""Create-only publication for records above the shared 8 MiB metadata limit.

`public_cache.publish_once` compares an existing file through an 8 MiB reader,
so a larger record could be published once but never confirmed again. That
module is frozen by the Phase 8B protocol. This one keeps its atomic creation
and adds a comparison bounded by an explicit limit for one record.
"""

import contextlib
import os
from pathlib import Path

from agents.public_cache import PublicCacheError, publish_once

_BLOCK = 1024**2


def _direct(path: Path) -> None:
    # A link or junction at any level could move the evidence elsewhere. Do not
    # compare with `resolve()`: on Windows it returns another spelling when a
    # racing writer creates the file meanwhile, which looks like a redirect.
    full = Path(os.path.abspath(path))
    if any(p.is_symlink() or p.is_junction() for p in (full, *full.parents)):
        raise PublicCacheError("Redirected publication path")


def _same(path: Path, data: bytes) -> bool:
    """Compare in blocks. A second full copy is never held in memory."""
    if not path.is_file():
        return False
    view = memoryview(data)
    with path.open("rb") as stream:
        if os.fstat(stream.fileno()).st_size != len(data):
            return False
        return all(
            stream.read(_BLOCK) == view[start : start + _BLOCK]
            for start in range(0, len(data), _BLOCK)
        )


def publish_bounded(path: Path, data: bytes, limit: int) -> None:
    """Create the file, or confirm that it already holds exactly these bytes."""
    if not 0 < len(data) <= limit:
        raise PublicCacheError("Record is empty or above its size limit")
    _direct(path)
    if not os.path.lexists(path):
        # A racing writer can win here. Creation never replaces its file, and
        # the comparison below decides whether both wrote the same record.
        with contextlib.suppress(PublicCacheError):
            publish_once(path, data)
    _direct(path)
    if not _same(path, data):
        raise PublicCacheError("Conflicting immutable publication")
