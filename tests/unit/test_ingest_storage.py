"""Storage preflight is testable offline, without SAR dependencies or free GBs."""

import errno
import tempfile
import unittest
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

from agents.ingest import storage


def _capacity(available: int) -> SimpleNamespace:
    return SimpleNamespace(free=storage.STORAGE_MARGIN_BYTES + available)


class StorageTests(unittest.TestCase):
    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        self.part = self.directory / "satellite.zip.part"

    def test_shortage_is_not_confused_with_other_io_failures(self) -> None:
        self.assertTrue(
            storage.is_storage_error(storage.StorageBlockedError("staging"))
        )
        self.assertTrue(storage.is_storage_error(OSError(errno.ENOSPC, "full")))
        if hasattr(errno, "EDQUOT"):
            self.assertTrue(storage.is_storage_error(OSError(errno.EDQUOT, "quota")))
        for code in (39, 112):
            error = OSError("Windows disk full")
            setattr(error, "winerror", code)
            self.assertTrue(storage.is_storage_error(error))
        self.assertFalse(storage.is_storage_error(PermissionError("access denied")))
        self.assertFalse(storage.is_storage_error(OSError(errno.EIO, "read error")))
        self.assertFalse(storage.is_storage_error(ValueError("invalid metadata")))

    def test_download_budget_includes_archive_extraction_and_margin(self) -> None:
        with patch.object(
            storage.shutil, "disk_usage", side_effect=[_capacity(19), _capacity(20)]
        ) as usage:
            with self.assertRaisesRegex(storage.StorageBlockedError, "download"):
                storage.check_download_space(self.directory, 10)
            self.assertEqual(storage.check_download_space(self.directory, 10), 10)
            usage.assert_called_with(self.directory)

    def test_http_length_increase_blocks_before_first_write(self) -> None:
        with patch.object(storage.shutil, "disk_usage", return_value=_capacity(20)):
            with self.assertRaises(storage.StorageBlockedError):
                storage.write_download(self.part, [b"unused"], "11", 4)
        self.assertFalse(self.part.exists())

    def test_chunked_download_rechecks_free_space(self) -> None:
        with (
            patch.object(storage, "_RECHECK_BYTES", 4),
            patch.object(
                storage.shutil, "disk_usage", side_effect=[_capacity(32), _capacity(1)]
            ),
        ):
            with self.assertRaisesRegex(storage.StorageBlockedError, "streaming"):
                storage.write_download(self.part, [b"abc", b"def", b"ghi"], None, 0)
        self.assertEqual(self.part.read_bytes(), b"abcdef")

    def test_bad_length_is_a_transfer_failure(self) -> None:
        with patch.object(storage.shutil, "disk_usage", return_value=_capacity(20)):
            with self.assertRaisesRegex(RuntimeError, "Incomplete"):
                storage.write_download(self.part, [b"abc"], "4", 4)
            with self.assertRaisesRegex(RuntimeError, "exceeds"):
                storage.write_download(self.part, [b"abcde"], "4", 4)
            storage.write_download(self.part, [b"ab", b"cd"], "4", 4)
            self.assertEqual(self.part.read_bytes(), b"abcd")

    def test_check_uncompressed_sizes_before_writing_any_member(self) -> None:
        data = BytesIO()
        with ZipFile(data, mode="w", compression=ZIP_DEFLATED) as archive:
            archive.writestr("sample.SAFE/manifest.safe", b"mock")
            archive.writestr("sample.SAFE/measurement/band.tif", bytes(4096))
        with (
            ZipFile(data) as archive,
            patch.object(
                storage.shutil,
                "disk_usage",
                side_effect=[_capacity(4099), _capacity(4100)],
            ),
        ):
            with self.assertRaisesRegex(storage.StorageBlockedError, "extraction"):
                storage.extract_download(archive, self.directory)
            self.assertEqual(list(self.directory.iterdir()), [])
            storage.extract_download(archive, self.directory)
            manifest = self.directory / "sample.SAFE" / "manifest.safe"
            self.assertEqual(manifest.read_bytes(), b"mock")

    def test_archive_member_validation_precedes_extraction(self) -> None:
        data = BytesIO()
        with ZipFile(data, mode="w") as archive:
            archive.writestr("sample.SAFE/manifest.safe", b"mock")
            archive.writestr("../invalid", b"invalid")
        with ZipFile(data) as archive:
            with self.assertRaisesRegex(RuntimeError, "Unsafe path"):
                storage.extract_download(archive, self.directory)
        self.assertEqual(list(self.directory.iterdir()), [])
