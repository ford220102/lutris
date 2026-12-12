from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from lutris.gui.dialogs.webconnect_dialog import WebConnectDialog, WebKit2


class TestWebConnectDialog(TestCase):
    def test_initial_navigation_uses_configured_view(self):
        """The first navigation must happen after the view is initialized."""
        with TemporaryDirectory() as directory:
            service = Mock(
                is_login_in_progress=False,
                login_url="about:blank",
                cookies_path=str(Path(directory) / "cookies.db"),
                login_window_width=400,
                login_window_height=500,
                login_user_agent="Lutris test",
            )
            service.name = "Test service"
            observed = []

            def record_load(view, uri):
                settings = view.get_settings()
                observed.append((uri, settings.get_user_agent(), settings.get_enable_webgl()))

            with (
                patch.object(WebKit2.WebView, "load_uri", new=record_load),
                patch("lutris.gui.dialogs.webconnect_dialog.get_system_proxy", return_value=None),
                patch("lutris.gui.dialogs.webconnect_dialog.LutrisConfig") as config,
                patch.object(WebConnectDialog, "show_all"),
                patch.dict("os.environ", {"http_proxy": ""}),
            ):
                config.return_value.system_config = {}
                dialog = WebConnectDialog(service)
                try:
                    self.assertEqual(observed, [("about:blank", "Lutris test", False)])
                finally:
                    dialog.destroy()
                self.assertFalse(service.is_login_in_progress)
