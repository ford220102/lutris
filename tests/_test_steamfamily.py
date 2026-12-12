"""Tests for the Steam Family service."""

import unittest
from unittest.mock import Mock, patch

import requests

from lutris.services.base import AuthTokenExpiredError
from lutris.services.steamfamily import SteamFamilyService


class TestSteamFamilyAccessToken(unittest.TestCase):
    def test_extract_access_token(self):
        self.assertEqual(
            SteamFamilyService.extract_access_token({"data": {"webapi_token": "test-token"}}),
            "test-token",
        )

    def test_extract_access_token_rejects_invalid_payloads(self):
        invalid_payloads = [
            [],
            {"data": []},
            {"data": {}},
            {"data": {"webapi_token": 123}},
            {"response": {"webapi_token": "test-token"}},
        ]

        for token_data in invalid_payloads:
            with self.subTest(token_data=token_data):
                self.assertEqual(SteamFamilyService.extract_access_token(token_data), "")


class TestSteamFamilyLibrary(unittest.TestCase):
    def setUp(self):
        for target, value in (("get_active_steamid64", "123"), ("SteamFamilyService.load_access_token", "test-token")):
            patcher = patch("lutris.services.steamfamily." + target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.service = SteamFamilyService()
        self.service.include_own_games = False
        self.service.session = Mock()
        self.service.match_games = Mock()
        self.service.fetch_access_token = Mock()

    @staticmethod
    def response(data, status=200):
        result = Mock(status_code=status, ok=status < 400)
        result.json.return_value = {"response": data}
        return result

    def test_group_id_without_false_flag(self):
        self.service.session.get.side_effect = [self.response({"family_groupid": "42"}), self.response({"apps": []})]
        self.assertEqual(self.service.load(), [])
        self.assertEqual(self.service.session.get.call_args.kwargs["params"]["family_groupid"], "42")
        self.service.fetch_access_token.assert_not_called()

    def test_invalid_or_missing_group_does_not_refresh_credentials(self):
        for payload, error in (({}, ValueError), ({"is_not_member_of_any_group": True}, RuntimeError)):
            with self.subTest(payload=payload), self.assertRaises(error):
                self.service.session.get.return_value = self.response(payload)
                self.service.load()
        self.service.fetch_access_token.assert_not_called()

    def test_missing_steam_id_aborts_reload(self):
        with (
            patch("lutris.services.steamfamily.get_active_steamid64", return_value=None),
            self.assertRaises(RuntimeError),
        ):
            self.service.load()
        self.service.session.get.assert_not_called()

    def test_non_auth_errors_leave_session_alone(self):
        for code in (403, 429, 503):
            with self.subTest(code=code), self.assertRaisesRegex(RuntimeError, str(code)):
                self.service.session.get.return_value = self.response({}, code)
                self.service.load()
        self.service.fetch_access_token.assert_not_called()

    def test_network_error_does_not_expose_token(self):
        self.service.session.get.side_effect = requests.Timeout("url?access_token=test-token")
        with self.assertRaises(RuntimeError) as error:
            self.service.load()
        self.assertNotIn("test-token", str(error.exception))
        self.service.fetch_access_token.assert_not_called()

    def test_retry_401_once(self):
        self.service.session.get.return_value = self.response({}, 401)
        with self.assertRaises(AuthTokenExpiredError):
            self.service.load()
        self.service.fetch_access_token.assert_called_once()
        self.assertEqual(self.service.session.get.call_count, 2)

    def test_failure_after_refresh_is_not_mislabeled(self):
        self.service.session.get.side_effect = [self.response({}, 401), self.response({}, 503)]
        with self.assertRaisesRegex(RuntimeError, "503"):
            self.service.load()
        self.service.fetch_access_token.assert_called_once()

    def test_invalid_app_list_cannot_replace_cache(self):
        self.service.session.get.side_effect = [self.response({"family_groupid": "42"}), self.response({"apps": {}})]
        with self.assertRaises(ValueError):
            self.service.load()
        self.service.match_games.assert_not_called()

    def test_own_games_with_different_id_types_are_not_duplicated(self):
        self.service.include_own_games = True
        self.service.session.get.side_effect = [
            self.response({"family_groupid": "42"}),
            self.response({"apps": [{"appid": 42}]}),
        ]
        with patch("lutris.services.steamfamily.get_steam_library", return_value=[{"appid": "42"}]):
            self.assertEqual(self.service.get_library(), [{"appid": 42}])
