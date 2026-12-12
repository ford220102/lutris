from unittest import TestCase
from unittest.mock import patch

from lutris.services.base import AuthTokenExpiredError
from lutris.services.lutris import LutrisService
from lutris.services.steam import SteamService
from lutris.services.ubisoft import UbisoftConnectService
from lutris.services.zoom import ZoomService
from lutris.util.http import HTTPError, UnauthorizedAccessError


class TestLoadRaisesOnFailure(TestCase):
    """load() must raise when it can't fetch the library, so start_reload() restores the previous
    games, rather than returning quietly and leaving the library empty"""

    def test_steam_without_steamid(self):
        with patch("lutris.services.steam.get_active_steamid64", return_value=None):
            with self.assertRaises(RuntimeError):
                SteamService().load()

    def test_lutris_library_request_fails(self):
        with (
            patch("lutris.services.lutris.read_api_key", return_value={"token": "abc"}),
            patch("lutris.util.http.Request.get", side_effect=HTTPError("Unavailable", code=503)),
        ):
            with self.assertRaises(HTTPError):
                LutrisService().load()

    def test_zoom_transient_connection_failure_propagates(self):
        for error in (HTTPError("Timeout"), HTTPError("Unavailable", code=503)):
            with self.subTest(error=error):
                service = ZoomService()
                with (
                    patch.object(service, "is_authenticated", return_value=True),
                    patch.object(service, "make_request", side_effect=error),
                    patch.object(service, "get_library") as get_library,
                ):
                    for action in (service.is_connected, service.load):
                        with self.assertRaises(HTTPError) as raised:
                            action()
                        self.assertIs(raised.exception, error)
                    get_library.assert_not_called()

    def test_zoom_expired_token_still_requires_login(self):
        service = ZoomService()
        with (
            patch.object(service, "is_authenticated", return_value=True),
            patch.object(service, "make_request", side_effect=UnauthorizedAccessError),
        ):
            self.assertFalse(service.is_connected())

    def test_ubisoft_authorisation_fails(self):
        service = UbisoftConnectService()
        with (
            patch.object(service, "load_credentials", return_value={}),
            patch.object(service.client, "authorise_with_stored_credentials", side_effect=RuntimeError("Session lost")),
        ):
            with self.assertRaises(AuthTokenExpiredError):
                service.load()


class TestSteamMetadata(TestCase):
    def test_missing_playtime_preserves_existing_value(self):
        with (
            patch("lutris.services.base.BaseService.match_game"),
            patch("lutris.services.steam.sql.db_update") as update,
        ):
            SteamService().match_game({"appid": 1, "details": "{}"}, None)
            update.assert_not_called()

    def test_zero_playtime_is_not_missing(self):
        with (
            patch("lutris.services.base.BaseService.match_game"),
            patch("lutris.services.steam.get_games", return_value=[{"id": 8}]),
            patch("lutris.services.steam.sql.db_update") as update,
        ):
            SteamService().match_game({"appid": 1, "details": '{"playtime_forever": 0}'}, None)
            self.assertEqual(update.call_args.args[2], {"playtime": 0})

    def test_exclude_runtime_with_numeric_appid(self):
        with (
            patch("lutris.services.steam.get_active_steamid64", return_value="1"),
            patch("lutris.services.steam.get_steam_library", return_value=[{"appid": 228980}]),
            patch.object(SteamService, "match_games"),
            patch("lutris.services.steam.SteamGame.new_from_steam_game") as create,
        ):
            SteamService().load()
            create.assert_not_called()
