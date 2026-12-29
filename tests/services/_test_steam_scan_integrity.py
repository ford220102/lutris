import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lutris import settings
from lutris.config import write_game_config
from lutris.database import games, schema
from lutris.services.steam import SteamGame, SteamService
from lutris.util.steam import config

BASE_CONFIG = '"InstallConfigStore"\n{\n"Software"\n{\n"Valve"\n{\n"Steam"\n{\n}\n}\n}\n}\n'


class TestSteamScanIntegrity(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        self.steamapps = self.directory / "steamapps"
        self.steamapps.mkdir()
        (self.directory / "games").mkdir()
        self.config_dir = self.directory / "config"
        self.config_dir.mkdir()
        self.config_file = self.config_dir / "config.vdf"
        self.config_file.write_text(BASE_CONFIG, encoding="utf-8")
        self.lib_file = self.config_dir / "libraryfolders.vdf"
        self.library = '"libraryfolders"\n{\n"0"\n{\n"path" "%s"\n}\n' % self.directory
        self.lib_file.write_text(self.library + "}\n", encoding="utf-8")
        for patcher in (
            patch.object(settings, "DB_PATH", str(self.directory / "pga.db")),
            patch.object(settings, "CONFIG_DIR", str(self.directory)),
            patch.object(config, "STEAM_DATA_DIRS", (str(self.directory),)),
            patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            patch("lutris.game.xdgshortcuts.remove_launcher"),
            patch("lutris.util.xdgshortcuts.get_launcher_path", self.get_launcher_path),
            patch("lutris.util.xdgshortcuts.get_menu_launcher_path", self.get_launcher_path),
            patch("lutris.services.steam.sync_media"),
        ):
            patcher.start()
            self.addCleanup(patcher.stop)
        p = patch("lutris.game.remove_steam_shortcut")
        self.remove_steam_shortcut = p.start()
        self.addCleanup(p.stop)
        schema.syncdb()
        SteamGame.new_from_steam_game({"appid": "123", "name": "Available game"}).save()
        SteamGame.new_from_steam_game({"appid": "999", "name": "Existing game"}).save()
        configpath = write_game_config("existing-test", {"game": {"appid": "999"}, "system": {"env": {"TEST": "1"}}})
        self.existing = games.add_game(
            name="Existing game",
            slug="existing-game",
            runner="steam",
            installed=1,
            configpath=configpath,
            service="steam",
            service_id="999",
            playtime=1,
        )
        self.existing_config = self.directory / "games" / (configpath + ".yml")
        self.existing_bytes = self.existing_config.read_bytes()
        (self.steamapps / "appmanifest_123.acf").write_text(
            '"AppState"\n{\n"appid" "123"\n"name" "Available game"\n"StateFlags" "4"\n}\n',
            encoding="utf-8",
        )

    def get_launcher_path(self, slug, game_id):
        return str(self.directory / f"{slug}-{game_id}.desktop")

    def assert_partial_import_preserved(self):
        self.assertEqual(games.get_game_by_field(self.existing, "id")["installed"], 1)
        self.assertEqual(self.existing_config.read_bytes(), self.existing_bytes)
        self.remove_steam_shortcut.assert_not_called()
        imported = games.get_games(filters={"service": "steam", "service_id": "123"})
        self.assertEqual(len(imported), 1)
        self.assertEqual(imported[0]["installed"], 1)

    def test_truncated_library_vdf_preserves_existing_and_imports_available(self):
        self.lib_file.write_text(self.library + '"1', encoding="utf-8")
        SteamService().add_installed_games()
        self.assert_partial_import_preserved()

    def test_permission_error_preserves_import_from_other_sources(self):
        original_open = open

        def guarded_open(path, *args, **kwargs):
            if os.fspath(path) == str(self.config_file):
                raise PermissionError("synthetic blocked legacy config")
            return original_open(path, *args, **kwargs)

        with patch("builtins.open", side_effect=guarded_open):
            SteamService().add_installed_games()
        self.assert_partial_import_preserved()

    def test_missing_extra_path_does_not_abort_available_import(self):
        with patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": str(self.directory / "not-mounted")}):
            SteamService().add_installed_games()
        self.assert_partial_import_preserved()

    def test_case_collision_preserves_existing_and_imports_other_library(self):
        good = self.directory / "good"
        ambiguous = self.directory / "ambiguous"
        good_apps = good / "steamapps"
        good_apps.mkdir(parents=True)
        (ambiguous / "steamapps").mkdir(parents=True)
        (self.steamapps / "appmanifest_123.acf").rename(good_apps / "appmanifest_123.acf")
        self.lib_file.write_text(
            self.library
            + f'"1" {{"path" "/not-mounted" "Path" "{ambiguous}"}} '
            + f'"2" {{"PATH" "{good}"}} }}',
            encoding="utf-8",
        )
        self.assertIsNotNone(SteamService().add_installed_games())
        self.assert_partial_import_preserved()

    def test_invalid_utf8_imports_complete_external_entry_and_preserves_existing(self):
        good = self.directory / "good"
        good_apps = good / "steamapps"
        good_apps.mkdir(parents=True)
        (self.steamapps / "appmanifest_123.acf").rename(good_apps / "appmanifest_123.acf")
        prefix = self.library + f'"1" {{"path" "{good}"}} '
        self.lib_file.write_bytes(prefix.encode() + b'\xff"2" {} }')
        self.assertIsNotNone(SteamService().add_installed_games())
        self.assert_partial_import_preserved()
