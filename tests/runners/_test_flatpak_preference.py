"""Regression tests for choosing an installed Flatpak emulator."""

import os
import tempfile
import unittest
from contextlib import ExitStack
from unittest.mock import patch

from lutris.config import LutrisConfig
from lutris.exceptions import MissingExecutableError
from lutris.runners.dolphin import dolphin
from lutris.runners.pcsx2 import pcsx2
from lutris.runners.rpcs3 import rpcs3
from lutris.runners.runner import Runner
from lutris.util import flatpak
from lutris.util.test_config import setup_test_environment

setup_test_environment()


class FlatpakPreferenceTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.patches = ExitStack()
        self.addCleanup(self.patches.close)
        self.native = os.path.join(self.temp.name, "native")
        self.custom = os.path.join(self.temp.name, "custom")
        self.game = os.path.join(self.temp.name, "game file.iso")
        for path in (self.native, self.custom, self.game):
            with open(path, "wb"):
                pass

    def runner(self, runner_class, sandboxed, config, native=True, installed=True):
        runner = runner_class()
        with (
            patch("lutris.config.read_yaml_from_file", return_value={}),
            patch("lutris.util.flatpak.is_sandboxed", return_value=sandboxed),
        ):
            runner.config = LutrisConfig(runner_slug=runner.name)
        runner.config.runner_config.update(config)
        runner.config.game_config["main_file"] = self.game
        path = self.native if native else os.path.join(self.temp.name, "missing")
        self.patches.enter_context(patch.object(runner, "resolve_runner_path", return_value=path))
        self.patches.enter_context(patch("lutris.util.flatpak.is_sandboxed", return_value=sandboxed))
        self.patches.enter_context(patch("lutris.util.flatpak.is_app_installed", return_value=installed))
        executable = "/usr/bin/flatpak-spawn" if sandboxed else "/usr/bin/flatpak"
        self.patches.enter_context(patch("lutris.util.flatpak.get_executable", return_value=executable))
        return runner

    def test_sandbox_defaults_to_flatpak_and_passes_game_path(self):
        for runner_class in (dolphin, pcsx2, rpcs3):
            with self.subTest(runner=runner_class.__name__):
                runner = self.runner(runner_class, True, {})
                command = runner.play()["command"]
                self.assertEqual(command[:4], ["/usr/bin/flatpak-spawn", "--host", "flatpak", "run"])
                self.assertEqual(command[4], runner.flatpak_id)
                self.assertEqual(command[-1], self.game)
                self.patches.close()

    def test_native_defaults_to_native(self):
        runner = self.runner(pcsx2, False, {})
        self.assertEqual(runner.get_command(), [self.native])

    def test_native_opt_in(self):
        runner = self.runner(pcsx2, False, {"prefer_flatpak": True})
        self.assertEqual(runner.get_command(), ["/usr/bin/flatpak", "run", runner.flatpak_id])

    def test_sandbox_opt_out(self):
        runner = self.runner(pcsx2, True, {"prefer_flatpak": False})
        self.assertEqual(runner.get_command(), [self.native])

    def test_valid_custom_executable_takes_precedence(self):
        runner = self.runner(pcsx2, True, {"runner_executable": self.custom, "prefer_flatpak": True})
        self.assertEqual(runner.get_command(), [self.custom])

    def test_missing_custom_executable_uses_preference(self):
        runner = self.runner(pcsx2, True, {"runner_executable": self.custom + "-missing"})
        self.assertEqual(runner.get_command()[-1], runner.flatpak_id)

    def test_unavailable_flatpak_falls_back_to_native(self):
        runner = self.runner(pcsx2, True, {}, installed=False)
        self.assertEqual(runner.get_command(), [self.native])

    def test_unavailable_native_falls_back_to_flatpak(self):
        runner = self.runner(pcsx2, False, {}, native=False)
        self.assertEqual(runner.get_command(), ["/usr/bin/flatpak", "run", runner.flatpak_id])

    def test_neither_available_preserves_error(self):
        runner = self.runner(pcsx2, True, {}, native=False, installed=False)
        with self.assertRaises(MissingExecutableError):
            runner.get_command()

    def test_non_opted_in_runner_keeps_native_first(self):
        class ExistingRunner(Runner):
            runner_executable = "existing"
            flatpak_id = "org.example.Existing"

        runner = self.runner(ExistingRunner, True, {"prefer_flatpak": True})
        self.assertEqual(runner.get_command(), [self.native])

    def test_option_default_follows_environment(self):
        for runner_class in (dolphin, pcsx2, rpcs3):
            option = next(
                option for option in runner_class().get_runner_options() if option["option"] == "prefer_flatpak"
            )
            with patch.object(flatpak, "is_sandboxed", return_value=True):
                self.assertTrue(option["default"]())
            with patch.object(flatpak, "is_sandboxed", return_value=False):
                self.assertFalse(option["default"]())
