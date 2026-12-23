import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

import requests

from lutris import settings
from lutris.config import LutrisConfig, write_game_config
from lutris.database import games, schema
from lutris.services.base import AuthTokenExpiredError
from lutris.services.egs import EGSGame, EpicGamesStoreService
from lutris.util.egs.egs_launcher import EGSLauncher


class TestImportInstalledEGSGames(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.directory = Path(directory.name)
        for name, value in {"DB_PATH": str(self.directory / "pga.db"), "CONFIG_DIR": str(self.directory)}.items():
            patcher = patch.object(settings, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        schema.syncdb()
        self.assertTrue((self.directory / "pga.db").is_file())
        (self.directory / "games").mkdir()
        self.prefix = self.directory / "prefix"
        self.manifests_path = self.prefix / "drive_c" / EGSLauncher.manifests_paths
        self.manifests_path.mkdir(parents=True)
        configpath = write_game_config("epic-games-store", {"game": {"exe": "EpicGamesLauncher.exe"}, "wine": {}})
        games.add_game(
            name="Epic Games Store",
            slug="epic-games-store",
            runner="wine",
            directory=str(self.prefix / "drive_c" / "Epic Games"),
            configpath=configpath,
        )

    def test_empty_parent_base_game_is_imported_once_and_dlc_is_not_imported(self):
        for app_name, title, parent in (
            ("base-game", "Base Game", ""),
            ("matching-game", "Matching Game", "matching-game"),
            ("dlc", "DLC", "base-game"),
        ):
            EGSGame.new_from_api(
                {"appName": app_name, "title": title, "namespace": "namespace", "catalogItemId": app_name + "-item"}
            ).save()
            manifest = {"AppName": app_name, "MainGameAppName": parent}
            (self.manifests_path / (app_name + ".item")).write_text(json.dumps(manifest), encoding="utf-8")

        with patch("lutris.services.egs.sync_media") as sync_media:
            service = EpicGamesStoreService()
            service.add_installed_games()
            self.assertCountEqual(sync_media.call_args.args[0], ["base-game", "matching-game"])
            imported = games.get_games(filters={"service": "egs"})
            service.add_installed_games()
            self.assertEqual(sync_media.call_args.args[0], [])
            self.assertEqual(games.get_games(filters={"service": "egs"}), imported)

        self.assertCountEqual([game["service_id"] for game in imported], ["base-game", "matching-game"])
        for game in imported:
            with self.subTest(app_name=game["service_id"]):
                self.assertEqual(game["installed"], 1)
                self.assertEqual(game["runner"], "wine")
                self.assertTrue((self.directory / "games" / (game["configpath"] + ".yml")).is_file())
                config = LutrisConfig(game_config_id=game["configpath"]).game_level
                self.assertEqual(config["game"]["exe"], "EpicGamesLauncher.exe")
                self.assertIn(
                    f"namespace%3A{game['service_id']}-item%3A{game['service_id']}?action=launch",
                    config["game"]["args"],
                )

    def test_import_from_prefix_root(self):
        entry = {"directory": str(self.prefix)}
        with (
            patch("lutris.services.egs.get_game_by_field", return_value=entry),
            patch("lutris.services.egs.EGSLauncher") as launcher,
            patch("lutris.services.egs.sync_media") as sync_media,
        ):
            launcher.return_value.iter_manifests.return_value = []
            EpicGamesStoreService().add_installed_games()
        launcher.assert_called_once_with(str(self.prefix))
        sync_media.assert_called_once_with([])


class TestEGSCatalogErrors(TestCase):
    def test_failed_catalog_request_is_not_treated_as_an_empty_library(self):
        for status in (401, 403, 429, 500):
            with self.subTest(status=status):
                service = EpicGamesStoreService()
                response = requests.Response()
                response.status_code = status
                response.url = "https://example.invalid/catalog"
                with patch.object(service, "session", Mock()) as session:
                    session.get.return_value = response
                    with self.assertRaises(requests.HTTPError):
                        service._get_batched_game_details([{"namespace": "test", "catalogItemId": "item"}])


class TestEGSRefresh(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.token = Path(directory.name) / "token"
        patcher = patch.object(EpicGamesStoreService, "token_path", str(self.token))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.token.write_text('{"access_token":"old","refresh_token":"refresh"}', encoding="utf-8")
        self.service = EpicGamesStoreService()
        self.service.session = Mock(headers={})

    @staticmethod
    def response(status, data):
        response = requests.Response()
        response.status_code = status
        response._content = json.dumps(data).encode()
        response.url = "https://example.invalid/"
        return response

    def test_transient_errors_do_not_request_login(self):
        for code in (403, 429, 503):
            with self.subTest(code=code):
                self.service.session.get.return_value = self.response(code, {"errorMessage": "unavailable"})
                with self.assertRaises(requests.HTTPError):
                    self.service.load()
                self.service.session.post.assert_not_called()

    def test_timeout_does_not_request_login(self):
        self.service.session.get.side_effect = requests.Timeout()
        with self.assertRaises(requests.Timeout):
            self.service.load()

    def test_reverify_after_refresh(self):
        self.service.session.get.side_effect = [self.response(401, {}), self.response(200, {"account_id": "id"})]
        self.service.session.post.return_value = self.response(200, {"access_token": "new", "refresh_token": "next"})
        self.assertEqual(self.service.resume_session(), {"account_id": "id"})
        self.assertEqual(self.service.session.headers["Authorization"], "bearer new")
        self.assertEqual(json.loads(self.token.read_text())["access_token"], "new")
        self.assertEqual(self.token.stat().st_mode & 0o077, 0)

    def test_rejected_refresh_requests_login(self):
        self.service.session.get.return_value = self.response(401, {})
        self.service.session.post.return_value = self.response(400, {"error": "invalid_grant"})
        with self.assertRaises(AuthTokenExpiredError):
            self.service.load()

    def test_invalid_token_does_not_overwrite_file(self):
        self.service.session.post.return_value = self.response(200, {"error": "unavailable"})
        with self.assertRaises(ValueError):
            self.service.start_session()
        self.assertEqual(json.loads(self.token.read_text()), self.service.session_data)

    def test_failed_replace_leaves_only_old_credentials(self):
        self.service.session.post.return_value = self.response(200, {"access_token": "new", "refresh_token": "next"})
        with patch("lutris.services.base.os.replace", side_effect=OSError()), self.assertRaises(OSError):
            self.service.start_session()
        self.assertEqual(list(self.token.parent.iterdir()), [self.token])
        self.assertEqual(json.loads(self.token.read_text())["access_token"], "old")
        self.assertEqual(self.service.session_data["access_token"], "old")

    def test_repeated_cursor_stops_pagination(self):
        page = self.response(200, {"records": [], "responseMetadata": {"nextCursor": "again"}})
        self.service.session.get.side_effect = [page, page]
        with patch.object(self.service, "resume_session"), self.assertRaisesRegex(ValueError, "cursor"):
            self.service.load()

    def test_malformed_game_aborts_import(self):
        with (
            patch.object(self.service, "get_library", return_value=[{"appName": "broken"}]),
            self.assertRaises(KeyError),
        ):
            self.service.load()

    def test_pagination_collects_all_pages(self):
        first = {"catalogItemId": "1", "namespace": "a", "appName": "one"}
        second = {"catalogItemId": "2", "namespace": "b", "appName": "two"}
        self.service.session.get.side_effect = [
            self.response(200, {"records": [first], "responseMetadata": {"nextCursor": "next"}}),
            self.response(200, {"records": [second], "responseMetadata": {}}),
            self.response(200, {"1": {"title": "One"}}),
            self.response(200, {"2": {"title": "Two"}}),
        ]
        with patch.object(self.service, "resume_session"):
            self.assertEqual([game["appName"] for game in self.service.get_library()], ["one", "two"])
        self.assertEqual(self.service.session.get.call_args_list[1].kwargs["params"]["cursor"], "next")
