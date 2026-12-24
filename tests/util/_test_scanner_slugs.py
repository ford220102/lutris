"""Regression tests for slug collision in the local game folder scanner.

Covers: get_game_slugs_and_folders must not silently drop a folder when two
distinct folders slugify to the same key (e.g. "Game" and "game"), and
find_game_folder must locate a folder among colliding slugs.
"""

import os
import sys
import types
import unittest
from tempfile import TemporaryDirectory


def _stub_gui_modules():
    """lutris.scanners.lutris imports GUI-heavy modules; stub them for headless runs."""
    def stub(modname, **attrs):
        m = types.ModuleType(modname)
        for name, value in attrs.items():
            setattr(m, name, value)
        sys.modules[modname] = m
        return m

    stub("lutris.api", get_api_games=lambda *a, **k: {}, get_game_installers=lambda *a: [])
    stub("lutris.database.games", get_games=lambda *a, **k: [])
    stub("lutris.installer.errors", MissingGameDependencyError=Exception)
    stub("lutris.installer.interpreter", ScriptInterpreter=object)
    stub("lutris.services.lutris", download_lutris_media=lambda *a, **k: None)


_stub_gui_modules()

from lutris.scanners.lutris import find_game_folder, get_game_slugs_and_folders  # noqa: E402
from lutris.util.strings import slugify  # noqa: E402


class TestScannerSlugCollision(unittest.TestCase):
    def setUp(self):
        self._tmp = TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dirname = self._tmp.name

    def _make_folder(self, name):
        path = os.path.join(self.dirname, name)
        os.mkdir(path)
        return path

    def test_slugify_collision_exists(self):
        """Distinct folder names can slugify to the same key (the root cause)."""
        self.assertEqual(slugify("Game"), slugify("game"))
        self.assertEqual(slugify("Game"), "game")

    def test_collision_keeps_both_folders(self):
        """Two folders with colliding slugs are both preserved, none silently dropped."""
        self._make_folder("Game")
        self._make_folder("game")
        result = get_game_slugs_and_folders(self.dirname)
        self.assertIn("game", result)
        self.assertEqual(sorted(result["game"]), ["Game", "game"])

    def test_no_collision_unchanged(self):
        """A single folder per slug still maps to a one-element list."""
        self._make_folder("My Game")
        result = get_game_slugs_and_folders(self.dirname)
        self.assertEqual(result, {"my-game": ["My Game"]})

    def test_find_game_folder_resolves_collision(self):
        """find_game_folder returns an existing folder for a colliding slug."""
        self._make_folder("Game")
        self._make_folder("game")
        slugs_map = get_game_slugs_and_folders(self.dirname)
        api_game = {"slug": "game", "aliases": []}
        found = find_game_folder(self.dirname, api_game, slugs_map)
        self.assertIn(found, [os.path.join(self.dirname, "Game"),
                             os.path.join(self.dirname, "game")])
        self.assertTrue(os.path.exists(found))

    def test_find_game_folder_returns_none_when_missing(self):
        """Unknown slug yields None instead of raising."""
        slugs_map = get_game_slugs_and_folders(self.dirname)
        self.assertIsNone(find_game_folder(self.dirname, {"slug": "nope", "aliases": []}, slugs_map))


if __name__ == "__main__":
    unittest.main()
