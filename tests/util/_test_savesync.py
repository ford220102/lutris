import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lutris.util import savesync


def entry(name, modified=1, size=2, sha256=None):
    value = {"file": name, "modified": modified, "size": size}
    if sha256 is not None:
        value["sha256"] = sha256
    return value


def snapshot(*files, section="saves"):
    return {section: {"files": list(files)}}


class TestSaveCheck(unittest.TestCase):
    def run_check(self, local, remote):
        with tempfile.TemporaryDirectory() as location:
            path = Path(location) / "test-host-1700000000.json"
            path.write_text(json.dumps(remote), encoding="utf-8")
            info = SimpleNamespace(get_save_files=lambda: local)
            with (
                patch.object(savesync, "SaveInfo", return_value=info),
                patch.object(savesync.settings, "read_setting", return_value="remote"),
                patch.object(savesync, "get_webdav_client", return_value=object()),
                patch.object(savesync, "get_existing_saves", return_value=[str(path)]),
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                savesync.save_check(SimpleNamespace(slug="test"))
            self.assertFalse(path.exists(), "Only downloaded temporary metadata should be cleaned")
            return out.getvalue()

    def test_local_only_no_keyerror(self):
        output = self.run_check(snapshot(entry("new.sav")), snapshot())
        self.assertIn("new.sav", output)
        self.assertIn("differs", output)

    def test_missing_remote_section(self):
        output = self.run_check(snapshot(entry("new.sav")), {})
        self.assertIn("new.sav", output)

    def test_matching_metadata_is_not_content_verification(self):
        output = self.run_check(snapshot(entry("saved")), snapshot(entry("saved")))
        self.assertIn("contents not verified", output)

    def test_remote_only_and_config_alias(self):
        local = snapshot(section="configs")
        remote = snapshot(entry("settings.ini"), section="config")
        output = self.run_check(local, remote)
        self.assertIn("settings.ini", output)
        self.assertIn("missing", output)

    def test_all_change_categories_and_readonly(self):
        local = snapshot(entry("new"), entry("newer", 2), entry("older", 1), entry("conflict", size=5))
        remote = snapshot(entry("gone"), entry("newer", 1), entry("older", 2), entry("conflict", size=9))
        before = json.dumps([local, remote])
        result = savesync.compare_save_files(local, remote)["saves"]
        self.assertEqual(
            result,
            {
                "unsynced": ["new"],
                "newer": ["newer"],
                "older": ["older"],
                "missing": ["gone"],
                "conflict": ["conflict"],
            },
        )
        self.assertEqual(json.dumps([local, remote]), before)

    def test_invalid_metadata_is_not_silently_matched(self):
        for file in (entry("bad", float("nan")), entry("bad", size=-1), entry("bad", size=True)):
            with self.subTest(file=file), self.assertRaises(ValueError):
                savesync.compare_save_files(snapshot(file), snapshot())
        with self.assertRaises(ValueError):
            savesync.compare_save_files(snapshot(entry("dup"), entry("dup")), snapshot())

    def test_bad_snapshot_does_not_block_next_snapshot(self):
        with tempfile.TemporaryDirectory() as location:
            paths = [Path(location) / name for name in ("invalid.json", "bad-1700000000.json", "good-1700000001.json")]
            paths[0].write_text("{}", encoding="utf-8")
            paths[1].write_text("{", encoding="utf-8")
            paths[2].write_text(json.dumps(snapshot(entry("saved"))), encoding="utf-8")
            info = SimpleNamespace(get_save_files=lambda: snapshot(entry("saved")))
            with (
                patch.object(savesync, "SaveInfo", return_value=info),
                patch.object(savesync.settings, "read_setting", return_value="remote"),
                patch.object(savesync, "get_webdav_client", return_value=object()),
                patch.object(savesync, "get_existing_saves", return_value=[str(path) for path in paths]),
                patch.object(savesync.logger, "warning") as warning,
                contextlib.redirect_stdout(io.StringIO()) as out,
            ):
                savesync.save_check(SimpleNamespace(slug="test"))
            self.assertEqual(warning.call_count, 2)
            self.assertIn("good-1700000001.json metadata matches", out.getvalue())
            self.assertFalse(any(path.exists() for path in paths))
