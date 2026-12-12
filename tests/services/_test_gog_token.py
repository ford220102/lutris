"""Tests for GOGService.request_token() error handling."""

import unittest
from unittest.mock import patch

from lutris.services.gog import GOGService
from lutris.util.http import HTTPError


class TestGOGRequestTokenErrors(unittest.TestCase):
    def setUp(self):
        self.service = GOGService()

    def _request_token_failing_with(self, error):
        with (
            patch("lutris.services.gog.Request.get", side_effect=error),
            patch.object(self.service, "logout") as logout,
        ):
            try:
                self.service.request_token(refresh_token="refresh")
            finally:
                self.logout_called = logout.called

    def test_connection_failure_keeps_credentials(self):
        error = HTTPError("Unable to connect to server https://auth.gog.com/token: offline")
        with self.assertRaises(HTTPError):
            self._request_token_failing_with(error)
        self.assertFalse(self.logout_called)

    def test_server_error_keeps_credentials(self):
        with self.assertRaises(HTTPError):
            self._request_token_failing_with(HTTPError("HTTP Error 503", code=503))
        self.assertFalse(self.logout_called)

    def test_rejected_token_logs_out(self):
        with self.assertLogs("lutris.util.log", level="ERROR"):
            self._request_token_failing_with(HTTPError("HTTP Error 400: Bad Request", code=400))
        self.assertTrue(self.logout_called)

    def test_transient_client_errors_keep_credentials(self):
        for code in (408, 429):
            with self.subTest(code=code):
                with self.assertRaises(HTTPError):
                    self._request_token_failing_with(HTTPError("retry later", code=code))
                self.assertFalse(self.logout_called)

    def test_invalid_token_does_not_replace_credentials(self):
        with patch("lutris.services.gog.Request") as request, patch.object(self.service, "_save_token") as save:
            request.return_value.json = {"error": "unavailable"}
            with self.assertRaises(ValueError):
                self.service.request_token(refresh_token="refresh")
            save.assert_not_called()

    def test_profile_failure_reaches_reload(self):
        with (
            patch.object(self.service, "is_authenticated", return_value=True),
            patch.object(self.service, "get_user_data", side_effect=HTTPError("offline")),
            self.assertRaises(HTTPError),
        ):
            self.service.load()
