"""Immutable publication of records above the shared 8 MiB metadata limit.

Synthetic bytes only. The real Phase 4 record is never opened here.
"""

import importlib
import os
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest

from agents import bounded_publication as bounded
from agents import public_cache
from agents.public_cache import PublicCacheError

MIB = 1024**2
LIMIT = 32 * MIB
ACTUAL = 11_751_316  # Size of the private Phase 4 record.


@pytest.fixture
def path(tmp_path: Path) -> Path:
    return tmp_path.resolve() / "records" / "phase4.json"


def only_file(path: Path) -> bool:
    """No temporary file may outlive a publication, successful or not."""
    return [p.name for p in path.parent.iterdir()] == [path.name]


@pytest.mark.parametrize("size", [1, 8 * MIB, 8 * MIB + 1, ACTUAL, LIMIT])
def test_first_and_repeated_publication(path: Path, size: int) -> None:
    data = b"x" * size
    for _ in range(3):
        bounded.publish_bounded(path, data, LIMIT)
    assert path.stat().st_size == size
    assert path.read_bytes() == data
    assert only_file(path)


def test_repeat_leaves_the_file_untouched(path: Path) -> None:
    bounded.publish_bounded(path, b"x" * ACTUAL, LIMIT)
    before = path.stat()
    bounded.publish_bounded(path, b"x" * ACTUAL, LIMIT)
    after = path.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)


@pytest.mark.parametrize("size", [0, LIMIT + 1])
def test_empty_or_oversized_data_is_never_written(path: Path, size: int) -> None:
    with pytest.raises(PublicCacheError, match="size limit"):
        bounded.publish_bounded(path, b"x" * size, LIMIT)
    assert not path.parent.exists()


@pytest.mark.parametrize("position", [0, ACTUAL // 2, ACTUAL - 1])
def test_one_changed_byte_conflicts(path: Path, position: int) -> None:
    data = bytearray(b"x" * ACTUAL)
    bounded.publish_bounded(path, bytes(data), LIMIT)
    data[position] = ord("y")
    with pytest.raises(PublicCacheError, match="Conflicting"):
        bounded.publish_bounded(path, bytes(data), LIMIT)
    assert path.read_bytes() == b"x" * ACTUAL
    assert only_file(path)


@pytest.mark.parametrize("size", [0, 1, ACTUAL - 1, ACTUAL + 1, LIMIT + 1])
def test_truncated_or_extended_file_conflicts(path: Path, size: int) -> None:
    path.parent.mkdir()
    path.write_bytes(b"x" * size)
    with pytest.raises(PublicCacheError, match="Conflicting"):
        bounded.publish_bounded(path, b"x" * ACTUAL, LIMIT)
    assert path.stat().st_size == size


def test_directory_at_the_destination_conflicts(path: Path) -> None:
    path.mkdir(parents=True)
    with pytest.raises(PublicCacheError, match="Conflicting"):
        bounded.publish_bounded(path, b"x", LIMIT)
    assert not any(path.iterdir())


def _race(path: Path, bodies: list[bytes]) -> list[str]:
    start = Barrier(len(bodies))

    def publish(body: bytes) -> str:
        start.wait()
        try:
            bounded.publish_bounded(path, body, LIMIT)
        except PublicCacheError as error:
            return str(error)
        return "published"

    with ThreadPoolExecutor(len(bodies)) as pool:
        return list(pool.map(publish, bodies))


def test_concurrent_identical_publishers_all_succeed(path: Path) -> None:
    data = b"x" * (8 * MIB + 1)
    assert _race(path, [data] * 4) == ["published"] * 4
    assert path.read_bytes() == data
    assert only_file(path)


def test_concurrent_conflicting_publishers_have_one_winner(path: Path) -> None:
    bodies = [bytes([65 + i]) * (8 * MIB + 1) for i in range(4)]
    results = _race(path, bodies)
    winner = bodies.index(path.read_bytes())
    assert results[winner] == "published"
    assert all("Conflicting" in r for i, r in enumerate(results) if i != winner)
    assert only_file(path)


@pytest.mark.parametrize("same", [True, False])
def test_file_created_after_the_existence_check(
    path: Path, monkeypatch: pytest.MonkeyPatch, same: bool
) -> None:
    """The race above, made certain: creation itself must refuse to replace."""
    existing = b"x" * ACTUAL
    bounded.publish_bounded(path, existing, LIMIT)
    monkeypatch.setattr(os.path, "lexists", lambda _: False)
    if same:
        bounded.publish_bounded(path, existing, LIMIT)
    else:
        with pytest.raises(PublicCacheError, match="Conflicting"):
            bounded.publish_bounded(path, b"y" * ACTUAL, LIMIT)
    assert path.read_bytes() == existing
    assert only_file(path)


def _redirect(link: Path, target: Path, *, folder: bool) -> None:
    try:
        link.symlink_to(target, target_is_directory=folder)
    except OSError:
        if not folder:
            pytest.skip("Creating file links requires local privileges")
        importlib.import_module("_winapi").CreateJunction(str(target), str(link))


def test_redirected_folder_is_refused(path: Path) -> None:
    elsewhere = path.parent.with_name("elsewhere")
    elsewhere.mkdir()
    _redirect(path.parent, elsewhere, folder=True)
    with pytest.raises(PublicCacheError, match="Redirected"):
        bounded.publish_bounded(path, b"x", LIMIT)
    assert not any(elsewhere.iterdir())


@pytest.mark.parametrize("exists", [True, False])
def test_linked_file_is_refused(path: Path, exists: bool) -> None:
    path.parent.mkdir()
    other = path.with_name("other.json")
    if exists:
        other.write_bytes(b"x")
    _redirect(path, other, folder=False)
    with pytest.raises(PublicCacheError, match="Redirected"):
        bounded.publish_bounded(path, b"x", LIMIT)
    assert other.exists() is exists


def test_failed_write_leaves_nothing_behind(
    path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def full(_: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", full)
    with pytest.raises(OSError, match="No space"):
        bounded.publish_bounded(path, b"x" * ACTUAL, LIMIT)
    assert not any(path.parent.iterdir())


def test_shared_limit_is_not_raised(path: Path) -> None:
    assert public_cache._LIMIT == 8 * MIB
    public_cache.publish_once(path, b"x" * (8 * MIB + 1))
    with pytest.raises(PublicCacheError, match="oversized"):
        public_cache.publish_once(path, b"x" * (8 * MIB + 1))
