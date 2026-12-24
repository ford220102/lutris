"""Regression tests for the game archive exporter."""

import json
import os
import tarfile
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from lutris import settings
from lutris.config import write_game_config
from lutris.database import games
from lutris.game import export_game
from tests._test_pga import DatabaseTester


class TestGameExport(DatabaseTester):
    def setUp(self):
        super().setUp()
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        config = self.root / "config"
        (config / "games").mkdir(parents=True)
        patcher = patch.object(settings, "CONFIG_DIR", str(config))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.game = self.root / "game"
        self.game.mkdir()
        (self.game / "game.bin").write_bytes(b"game")
        self.destination = self.root / "backup"
        self.destination.mkdir()
        self.archive = self.destination / "demo.tar.xz"
        self.game_id = games.add_game(
            name="Demo",
            slug="demo",
            runner="linux",
            installed=1,
            directory=str(self.game),
            configpath=write_game_config("demo", {"game": {"exe": str(self.game / "game.bin")}}),
        )

    def test_export_contains_game_and_metadata_without_writing_source(self):
        export_game("demo", str(self.destination))
        self.assertEqual(list(self.game.iterdir()), [self.game / "game.bin"])
        with tarfile.open(self.archive) as archive:
            self.assertEqual(archive.extractfile("game/game.bin").read(), b"game")
            metadata = json.load(archive.extractfile("game/demo.lutris"))
            self.assertEqual(metadata["id"], self.game_id)
            self.assertEqual(metadata["config"]["game"]["exe"], str(self.game / "game.bin"))

    def test_existing_archive_is_never_overwritten(self):
        self.archive.write_bytes(b"existing backup")
        with self.assertRaises((FileExistsError, RuntimeError)):
            export_game("demo", str(self.destination))
        self.assertEqual(self.archive.read_bytes(), b"existing backup")
        self.assertEqual(list(self.game.iterdir()), [self.game / "game.bin"])

    def test_existing_metadata_is_never_overwritten(self):
        old = self.game / "demo.lutris"
        old.write_bytes(b"existing file")
        with self.assertRaises((FileExistsError, RuntimeError)):
            export_game("demo", str(self.destination))
        self.assertEqual(old.read_bytes(), b"existing file")
        self.assertFalse(self.archive.exists())

    def test_symlink_is_preserved_without_reading_target(self):
        external = self.root / "outside"
        external.write_bytes(b"external")
        (self.game / "link").symlink_to(external)
        export_game("demo", str(self.destination))
        with tarfile.open(self.archive) as archive:
            self.assertTrue(archive.getmember("game/link").issym())
            self.assertEqual(archive.getmember("game/link").linkname, str(external))

    def test_destination_inside_game_is_refused(self):
        target = self.game / "nested"
        target.mkdir()
        with self.assertRaises(RuntimeError):
            export_game("demo", str(target))
        self.assertEqual(list(target.iterdir()), [])

    def test_archive_failure_leaves_no_partial_file(self):
        with patch("tarfile.TarFile.add", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                export_game("demo", str(self.destination))
        self.assertEqual(list(self.destination.iterdir()), [])
        self.assertEqual(list(self.game.iterdir()), [self.game / "game.bin"])

    def test_archive_is_private(self):
        export_game("demo", str(self.destination))
        self.assertEqual(self.archive.stat().st_mode & 0o777, 0o600)

    def test_special_file_is_refused_without_leaving_archive(self):
        os.mkfifo(self.game / "fifo")
        with self.assertRaises(RuntimeError):
            export_game("demo", str(self.destination))
        self.assertEqual(list(self.destination.iterdir()), [])

    def test_archive_appearing_during_export_is_never_overwritten(self):
        real_link = os.link

        def concurrent_link(source, destination):
            self.archive.write_bytes(b"concurrent backup")
            return real_link(source, destination)

        with patch("lutris.game.os.link", side_effect=concurrent_link):
            with self.assertRaises(FileExistsError):
                export_game("demo", str(self.destination))
        self.assertEqual(self.archive.read_bytes(), b"concurrent backup")
        self.assertEqual(list(self.destination.iterdir()), [self.archive])

    def test_ambiguous_installed_folder_is_refused(self):
        games.add_game(name="Duplicate", slug="demo", runner="linux", installed=1, directory=str(self.game))
        with self.assertRaises(RuntimeError):
            export_game("demo", str(self.destination))
        self.assertFalse(self.archive.exists())
