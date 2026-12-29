from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lutris.util.steam.appmanifest import AppManifest


class TestSteamAppManifestCompleteness(TestCase):
    def manifest(self, text):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "appmanifest_123.acf"
        path.write_text(text, encoding="utf-8")
        return AppManifest(str(path))

    def test_truncated_manifest_does_not_count_as_complete(self):
        manifest = self.manifest('"AppState"\n{\n"appid" "123"\n"StateFlags" "4"\n')
        self.assertTrue(manifest.app_state)
        self.assertFalse(manifest.complete)

    def test_missing_file_does_not_count_as_complete(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        manifest = AppManifest(str(Path(directory.name) / "appmanifest_123.acf"))
        self.assertFalse(manifest.complete)

    def test_valid_manifest_preserves_data(self):
        manifest = self.manifest('"AppState"\n{\n"appid" "123"\n"name" "Test Game"\n"StateFlags" "4"\n}\n')
        self.assertTrue(manifest.complete)
        self.assertEqual(manifest.name, "Test Game")
        self.assertTrue(manifest.is_installed())

    def test_incomplete_app_state_is_not_trusted(self):
        for body in (
            '"appid" "123"',
            '"appid" "999"\n"StateFlags" "4"',
            '"appid" "123"\n"StateFlags" "bad"',
        ):
            with self.subTest(body=body):
                manifest = self.manifest('"AppState"\n{\n' + body + "\n}\n")
                self.assertFalse(manifest.complete)

    def test_atomically_replaced_manifest_is_not_trusted(self):
        from unittest.mock import patch

        from lutris.util.steam import appmanifest

        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name) / "appmanifest_123.acf"
        content = '"AppState"\n{\n"appid" "123"\n"StateFlags" "4"\n}\n'
        path.write_text(content, encoding="utf-8")
        real_parse = appmanifest.vdf_parse_with_status

        def replace_during_parse(stream):
            parsed = real_parse(stream)
            replacement = path.with_suffix(".tmp")
            replacement.write_text(content, encoding="utf-8")
            replacement.replace(path)
            return parsed

        with patch.object(appmanifest, "vdf_parse_with_status", side_effect=replace_during_parse):
            manifest = AppManifest(str(path))
        self.assertFalse(manifest.complete)
