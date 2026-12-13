from unittest import TestCase
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib

from lutris.style_manager import StyleManager


class TestPortalAppearance(TestCase):
    def test_missing_portal_is_an_expected_fallback(self):
        for code in (Gio.DBusError.SERVICE_UNKNOWN, Gio.DBusError.NAME_HAS_NO_OWNER):
            with self.subTest(code=code):
                manager = Mock()
                proxy = Mock()
                proxy.call_finish.side_effect = GLib.Error.new_literal(Gio.dbus_error_quark(), "No portal", code)
                with patch("lutris.style_manager.logger") as logger:
                    StyleManager._call_cb(manager, proxy, Mock())
                logger.debug.assert_called_once()
                logger.exception.assert_not_called()
                self.assertNotIn("system_theme", manager.__dict__)

    def test_other_portal_errors_remain_visible(self):
        proxy = Mock()
        proxy.call_finish.side_effect = GLib.Error.new_literal(
            Gio.dbus_error_quark(), "Unexpected failure", Gio.DBusError.FAILED
        )
        with patch("lutris.style_manager.logger") as logger:
            StyleManager._call_cb(Mock(), proxy, Mock())
        logger.exception.assert_called_once()
