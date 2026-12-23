from unittest import TestCase
from unittest.mock import Mock, patch

from lutris.gui.widgets.sidebar import ServiceSidebarRow
from lutris.services.base import AuthTokenExpiredError
from lutris.util.http import HTTPError


class TestSidebarRefresh(TestCase):
    def setUp(self):
        self.row = Mock()
        self.row.service_reloaded_cb.side_effect = lambda error: ServiceSidebarRow.service_reloaded_cb(self.row, error)

    def test_connection_failure_does_not_log_out(self):
        error = HTTPError("offline")
        self.row.service.is_connected.side_effect = error
        with (
            patch("lutris.gui.widgets.sidebar.display_error") as display_error,
            patch("lutris.gui.widgets.sidebar.schedule_at_idle") as schedule,
        ):
            ServiceSidebarRow.on_refresh_clicked(self.row, Mock())
        display_error.assert_called_once_with(error, parent=self.row.get_root())
        self.row.service.logout.assert_not_called()
        self.row.service.login.assert_not_called()
        self.row.service.start_reload.assert_not_called()
        schedule.assert_called_once_with(self.row.enable_refresh_button, delay_seconds=2.0)

    def test_expired_session_prompts_for_login(self):
        self.row.service.is_connected.side_effect = AuthTokenExpiredError()
        with patch("lutris.gui.widgets.sidebar.schedule_at_idle"):
            ServiceSidebarRow.on_refresh_clicked(self.row, Mock())
        self.row.service.login.assert_called_once_with(parent=self.row.get_root())
        self.row.service.start_reload.assert_not_called()

    def test_disconnected_session_reauthenticates_and_reenables(self):
        self.row.service.online = True
        self.row.service.is_connected.return_value = False
        button = Mock()
        with patch("lutris.gui.widgets.sidebar.schedule_at_idle") as schedule:
            ServiceSidebarRow.on_refresh_clicked(self.row, button)
        button.set_sensitive.assert_called_once_with(False)
        self.row.service.logout.assert_called_once_with()
        self.row.service.login.assert_called_once_with(parent=self.row.get_root())
        self.row.service.start_reload.assert_not_called()
        schedule.assert_called_once_with(self.row.enable_refresh_button, delay_seconds=2.0)

    def test_connected_session_reloads(self):
        self.row.service.online = True
        self.row.service.is_connected.return_value = True
        ServiceSidebarRow.on_refresh_clicked(self.row, Mock())
        self.row.service.start_reload.assert_called_once_with(self.row.service_reloaded_cb)
        self.row.service.logout.assert_not_called()
        self.row.service.login.assert_not_called()
