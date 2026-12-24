"""Regression tests for importing game archives without replacing existing data."""

import json
import sqlite3
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import Mock, patch

from gi.repository import GLib

from lutris import settings
from lutris.config import write_game_config
from lutris.database import games
from lutris.game import import_game
from lutris.gui.application import LutrisApplication
from tests._test_pga import DatabaseTester


class TestGameImport(DatabaseTester):
    def setUp(self):
        super().setUp()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config = self.root / "config"
        (self.config / "games").mkdir(parents=True)
        patcher = patch.object(settings, "CONFIG_DIR", str(self.config))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.source = self.root / "source" / "game"
        self.source.mkdir(parents=True)
        (self.source / "game.bin").write_bytes(b"archived game")
        self.destination = self.root / "library"
        self.destination.mkdir()
        self.archive = self.root / "demo.tar.xz"
        self.config_id = write_game_config("demo", {"game": {"exe": "/current/game.bin"}})
        self.old_config = self.config / "games" / f"{self.config_id}.yml"
        self.old_data = self.old_config.read_bytes()
        self.old_id = games.add_game(
            name="Existing",
            slug="demo",
            runner="linux",
            installed=1,
            directory="/current",
            configpath=self.config_id,
        )
        self.metadata = {
            "name": "Demo",
            "runner": "linux",
            "slug": "demo",
            "platform": "Linux",
            "directory": "/archived/game",
            "installed": 1,
            "year": None,
            "lastplayed": 0,
            "configpath": self.config_id,
            "playtime": 0.0,
            "service": None,
            "service_id": None,
            "config": {"game": {"exe": "/archived/game/game.bin", "other": "/archived/game-other/file"}},
        }

    def build_archive(self, metadata=True):
        if metadata:
            (self.source / "demo.lutris").write_text(json.dumps(self.metadata), encoding="utf-8")
        with tarfile.open(self.archive, "w:xz") as archive:
            archive.add(self.source, arcname="game")

    def get_imported_game(self):
        return next(game for game in games.get_games_by_slug("demo") if game["id"] != self.old_id)

    def test_existing_config_is_never_replaced(self):
        self.build_archive()
        import_game(str(self.archive), str(self.destination))
        self.assertEqual(self.old_config.read_bytes(), self.old_data)
        imported = self.get_imported_game()
        self.assertNotEqual(imported["configpath"], self.config_id)
        self.assertEqual((Path(imported["directory"]) / "game.bin").read_bytes(), b"archived game")

    def test_existing_destination_folder_is_never_merged(self):
        existing = self.destination / "game"
        existing.mkdir()
        (existing / "game.bin").write_bytes(b"existing game")
        self.build_archive()
        import_game(str(self.archive), str(self.destination))
        self.assertEqual((existing / "game.bin").read_bytes(), b"existing game")
        self.assertNotEqual(Path(self.get_imported_game()["directory"]), existing)

    def test_config_identifier_from_archive_is_not_used_as_path(self):
        sentinel = self.config / "sentinel.yml"
        sentinel.write_bytes(b"existing sentinel")
        self.metadata["configpath"] = "../sentinel"
        self.build_archive()
        import_game(str(self.archive), str(self.destination))
        self.assertEqual(sentinel.read_bytes(), b"existing sentinel")

    def test_missing_metadata_leaves_no_imported_files(self):
        self.build_archive(metadata=False)
        with self.assertRaises(RuntimeError):
            import_game(str(self.archive), str(self.destination))
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(len(games.get_games_by_slug("demo")), 1)

    def test_relocation_preserves_neighbouring_absolute_path(self):
        import yaml

        self.build_archive()
        import_game(str(self.archive), str(self.destination))
        imported = self.get_imported_game()
        config_file = self.config / "games" / f"{imported['configpath']}.yml"
        config = yaml.safe_load(config_file.read_text(encoding="utf-8"))
        self.assertEqual(config["game"]["exe"], str(Path(imported["directory"]) / "game.bin"))
        self.assertEqual(config["game"]["other"], "/archived/game-other/file")
        self.assertEqual(config_file.stat().st_mode & 0o777, 0o600)

    def test_database_failure_removes_only_new_import_files(self):
        self.build_archive()
        with patch("lutris.game.games_db.add_game", side_effect=OSError("database unavailable")):
            with self.assertRaises(OSError):
                import_game(str(self.archive), str(self.destination))
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(list((self.config / "games").iterdir()), [self.old_config])
        self.assertEqual(self.old_config.read_bytes(), self.old_data)

    def test_unsafe_legacy_extraction_is_refused(self):
        self.build_archive()
        with patch("lutris.game.extract.TARFILE_HAS_FILTERS", False):
            with self.assertRaises(RuntimeError):
                import_game(str(self.archive), str(self.destination))
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_external_symlinks_are_refused(self):
        outside = self.root / "private"
        outside.write_bytes(b"untouched")
        (self.source / "link").symlink_to(outside)
        self.build_archive()
        with self.assertRaises(tarfile.FilterError):
            import_game(str(self.archive), str(self.destination))
        self.assertEqual(outside.read_bytes(), b"untouched")
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_two_imports_receive_separate_folders_and_config_ids(self):
        self.build_archive()
        import_game(str(self.archive), str(self.destination))
        import_game(str(self.archive), str(self.destination))
        imported = [game for game in games.get_games_by_slug("demo") if game["id"] != self.old_id]
        self.assertEqual(len(imported), 2)
        self.assertNotEqual(imported[0]["directory"], imported[1]["directory"])
        self.assertNotEqual(imported[0]["configpath"], imported[1]["configpath"])
        self.assertEqual(self.old_config.read_bytes(), self.old_data)

    def run_import_cli(self, with_destination=True):
        options = GLib.VariantDict.new(None)
        options.insert_value("import", GLib.Variant("s", str(self.archive)))
        if with_destination:
            options.insert_value("dest", GLib.Variant("s", str(self.destination)))
        command_line = Mock()
        command_line.get_options_dict.return_value = options
        app = Mock()
        app._print = LutrisApplication._print
        with (
            patch("lutris.gui.application.init_lutris"),
            patch("lutris.gui.application.migrate"),
            patch("lutris.gui.application.run_all_checks"),
        ):
            status = LutrisApplication.do_command_line(app, command_line)
        return status, command_line.do_print_literal.call_args

    def test_import_cli_missing_dest_is_not_success(self):
        self.build_archive()
        status, output = self.run_import_cli(with_destination=False)
        self.assertEqual(status, 1)
        self.assertIn("destination", output.args[1])
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_import_cli_rejected_archive_reports_failure(self):
        self.build_archive(metadata=False)
        status, output = self.run_import_cli()
        self.assertEqual(status, 1)
        self.assertIn("configuration", output.args[1])
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_import_cli_invalid_tar_reports_failure(self):
        self.archive.write_bytes(b"not a tar file")
        status, output = self.run_import_cli()
        self.assertEqual(status, 1)
        self.assertIsNotNone(output)
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_import_cli_success_registers_game(self):
        self.build_archive()
        status, _output = self.run_import_cli()
        self.assertEqual(status, 0)
        self.assertNotEqual(self.get_imported_game()["configpath"], self.config_id)
        self.assertEqual(self.old_config.read_bytes(), self.old_data)

    def test_import_cli_database_failure_reports_failure(self):
        self.build_archive()
        with patch("lutris.game.games_db.add_game", side_effect=sqlite3.OperationalError("database unavailable")):
            status, output = self.run_import_cli()
        self.assertEqual(status, 1)
        self.assertIn("database unavailable", output.args[1])
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(self.old_config.read_bytes(), self.old_data)
