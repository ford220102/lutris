"""Regression tests for slug collision in the local game folder scanner.

Covers: get_game_slugs_and_folders must not silently drop a folder when two
distinct folders slugify to the same key (e.g. "Game" and "game"), and
find_game_folder must locate a folder among colliding slugs.

lutris.scanners.lutris imports GUI-heavy modules that need cairo, which is not
available in this headless environment. Those modules are stubbed via sys.modules
while importing a separate scanner module and are restored afterwards so other
test modules keep importing the real packages.
"""

import importlib.util
import os
import sys
import types
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, call, patch

from lutris.util.strings import slugify  # GLib-only import, headless-safe


def _make_stub(modname, **attrs):
    module = types.ModuleType(modname)
    for name, value in attrs.items():
        setattr(module, name, value)
    return module


class TestScannerSlugCollision(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # Load the real scanner using a separate module object. It must not
        # replace an already-imported scanner or leak stubs to other tests.
        stubs = {
            "lutris.api": _make_stub(
                "lutris.api", get_api_games=lambda *a, **k: [], get_game_installers=lambda *a: []
            ),
            "lutris.database.games": _make_stub("lutris.database.games", get_games=lambda *a, **k: []),
            "lutris.installer.errors": _make_stub("lutris.installer.errors", MissingGameDependencyError=Exception),
            "lutris.installer.interpreter": _make_stub("lutris.installer.interpreter", ScriptInterpreter=object),
            "lutris.services.lutris": _make_stub("lutris.services.lutris", download_lutris_media=lambda *a, **k: None),
        }
        source = Path(__file__).resolve().parents[2] / "lutris" / "scanners" / "lutris.py"
        spec = importlib.util.spec_from_file_location("_scanner_slug_test", source)
        assert spec is not None and spec.loader is not None
        with patch.dict(sys.modules, stubs):
            cls.scanner = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(cls.scanner)
        cls.find_game_folder = cls.scanner.find_game_folder
        cls.find_game_folders = cls.scanner.find_game_folders
        cls.get_game_slugs_and_folders = cls.scanner.get_game_slugs_and_folders

    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dirname = self._tmp.name

    def _make_folder(self, name):
        path = os.path.join(self.dirname, name)
        os.mkdir(path)
        return path

    def test_slugify_collision_exists(self):
        self.assertEqual(slugify("Game"), slugify("game"))
        self.assertEqual(slugify("Game"), "game")

    def test_collision_keeps_both_folders(self):
        self._make_folder("Game")
        self._make_folder("game")
        result = type(self).get_game_slugs_and_folders(self.dirname)
        self.assertIn("game", result)
        self.assertEqual(sorted(result["game"]), ["Game", "game"])

    def test_no_collision_unchanged(self):
        self._make_folder("My Game")
        result = type(self).get_game_slugs_and_folders(self.dirname)
        self.assertEqual(result, {"my-game": ["My Game"]})

    def test_find_game_folder_resolves_collision(self):
        self._make_folder("Game")
        self._make_folder("game")
        slugs_map = type(self).get_game_slugs_and_folders(self.dirname)
        api_game = {"slug": "game", "aliases": []}
        found = type(self).find_game_folder(self.dirname, api_game, slugs_map)
        expected = [
            os.path.join(self.dirname, "Game"),
            os.path.join(self.dirname, "game"),
        ]
        self.assertIn(found, expected)
        self.assertTrue(os.path.exists(found))

    def test_find_game_folder_returns_none_when_missing(self):
        slugs_map = type(self).get_game_slugs_and_folders(self.dirname)
        self.assertIsNone(type(self).find_game_folder(self.dirname, {"slug": "nope", "aliases": []}, slugs_map))

    def test_find_game_folder_with_alias_dicts(self):
        """Real API returns aliases as list of dicts, not bare strings."""
        self._make_folder("Game")
        self._make_folder("Other Game")
        slugs_map = type(self).get_game_slugs_and_folders(self.dirname)
        api_game = {"slug": "nonexistent", "aliases": [{"slug": "other-game", "name": "Other Game"}]}
        found = type(self).find_game_folder(self.dirname, api_game, slugs_map)
        expected = os.path.join(self.dirname, "Other Game")
        self.assertEqual(found, expected)

    def test_find_game_folder_with_aliases_none(self):
        """Aliases key may exist with a None value; must not raise TypeError."""
        self._make_folder("Game")
        slugs_map = type(self).get_game_slugs_and_folders(self.dirname)
        api_game = {"slug": "game", "aliases": None}
        found = type(self).find_game_folder(self.dirname, api_game, slugs_map)
        expected = os.path.join(self.dirname, "Game")
        self.assertEqual(found, expected)

    def test_find_game_folder_with_alias_strings(self):
        """Aliases may also be plain strings."""
        self._make_folder("Game")
        self._make_folder("Other Game")
        slugs_map = type(self).get_game_slugs_and_folders(self.dirname)
        api_game = {"slug": "nonexistent", "aliases": ["other-game"]}
        found = type(self).find_game_folder(self.dirname, api_game, slugs_map)
        expected = os.path.join(self.dirname, "Other Game")
        self.assertEqual(found, expected)

    def _run_scan(self, api_games, registered=(), install_error=None):
        scanner = type(self).scanner
        installer = {"game_slug": "canonical-slug", "script": {"game": {"exe": "$GAMEDIR/game.exe"}}}
        install = Mock(side_effect=install_error)
        media = Mock()
        with (
            patch.object(scanner, "get_api_games", return_value=api_games) as get_api_games,
            patch.object(scanner, "get_games", return_value=[{"directory": path} for path in registered]),
            patch.object(scanner, "get_game_installers", return_value=[installer]),
            patch.object(scanner, "install_game", install),
            patch.object(scanner, "download_lutris_media", media),
        ):
            result = scanner.scan_directory(self.dirname)
            self.assertEqual(get_api_games.call_count, 1)
        return result, install, media, installer

    def _scan_folders(self, *folders):
        paths = []
        for name, playable in folders:
            path = self._make_folder(name)
            if playable:
                Path(path, "game.exe").touch()
            paths.append(path)
        return paths

    @staticmethod
    def _api_game(*aliases, slug="canonical-slug"):
        return {"slug": slug, "aliases": list(aliases), "name": "Test Game"}

    def test_scan_directory_checks_second_colliding_folder(self):
        """Actual scanner must register the second even when first is registered."""
        first, second = self._scan_folders(("Game", False), ("game", True))
        result, install, media, installer = self._run_scan([self._api_game({"slug": "game"})], registered=[first])
        self.assertEqual(install.call_args_list, [call(installer, second)])
        self.assertEqual(result, ({"game": ["Game", "game"]}, {}))
        media.assert_called_once_with("canonical-slug")

    def test_scan_directory_checks_valid_second_after_unusable_first(self):
        _, second = self._scan_folders(("Game", False), ("game", True))
        result, install, media, installer = self._run_scan([self._api_game({"slug": "game"})])
        self.assertEqual(install.call_args_list, [call(installer, second)])
        self.assertEqual(result, ({"game": ["game"]}, {"game": ["Game"]}))
        media.assert_called_once_with("canonical-slug")

    def test_scan_directory_registers_both_valid_collisions(self):
        first, second = self._scan_folders(("Game", True), ("game", True))
        result, install, _, installer = self._run_scan([self._api_game({"slug": "game"})])
        self.assertEqual(install.call_args_list, [call(installer, first), call(installer, second)])
        self.assertEqual(result, ({"game": ["Game", "game"]}, {}))

    def test_scan_directory_reports_unknown_and_unplayable_folders(self):
        self._scan_folders(("Game", False), ("game", False), ("Unknown", True))
        result, install, media, _ = self._run_scan([self._api_game("game")])
        self.assertEqual(result, ({}, {"game": ["Game", "game"], "unknown": ["Unknown"]}))
        install.assert_not_called()
        media.assert_not_called()

    def test_scan_directory_does_not_reregister_known_directory(self):
        first, _ = self._scan_folders(("Game", False), ("Unknown", False))
        result, install, media, _ = self._run_scan([], registered=[first])
        self.assertEqual(result, ({"game": ["Game"]}, {"unknown": ["Unknown"]}))
        install.assert_not_called()
        media.assert_not_called()

    def test_scan_directory_failed_install_remains_missing_and_scan_continues(self):
        _, second = self._scan_folders(("Game", True), ("game", True))
        error = type(self).scanner.MissingGameDependencyError("missing")
        result, install, media, installer = self._run_scan([self._api_game("game")], install_error=[error, None])
        self.assertEqual(result, ({"game": ["game"]}, {"game": ["Game"]}))
        self.assertEqual(install.call_args_list[1], call(installer, second))
        media.assert_called_once_with("canonical-slug")

    def test_scan_directory_order_is_stable_and_singletons_have_list_values(self):
        (folder,) = self._scan_folders(("Single", True))
        self._make_folder("game")
        self._make_folder("Game")
        scanner = type(self).scanner
        with patch.object(scanner.os, "listdir", return_value=["game", "Single", "Game"]):
            first = self._run_scan([self._api_game("single")])[0]
        with patch.object(scanner.os, "listdir", return_value=["Game", "Single", "game"]):
            second, install, _, installer = self._run_scan([self._api_game("single")])
        self.assertEqual(first, second)
        self.assertEqual(second, ({"single": ["Single"]}, {"game": ["Game", "game"]}))
        install.assert_called_once_with(installer, folder)

    def test_scan_directory_shared_alias_and_repeated_api_row_do_not_duplicate_install(self):
        (first,) = self._scan_folders(("Game", True))
        api = self._api_game("game", {"slug": "game"})
        result, install, media, installer = self._run_scan([api, api, self._api_game("game", slug="other")])
        self.assertEqual(install.call_args_list, [call(installer, first)])
        self.assertEqual(result, ({"game": ["Game"]}, {}))
        media.assert_called_once_with("canonical-slug")


if __name__ == "__main__":
    unittest.main()
