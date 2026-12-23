import os
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from lutris import game as game_module
from lutris import sysoptions
from lutris.util import display


class TestLegacyDisplayOptions(unittest.TestCase):
    def test_native_x11_gate(self):
        cases = [
            (True, {"XDG_SESSION_TYPE": "x11"}, True),
            (False, {"XDG_SESSION_TYPE": "wayland"}, False),
            (True, {"XDG_SESSION_TYPE": "wayland", "WAYLAND_DISPLAY": "wayland-0"}, False),
            (True, {"WAYLAND_DISPLAY": "wayland-0"}, False),
            (True, {}, True),
            (True, {"XDG_SESSION_TYPE": "tty"}, False),
        ]
        for gdk_x11, env, expected in cases:
            with (
                self.subTest(env=env),
                patch.dict(os.environ, env, clear=True),
                patch.object(display, "is_display_x11", return_value=gdk_x11),
            ):
                self.assertEqual(display.is_native_x11_session(), expected)

    def test_stale_wayland_settings_do_not_touch_display(self):
        instance = SimpleNamespace(
            runner=SimpleNamespace(
                system_config={
                    "display": "HDMI",
                    "resolution": "1920x1080",
                    "reset_desktop": True,
                    "disable_compositor": True,
                }
            ),
            restrict_to_display=Mock(),
            set_desktop_compositing=Mock(),
        )
        with (
            patch.object(game_module, "is_native_x11_session", return_value=False),
            patch.object(game_module, "get_display_manager") as manager,
        ):
            game_module.Game._apply_legacy_display_options(instance)
            game_module.Game._restore_legacy_display_options(instance)
        manager.assert_not_called()
        instance.restrict_to_display.assert_not_called()
        instance.set_desktop_compositing.assert_not_called()
        self.assertFalse(instance.resolution_changed)

    def test_native_x11_apply_and_restore(self):
        instance = SimpleNamespace(
            runner=SimpleNamespace(
                system_config={
                    "display": "HDMI",
                    "resolution": "1920x1080",
                    "reset_desktop": True,
                    "disable_compositor": True,
                }
            ),
            restrict_to_display=Mock(return_value=True),
            set_desktop_compositing=Mock(),
        )
        with (
            patch.object(game_module, "is_native_x11_session", return_value=True),
            patch.object(game_module, "get_display_manager") as manager,
            patch.object(game_module.time, "sleep"),
        ):
            manager.return_value.get_config.return_value = "original"
            game_module.Game._apply_legacy_display_options(instance)
            game_module.Game._restore_legacy_display_options(instance)
        instance.restrict_to_display.assert_called_once_with("HDMI")
        instance.set_desktop_compositing.assert_called_once_with(False)
        manager.return_value.set_resolution.assert_any_call("1920x1080")
        manager.return_value.set_resolution.assert_any_call("original")

    def test_missing_and_off_config_never_implicitly_changes_display(self):
        for config in ({}, {"display": "off", "resolution": "off"}):
            instance = SimpleNamespace(
                runner=SimpleNamespace(system_config=config), restrict_to_display=Mock(), set_desktop_compositing=Mock()
            )
            with (
                self.subTest(config=config),
                patch.object(game_module, "is_native_x11_session", return_value=True),
                patch.object(game_module, "get_display_manager") as manager,
            ):
                game_module.Game._apply_legacy_display_options(instance)
                game_module.Game._restore_legacy_display_options(instance)
                manager.assert_not_called()
                instance.restrict_to_display.assert_not_called()

    def test_all_legacy_ui_controls_share_the_gate(self):
        controls = [
            row
            for row in sysoptions.system_options
            if row.get("option") in ("reset_desktop", "disable_compositor", "display", "resolution")
        ]
        self.assertEqual(len(controls), 4)
        for row in controls:
            self.assertIs(row.get("available"), display.is_native_x11_session)
