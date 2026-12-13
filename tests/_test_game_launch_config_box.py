"""Regression tests for the launch-config editor's executable directory."""

import os
import tempfile
from pathlib import Path
from unittest import TestCase, skipIf

from gi.repository import Gtk

from lutris.config import LutrisConfig
from lutris.game import Game
from lutris.gui.config.game_config_box import GameBox, _check_executable_exists
from lutris.gui.widgets.common import FileChooserEntry
from lutris.util.test_config import setup_test_environment

setup_test_environment()


def find_file_chooser(widget):
    if isinstance(widget, FileChooserEntry):
        return widget
    if isinstance(widget, Gtk.Container):
        for child in widget.get_children():
            found = find_file_chooser(child)
            if found:
                return found
    return None


class TestLaunchConfigExecutableWarning(TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.tools = self.root / "Tools"
        self.tools.mkdir()
        (self.root / "Game").touch()
        (self.tools / "Tool").touch()
        self.config = LutrisConfig(runner_slug="linux", level="game")
        self.config.raw_game_config.update(exe=str(self.root / "Game"), working_dir=str(self.root))
        self.config.update_cascaded_config()

    def test_warning_uses_configured_working_dir(self):
        for launch_config in (
            {"exe": "Tool", "working_dir": "Tools"},
            {"exe": "Tools/Tool", "working_dir": "Tools"},
            {"exe": "Game"},
            {"exe": str(self.tools / "Tool")},
            {},
        ):
            with self.subTest(launch_config=launch_config):
                self.assertIsNone(_check_executable_exists("exe", self.config, active_config=launch_config))

    def test_missing_exe_warns_about_resolved_location(self):
        warning = _check_executable_exists("exe", self.config, active_config={"exe": "Missing", "working_dir": "Tools"})
        self.assertIn(str(self.tools / "Missing"), warning or "")


@skipIf(not os.environ.get("DISPLAY"), "GameBox requires a display")
class TestLaunchConfigEditor(TestLaunchConfigExecutableWarning):
    def setUp(self):
        super().setUp()
        self.first = {"name": "First", "exe": "Tool", "working_dir": "Tools", "args": "--first"}
        self.second = {"name": "Second", "exe": "Game"}
        self.config.raw_game_config["launch_configs"] = [self.first, self.second]
        self.config.update_cascaded_config()
        game = Game()
        game.runner_name = "linux"
        self.box = GameBox("game", self.config, game)
        self.addCleanup(self.box.destroy)
        self.box.generate_widgets()
        self.box.advanced_visibility = True
        self.generator = self.box.get_launch_config_widget_generator()

    def test_switch_uses_each_config_directory_without_mutation(self):
        self.box._launch_config_dropdown.set_active(1)
        self.assertEqual(self.generator.default_directory, str(self.tools))
        chooser = find_file_chooser(self.generator.wrappers["exe"])
        self.assertIsNotNone(chooser)
        self.assertEqual(chooser.entry.get_text(), str(self.tools / "Tool"))
        self.assertEqual(self.first["exe"], "Tool")
        self.box._launch_config_dropdown.set_active(2)
        self.assertEqual(self.generator.default_directory, str(self.root))
        chooser = find_file_chooser(self.generator.wrappers["exe"])
        self.assertIsNotNone(chooser)
        self.assertEqual(chooser.entry.get_text(), str(self.root / "Game"))
        self.assertFalse(self.generator.reset_buttons["args"].get_visible())
        self.assertNotIn("args", self.second)
        self.box._launch_config_dropdown.set_active(1)
        self.assertTrue(self.generator.reset_buttons["args"].get_visible())
        self.assertEqual(self.first["args"], "--first")
        self.assertEqual(self.config.raw_game_config["exe"], str(self.root / "Game"))
