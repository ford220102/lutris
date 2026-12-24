import hashlib
import io
import os
import tarfile
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from lutris import runtime, settings
from lutris.util.extract import ExtractError


class TestRuntimeArchiveIntegrity(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.old = self.root / "test-runtime"
        self.old.mkdir()
        self.marker = self.old / "old.txt"
        self.marker.write_text("previous runtime", encoding="utf-8")
        self.archive = self.root / "fixture.tar"
        self.addCleanup(patch.stopall)
        patch.object(settings, "RUNTIME_DIR", str(self.root)).start()
        self.info = {"name": self.old.name, "url": "https://example.invalid/fixture.tar"}

    def make_archive(self, empty=False, name="new.txt"):
        with tarfile.open(self.archive, "w") as archive:
            if not empty:
                content = b"new runtime"
                info = tarfile.TarInfo(name)
                info.size = len(content)
                archive.addfile(info, io.BytesIO(content))

    def updater(self, **metadata):
        return runtime.RuntimeExtractedComponentUpdater(self.info | metadata)

    def check_old_preserved(self):
        self.assertEqual(self.marker.read_text(), "previous runtime")
        self.assertFalse((self.old / "new.txt").exists())

    def test_extract_real_tar_atomically(self):
        self.make_archive()
        self.updater()._extract(str(self.archive))
        self.assertEqual((self.old / "new.txt").read_bytes(), b"new runtime")
        self.assertFalse(self.marker.exists())
        self.assertFalse(self.archive.exists())
        self.assertFalse(list(self.root.glob(".runtime-update-*")))

    def test_corrupt_real_tar_preserves_old_runtime(self):
        self.archive.write_bytes(b"not a tar archive")
        with self.assertRaises((ExtractError, OSError)):
            self.updater()._extract(str(self.archive))
        self.check_old_preserved()

    def test_empty_real_tar_preserves_old_runtime(self):
        self.make_archive(empty=True)
        with self.assertRaises(ValueError):
            self.updater()._extract(str(self.archive))
        self.check_old_preserved()

    def test_failed_rename_rolls_back_old_runtime(self):
        self.make_archive()
        replace = os.replace

        def fail_new(source, destination):
            if Path(source).name == "new":
                raise OSError("synthetic rename failure")
            return replace(source, destination)

        with patch.object(runtime.os, "replace", side_effect=fail_new), self.assertRaises(OSError):
            self.updater()._extract(str(self.archive))
        self.check_old_preserved()
        self.assertFalse(list(self.root.glob(".runtime-update-*")))

    def test_cancelled_download_never_extracts(self):
        updater = self.updater()
        with patch.object(runtime, "SimpleDownloader") as downloader, patch.object(runtime, "AsyncCall") as async_call:
            downloader.return_value.join.return_value = False
            updater.install_update(None)
        async_call.assert_not_called()
        self.assertTrue(updater.complete_event.is_set())
        self.check_old_preserved()

    def test_hash_mismatch_not_extracted(self):
        self.make_archive()
        updater = self.updater(sha256=hashlib.sha256(b"wrong").hexdigest())
        with self.assertRaises(ValueError):
            updater._verify_archive(str(self.archive), updater._expected_archive_hashes())
        self.check_old_preserved()

    def test_sha256_and_sha512_require_both(self):
        self.make_archive()
        data = self.archive.read_bytes()
        sha256 = hashlib.sha256(data).hexdigest()
        sha512 = hashlib.sha512(data).hexdigest()
        for metadata in ({"sha256": sha256}, {"sha512": sha512}, {"sha256": sha256.upper(), "sha512": sha512}):
            with self.subTest(metadata=metadata):
                updater = self.updater(**metadata)
                updater._verify_archive(str(self.archive), updater._expected_archive_hashes())
        updater = self.updater(sha256=sha256, sha512=hashlib.sha512(b"wrong").hexdigest())
        with self.assertRaises(ValueError):
            updater._verify_archive(str(self.archive), updater._expected_archive_hashes())

    def test_invalid_digest_fails_before_download(self):
        updater = self.updater(sha512="not-a-digest")
        with patch.object(runtime, "SimpleDownloader") as downloader, self.assertRaises(ValueError):
            updater.install_update(None)
        downloader.assert_not_called()
        self.assertTrue(updater.complete_event.is_set())
        self.check_old_preserved()

    def test_hash_retry_once_then_real_extract(self):
        self.make_archive()
        valid = self.archive.read_bytes()
        digest = hashlib.sha256(valid).hexdigest()
        updater = self.updater(sha256=digest)
        attempts = iter((b"bad first transfer", valid))

        def fake_downloader(_url, destination, overwrite=True):
            data = next(attempts)
            return type(
                "Download", (), {"start": lambda _: Path(destination).write_bytes(data), "join": lambda _: True}
            )()

        def synchronous_worker(function, callback, *args):
            try:
                callback(function(*args), None)
            except Exception as error:
                callback(None, error)

        with (
            patch.object(runtime, "SimpleDownloader", side_effect=fake_downloader) as downloader,
            patch.object(runtime, "AsyncCall", side_effect=synchronous_worker),
        ):
            updater.install_update(None)
        self.assertEqual(downloader.call_count, 2)
        self.assertIsNone(updater.update_error)
        self.assertTrue(updater.complete_event.is_set())
        self.assertEqual((self.old / "new.txt").read_bytes(), b"new runtime")

    def test_failed_rollback_retains_prior_runtime(self):
        self.make_archive()
        replace = os.replace

        def fail_new_and_restore(source, destination):
            if Path(source).name in ("new", "previous"):
                raise OSError("synthetic rename failure")
            return replace(source, destination)

        with patch.object(runtime.os, "replace", side_effect=fail_new_and_restore), self.assertRaises(OSError):
            self.updater()._extract(str(self.archive))
        recovery = list(self.root.glob(".runtime-update-*/previous/old.txt"))
        self.assertEqual(len(recovery), 1)
        self.assertEqual(recovery[0].read_text(), "previous runtime")
