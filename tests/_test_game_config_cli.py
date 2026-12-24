"""Tests for selecting game configuration through the command line."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import yaml
from gi.repository import GLib

from lutris import settings
from lutris.config import write_game_config
from lutris.database import games, schema
from lutris.gui.application import LutrisApplication


class TestGameConfigCLI(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        for name, value in {"DB_PATH": str(root / "pga.db"), "CONFIG_DIR": str(root)}.items():
            patcher = patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        schema.syncdb()
        (root / "games").mkdir()
        self.first = self.add_game("duplicate", "first.bin")
        self.second = self.add_game("duplicate", "second.bin")
        self.unique = self.add_game("unique", "unique.bin")

    def add_game(self, slug, executable):
        return games.add_game(
            name=slug,
            slug=slug,
            runner="linux",
            installed=1,
            configpath=write_game_config(executable, {"game": {"exe": executable}, "system": {"env": {"TEST": "1"}}}),
        )

    def run_cli(self, value, as_json=True):
        options = GLib.VariantDict.new(None)
        options.insert_value("game-config", GLib.Variant("s", value))
        if as_json:
            options.insert_value("json", GLib.Variant("b", True))
        command_line = Mock()
        command_line.get_options_dict.return_value = options
        app = Mock()
        app._print = LutrisApplication._print
        app.print_game_config_json = lambda *args: LutrisApplication.print_game_config_json(app, *args)
        app.print_game_config_yaml = lambda *args: LutrisApplication.print_game_config_yaml(app, *args)
        with (
            patch("lutris.gui.application.init_lutris"),
            patch("lutris.gui.application.migrate"),
            patch("lutris.gui.application.run_all_checks"),
        ):
            status = LutrisApplication.do_command_line(app, command_line)
        command_line.do_print_literal.assert_called_once()
        return status, command_line.do_print_literal.call_args.args[1]

    def test_numeric_id_selects_exact_installation(self):
        for game_id, executable in ((self.first, "first.bin"), (self.second, "second.bin")):
            with self.subTest(game_id=game_id):
                status, output = self.run_cli(game_id)
                self.assertEqual(status, 0)
                data = json.loads(output)
                self.assertEqual(data["game"]["exe"], executable)
                self.assertEqual(data["system"]["env"]["TEST"], "1")

    def test_unique_slug_supports_yaml(self):
        status, output = self.run_cli("unique", as_json=False)
        self.assertEqual(status, 0)
        self.assertEqual(yaml.safe_load(output)["game"]["exe"], "unique.bin")

    def test_missing_slug_returns_nonzero(self):
        self.assertEqual(self.run_cli("missing")[0], 1)

    def test_ambiguous_slug_requires_explicit_id(self):
        status, output = self.run_cli("duplicate")
        self.assertEqual(status, 1)
        self.assertIn(self.first, output)
        self.assertIn(self.second, output)
        self.assertNotIn("first.bin", output)
        self.assertNotIn("second.bin", output)
