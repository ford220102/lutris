import copy
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lutris.game_actions import SingleGameActions, nuke_home_paths
from lutris.util import yaml as yaml_util


class TestExportConfigReview(unittest.TestCase):
    def test_sanitization_does_not_mutate_input(self):
        data = {"game": {"exe": "/home/example/game.exe"}, "system": {"env": {"SECRET": "test-secret"}}}
        before = copy.deepcopy(data)
        cleaned = nuke_home_paths(data)
        self.assertEqual(data, before)
        self.assertEqual(cleaned["game"]["exe"], "$HOME/game.exe")
        self.assertNotIn("env", cleaned["system"])

    def test_export_with_no_wine_version_does_not_crash(self):
        with tempfile.TemporaryDirectory() as location:
            source = Path(location) / "test.yml"
            output = Path(location) / "export.yml"
            data = {
                "game": {"exe": "/home/example/game.exe"},
                "wine": {"custom_wine_path": "/home/example/wine"},
                "system": {"env": {"SECRET": "test-secret"}},
            }
            yaml_util.write_yaml_to_file(data, str(source))
            before = source.read_bytes()
            game = SimpleNamespace(game_config_id="test", slug="test", name="Test", id=1)
            with (
                patch("lutris.settings.GAME_CONFIG_DIR", location),
                patch("lutris.game_actions.get_game_by_field", return_value={"runner": "wine"}),
                patch.object(
                    yaml_util,
                    "save_yaml_as",
                    side_effect=lambda config, _: yaml_util.write_yaml_to_file(config, str(output)),
                ),
            ):
                SingleGameActions.on_export_script(SimpleNamespace(game=game), None)
            self.assertEqual(source.read_bytes(), before)
            result = yaml_util.read_yaml_from_file(str(output))
            self.assertEqual(result["script"]["game"]["exe"], "$HOME/game.exe")
            self.assertNotIn("env", result["system"])
            self.assertNotIn("env", result["script"]["system"])
            self.assertNotIn("test-secret", output.read_text())

    def test_nested_export_does_not_preserve_environment(self):
        data = {"script": {"system": {"env": {"TOKEN": "synthetic-token"}}}}
        result = nuke_home_paths(data)
        self.assertNotIn("env", result["script"]["system"])
        self.assertEqual(data["script"]["system"]["env"]["TOKEN"], "synthetic-token")

    def test_nonlocal_destination_is_not_used_as_a_local_path(self):
        dialog = Mock()
        dialog.run.return_value = yaml_util.Gtk.ResponseType.ACCEPT
        dialog.get_file.return_value.get_path.return_value = None
        with (
            patch.object(yaml_util.Gtk.FileChooserNative, "new", return_value=dialog),
            patch.object(yaml_util.Gtk, "FileFilter", return_value=Mock()),
            patch.object(yaml_util, "write_yaml_to_file") as write,
        ):
            yaml_util.save_yaml_as({"game": {}}, "test.yml")
        write.assert_not_called()
        dialog.destroy.assert_called_once()

    def test_local_destination_still_written(self):
        dialog = Mock()
        dialog.run.return_value = yaml_util.Gtk.ResponseType.ACCEPT
        dialog.get_file.return_value.get_path.return_value = "/tmp/synthetic-export.yml"
        with (
            patch.object(yaml_util.Gtk.FileChooserNative, "new", return_value=dialog),
            patch.object(yaml_util.Gtk, "FileFilter", return_value=Mock()),
            patch.object(yaml_util, "write_yaml_to_file") as write,
        ):
            yaml_util.save_yaml_as({"game": {}}, "test.yml")
        write.assert_called_once_with({"game": {}}, "/tmp/synthetic-export.yml")
        dialog.destroy.assert_called_once()
