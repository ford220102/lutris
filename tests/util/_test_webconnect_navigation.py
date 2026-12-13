"""Check that an HTTP error page cannot complete the service login dialog."""

from unittest import TestCase
from unittest.mock import Mock

from lutris.gui.dialogs.webconnect_dialog import WebConnectDialog, WebKit2


class TestWebConnectNavigation(TestCase):
    def setUp(self):
        self.dialog = Mock()
        self.dialog.service.scripts = {}
        self.dialog.service.requires_login_page = False
        self.dialog.service.is_login_complete.return_value = True
        self.dialog.service.is_login_in_progress = True
        self.widget = Mock()
        self.widget.get_uri.return_value = "https://example.invalid/login"
        self.response = self.widget.get_main_resource.return_value.get_response.return_value

    def navigate(self, status):
        self.response.get_status_code.return_value = status
        return WebConnectDialog.on_navigation(self.dialog, self.widget, WebKit2.LoadEvent.FINISHED)

    def test_http_errors_do_not_finish_login(self):
        for status in (401, 403, 404, 429, 500):
            with self.subTest(status=status):
                self.assertTrue(self.navigate(status))
                self.assertTrue(self.dialog.service.is_login_in_progress)
                self.dialog.service.login_callback.assert_not_called()
                self.dialog.destroy.assert_not_called()

    def test_successful_response_keeps_existing_callback(self):
        self.assertTrue(self.navigate(200))
        self.assertFalse(self.dialog.service.is_login_in_progress)
        self.dialog.service.login_callback.assert_called_once_with("https://example.invalid/login")
        self.dialog.destroy.assert_called_once_with()

    def test_error_page_does_not_read_login_response(self):
        self.dialog.service.requires_login_page = True
        self.assertTrue(self.navigate(404))
        self.widget.get_main_resource.return_value.get_data.assert_not_called()
        self.dialog.service.login_callback.assert_not_called()
        self.dialog.destroy.assert_not_called()

    def test_missing_login_page_does_not_finish_login(self):
        self.dialog.service.requires_login_page = True
        self.widget.get_main_resource.return_value = None
        self.assertTrue(self.navigate(200))
        self.assertTrue(self.dialog.service.is_login_in_progress)
        self.dialog.service.login_callback.assert_not_called()
        self.dialog.destroy.assert_not_called()

    def test_successful_login_page_is_read(self):
        self.dialog.service.requires_login_page = True
        self.assertTrue(self.navigate(200))
        self.widget.get_main_resource.return_value.get_data.assert_called_once_with(
            None, self.dialog._get_response_data_finish, None
        )
