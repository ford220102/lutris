import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from lutris import settings
from lutris.installer.errors import ScriptingError
from lutris.installer.interpreter import ScriptInterpreter
from lutris.util.test_config import setup_test_environment

setup_test_environment()


class TestInstallerText(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.directory = Path(self.temp.name)
        self.game = self.directory / "game"
        self.game.mkdir()
        self.cache = self.directory / "cache"
        self.cache.mkdir()
        self.addCleanup(patch.stopall)
        patch.object(settings, "INSTALLER_CACHE_DIR", str(self.cache)).start()
        installer = {
            "script": {"game": {"exe": "test"}},
            "version": "test",
            "game_slug": "test",
            "name": "test",
            "slug": "test",
            "runner": "linux",
        }
        self.delegate = Mock(service=None, appid=None)
        self.interpreter = ScriptInterpreter(installer, self.delegate)
        self.interpreter.target_path = str(self.game)
        Path(self.interpreter.cache_path).mkdir(exist_ok=True)
        self.interpreter._iter_commands = Mock()
        self.license = Path(self.interpreter.cache_path) / "license.txt"
        self.license.write_text("Plain <b>text</b>", encoding="utf-8")
        self.interpreter.game_files["license"] = str(self.license)

    def run_step(self, directive):
        _, method, params = self.interpreter._map_command(directive)
        return method(params)

    def test_inline_text_pauses_and_resumes_once(self):
        self.assertEqual(self.run_step({"show_text": {"text": "<b>plain text</b>"}}), "STOP")
        text, required, respond = self.delegate.begin_text_page.call_args.args
        self.assertEqual(text, "<b>plain text</b>")
        self.assertFalse(required)
        self.interpreter._iter_commands.assert_not_called()
        respond(True)
        respond(True)
        self.interpreter._iter_commands.assert_called_once()

    def test_agreement_with_real_file_needs_explicit_acceptance(self):
        self.assertEqual(self.run_step({"agreement": "license"}), "STOP")
        text, required, respond = self.delegate.begin_text_page.call_args.args
        self.assertEqual(text, "Plain <b>text</b>")
        self.assertTrue(required)
        with self.assertRaises(ScriptingError):
            respond(False)
        self.interpreter._iter_commands.assert_not_called()
        respond(True)
        respond(True)
        self.interpreter._iter_commands.assert_called_once()

    def test_invalid_or_unsafe_input_does_not_display(self):
        outside = self.directory / "private.txt"
        outside.write_text("synthetic private data", encoding="utf-8")
        cache = Path(self.interpreter.cache_path)
        link = cache / "link.txt"
        link.symlink_to(outside)
        big = cache / "big.txt"
        big.write_bytes(b"a" * 262145)
        broken = cache / "broken.txt"
        broken.write_bytes(b"\xff")
        directives = [
            {"text": "x", "file": "license"},
            {},
            {"text": "x", "require_acceptance": "yes"},
            {"file": str(outside)},
            {"file": str(link)},
            {"file": str(cache)},
            {"file": str(cache / "missing")},
            {"file": str(big)},
            {"file": str(broken)},
            {"text": "a" * 262145},
            {"text": 123},
        ]
        for data in directives:
            with self.subTest(data_type=type(data).__name__), self.assertRaises(ScriptingError):
                self.run_step({"show_text": data})
        self.delegate.begin_text_page.assert_not_called()
        self.interpreter._iter_commands.assert_not_called()
