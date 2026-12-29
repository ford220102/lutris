"""Regression tests for independent configuration IDs during a batch import."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from lutris import settings
from lutris.config import duplicate_game_config, make_game_config_id, rename_config, write_game_config
from lutris.database import games, schema
from lutris.util.yaml import read_yaml_from_file


class TestGameConfigIds(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.config_dir = self.root / "games"
        self.config_dir.mkdir()
        patcher = patch.multiple(
            settings, DB_PATH=str(self.root / "pga.db"), CONFIG_DIR=str(self.root), GAME_CONFIG_DIR=str(self.config_dir)
        )
        patcher.start()
        self.addCleanup(patcher.stop)
        schema.syncdb()

    def test_batch_same_slug_creates_independent_configs_and_database_rows(self):
        # LutrisInstaller.save writes a config, then calls add_or_update.
        # Two installs during one frozen second must not overwrite one another.
        records = []
        with patch("time.time", return_value=1700000000.0):
            for folder in ("Game", "game"):
                config = {"game": {"exe": str(self.root / folder / "game.exe")}}
                config_id = write_game_config("canonical-installer", config)
                game_id = games.add_or_update(
                    name="Game",
                    slug="canonical-slug",
                    runner="linux",
                    installed=1,
                    directory=str(self.root / folder),
                    configpath=config_id,
                )
                records.append((config_id, game_id, config))
        self.assertNotEqual(records[0][0], records[1][0])
        self.assertNotEqual(records[0][1], records[1][1])
        self.assertEqual(len(games.get_games()), 2)
        for config_id, game_id, config in records:
            self.assertTrue(config_id.rsplit("-", 1)[1].isdigit())
            self.assertEqual(read_yaml_from_file(str(self.config_dir / f"{config_id}.yml")), config)
            self.assertEqual(games.get_game_by_field(game_id, "id")["configpath"], config_id)

    def test_ids_before_writing_are_independent(self):
        with patch("time.time", return_value=1700000000.0):
            self.assertEqual(len({make_game_config_id("game") for _ in range(32)}), 32)

    def test_parallel_allocation_before_writing_is_independent(self):
        with patch("time.time", return_value=1700000000.0), ThreadPoolExecutor(max_workers=8) as pool:
            config_ids = list(pool.map(make_game_config_id, ["game"] * 64))
        self.assertEqual(len(set(config_ids)), 64)

    def test_existing_config_and_dangling_symlink_are_not_reused(self):
        existing_file = self.config_dir / "game-1.yml"
        existing_file.write_text("original", encoding="utf-8")
        existing_link = self.config_dir / "game-2.yml"
        existing_link.symlink_to(self.root / "no-such-target")
        with patch("lutris.config.uuid.uuid4", side_effect=[uuid.UUID(int=i) for i in [1, 2, 3]]):
            self.assertEqual(make_game_config_id("game"), "game-3")
        self.assertEqual(existing_file.read_text(encoding="utf-8"), "original")
        self.assertTrue(existing_link.is_symlink())

    def test_duplicate_and_legacy_rename_preserve_original_yaml(self):
        config = {"game": {"exe": "/fixture/game.exe"}}
        legacy_id = "old-slug-1700000000"
        legacy_file = self.config_dir / f"{legacy_id}.yml"
        legacy_file.write_text("game:\n  exe: /fixture/game.exe\n", encoding="utf-8")
        new_id = rename_config(legacy_id, "new-slug")
        self.assertEqual(new_id, "new-slug-1700000000")
        self.assertFalse(legacy_file.exists())
        with patch("time.time", return_value=1700000000.0):
            duplicate_id = duplicate_game_config("new-slug", new_id)
        self.assertNotEqual(duplicate_id, new_id)
        self.assertEqual(read_yaml_from_file(str(self.config_dir / f"{new_id}.yml")), config)
        self.assertEqual(read_yaml_from_file(str(self.config_dir / f"{duplicate_id}.yml")), config)
