"""Regression tests for slug collision in the local game folder scanner.

Covers: get_game_slugs_and_folders must not silently drop a folder when two
distinct folders slugify to the same key (e.g. "Game" and "game"), and
find_game_folder must locate a folder among colliding slugs.

lutris.scanners.lutris imports GUI-heavy modules that need cairo, which is not
available in this headless environment. Those modules are stubbed via sys.modules
for the lifetime of this test class only and are restored afterwards so other
test modules keep importing the real packages.
"""

import os
import sys
import types
import unittest
from tempfile import TemporaryDirectory

from lutris.util.strings import slugify  # noqa: E402  (GLib-only import, headless-safe)

_STUB_NAMES = [
    "lutris.api",
    "lutris.database.games",
    "lutris.installer.errors",
    "lutris.installer.interpreter",
    "lutris.services.lutris",
]


def _make_stub(modname, **attrs):
    module = types.ModuleType(modname)
    for name, value in attrs.items():
        setattr(module, name, value)
    return module


class TestScannerSlugCollision(unittest.TestCase):
    _original_modules = {}

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for name in _STUB_NAMES:
            cls._original_modules[name] = sys.modules.get(name)
        sys.modules["lutris.api"] = _make_stub(
            "lutris.api",
            get_api_games=lambda *a, **k: {},
            get_game_installers=lambda *a: [],
        )
        sys.modules["lutris.database.games"] = _make_stub(
            "lutris.database.games", get_games=lambda *a, **k: []
        )
        sys.modules["lutris.installer.errors"] = _make_stub(
            "lutris.installer.errors",
            MissingGameDependencyError=Exception,
            ScriptingError=Exception,
            LutrisError=Exception,
        )
        sys.modules["lutris.installer.interpreter"] = _make_stub(
            "lutris.installer.interpreter", ScriptInterpreter=object
        )
        sys.modules["lutris.services.lutris"] = _make_stub(
            "lutris.services.lutris", download_lutris_media=lambda *a, **k: None
        )
        from lutris.scanners.lutris import (  # noqa: E402
            find_game_folder,
            get_game_slugs_and_folders,
        )
        cls.find_game_folder = find_game_folder
        cls.get_game_slugs_and_folders = get_game_slugs_and_folders

    @classmethod
    def tearDownClass(cls):
        super().tearDownClass()
        sys.modules.pop("lutris.scanners.lutris", None)
        for name, original in cls._original_modules.items():
            if original is None:
                sys.modules.pop(name, None)
            else:
                sys.modules[name] = original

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
        self.assertIsNone(
            type(self).find_game_folder(
                self.dirname, {"slug": "nope", "aliases": []}, slugs_map
            )
        )


if __name__ == "__main__":
    unittest.main()
