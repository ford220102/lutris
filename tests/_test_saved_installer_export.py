"""Tests for the saved-recipe GTK4 export candidate."""

import copy
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from lutris import game_actions
from lutris.game_actions import SingleGameActions
from lutris.installer import read_script
from lutris.installer.installer import LutrisInstaller
from lutris.util.installer_export import build_saved_installer, write_saved_installer


class TestSavedInstallerExport(TestCase):
    def setUp(self):
        self.config = {
            "name": "Example",
            "slug": "example-demo",
            "game_slug": "example",
            "version": "Example installer",
            "year": 2026,
            "system": {"env": {"SECRET": "local-secret"}},
            "game": {"exe": "/home/example/changed"},
            "script": {
                "game": {"exe": "$GAMEDIR/game"},
                "files": [],
                "installer": [{"mkdir": "$GAMEDIR"}],
                "system": {"env": {"TOKEN": "script-secret"}, "disable_runtime": True},
            },
        }
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.path = self.root / "recipe.yml"

    def test_build_keeps_recipe_not_local_configuration(self):
        before = copy.deepcopy(self.config)
        recipe = build_saved_installer(self.config, "linux")
        self.assertEqual(self.config, before)
        self.assertEqual(recipe["script"]["game"]["exe"], "$GAMEDIR/game")
        self.assertNotIn("env", recipe["script"]["system"])
        self.assertNotIn("game", recipe)
        self.assertNotIn("secret", json.dumps(recipe))
        self.assertEqual(recipe["script"]["installer"], self.config["script"]["installer"])

    def test_missing_recipe_is_not_invented(self):
        del self.config["script"]
        with self.assertRaises(ValueError):
            build_saved_installer(self.config, "linux")

    def test_missing_metadata_is_rejected(self):
        del self.config["version"]
        with self.assertRaises(ValueError):
            build_saved_installer(self.config, "linux")

    def test_saved_yaml_can_be_read_as_installer(self):
        recipe = build_saved_installer(self.config, "linux")
        write_saved_installer(recipe, str(self.path))
        self.assertEqual(self.path.stat().st_mode & 0o777, 0o600)
        self.assertEqual(read_script(str(self.path)), [recipe])
        with patch.object(LutrisInstaller, "get_game_id", return_value=None):
            installer = LutrisInstaller(recipe, Mock(), None, None)
        self.assertEqual(installer.script, recipe["script"])
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_existing_destination_is_unchanged(self):
        self.path.write_bytes(b"existing recipe")
        with self.assertRaises(FileExistsError):
            write_saved_installer(build_saved_installer(self.config, "linux"), str(self.path))
        self.assertEqual(self.path.read_bytes(), b"existing recipe")
        self.assertEqual(list(self.root.iterdir()), [self.path])

    def test_cancel_does_not_open_save_dialog(self):
        actions = SimpleNamespace(
            game=SimpleNamespace(config=SimpleNamespace(game_level=self.config), runner_name="linux"), window=Mock()
        )
        with (
            patch(
                "lutris.game_actions.dialogs.QuestionDialog",
                return_value=SimpleNamespace(result=game_actions.Gtk.ResponseType.NO),
            ),
            patch("lutris.game_actions.Gtk.FileDialog") as chooser,
        ):
            SingleGameActions.on_export_saved_installer(actions, Mock())
        chooser.assert_not_called()

    def test_save_uses_gtk4_callback_and_local_file(self):
        actions = SimpleNamespace(
            game=SimpleNamespace(config=SimpleNamespace(game_level=self.config), runner_name="linux"), window=Mock()
        )
        with (
            patch(
                "lutris.game_actions.dialogs.QuestionDialog",
                return_value=SimpleNamespace(result=game_actions.Gtk.ResponseType.YES),
            ),
            patch("lutris.game_actions.Gtk.FileDialog") as chooser,
        ):
            SingleGameActions.on_export_saved_installer(actions, Mock())
            dialog = chooser.return_value
            dialog.save_finish.return_value.get_path.return_value = str(self.path)
            callback = dialog.save.call_args.args[2]
            callback(dialog, Mock())
        self.assertEqual(read_script(str(self.path)), [build_saved_installer(self.config, "linux")])
