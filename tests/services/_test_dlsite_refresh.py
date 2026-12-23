"""Regression tests for library refresh failures. All network calls are mocked."""

from unittest import TestCase
from unittest.mock import patch

from lutris.services.base import AuthTokenExpiredError
from lutris.services.dlsite import DlsiteService
from lutris.util.http import HTTPError, UnauthorizedAccessError


class TestDlsiteRefreshErrors(TestCase):
    def setUp(self):
        self.service = DlsiteService()
        for name, value in (("is_authenticated", True), ("load_cookies", None)):
            patcher = patch.object(self.service, name, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_expired_session_is_reported(self):
        for error in (UnauthorizedAccessError("expired"), HTTPError("expired", code=401)):
            with (
                self.subTest(error=type(error).__name__),
                patch("lutris.services.dlsite.Request.get", side_effect=error),
                self.assertRaises(AuthTokenExpiredError),
            ):
                self.service.is_connected()

    def test_session_check_failure_propagates(self):
        with (
            patch("lutris.services.dlsite.Request.get", side_effect=HTTPError("offline")),
            self.assertRaises(HTTPError),
        ):
            self.service.load()

    def test_purchase_failure_propagates(self):
        for error in (HTTPError("offline"), HTTPError("unavailable", code=503)):
            with (
                self.subTest(code=error.code),
                patch("lutris.services.dlsite.Request.get", side_effect=error),
                self.assertRaises(HTTPError),
            ):
                self.service.get_purchases()

    def test_expired_purchase_request_is_reported(self):
        with (
            patch("lutris.services.dlsite.Request.get", side_effect=UnauthorizedAccessError("expired")),
            self.assertRaises(AuthTokenExpiredError),
        ):
            self.service.get_purchases()

    def test_failed_later_batch_does_not_return_partial_results(self):
        with patch("lutris.services.dlsite.Request") as request:
            request.return_value.json = {"works": [{"workno": "example"}]}
            request.return_value.post.side_effect = [None, HTTPError("offline")]
            with self.assertRaises(HTTPError):
                self.service.get_works([str(i) for i in range(51)])

    def test_expired_batch_request_is_reported(self):
        with (
            patch("lutris.services.dlsite.Request.post", side_effect=UnauthorizedAccessError("expired")),
            self.assertRaises(AuthTokenExpiredError),
        ):
            self.service.get_works(["example"])

    def test_invalid_sales_are_not_an_empty_library(self):
        for data in (None, {}, {"error": "offline"}, [{}]):
            with self.subTest(data=data), patch("lutris.services.dlsite.Request") as request:
                request.return_value.json = data
                with self.assertRaises(ValueError):
                    self.service.get_library()

    def test_empty_sales_are_valid(self):
        with patch("lutris.services.dlsite.Request") as request:
            request.return_value.json = []
            self.assertEqual(self.service.get_library(), [])

    def test_missing_works_is_not_an_empty_batch(self):
        with patch("lutris.services.dlsite.Request") as request:
            request.return_value.json = {}
            with self.assertRaises(ValueError):
                self.service.get_works(["example"])

    def test_disconnected_load_fails(self):
        with patch.object(self.service, "is_connected", return_value=False), self.assertRaises(AuthTokenExpiredError):
            self.service.load()
