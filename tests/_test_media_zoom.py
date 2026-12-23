import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import gi

gi.require_version("Gtk", "4.0")
from gi.repository import Gtk

from lutris.gui import lutriswindow


class WindowFixture:
    _media_zoom_key = lutriswindow.LutrisWindow._media_zoom_key
    load_media_zoom = lutriswindow.LutrisWindow.load_media_zoom
    _bind_zoom_adjustment = lutriswindow.LutrisWindow._bind_zoom_adjustment
    on_media_type_changed = lutriswindow.LutrisWindow.on_media_type_changed
    on_zoom_changed = lutriswindow.LutrisWindow.on_zoom_changed
    service_media = lutriswindow.LutrisWindow.service_media
    get_service_media = lutriswindow.LutrisWindow.get_service_media

    def __init__(self):
        self.current_view_type = "grid"
        self.service = None
        self.icon_type = "banner"
        self.zoom_adjustment = Mock()
        self.media_type_dropdown = Mock()
        self.zoom_adjustment.connect.side_effect = [11, 12, 13]
        self.media_type_dropdown.connect.side_effect = [21, 22, 23]
        self.update_store = Mock()
        self.media_zoom_timer_task = Mock()
        self.save_icon_type = Mock()

    def load_icon_type(self):
        return self.icon_type


class TestMediaZoom(unittest.TestCase):
    def setUp(self):
        self.values = {}
        self.addCleanup(patch.stopall)
        patch.object(
            lutriswindow.settings, "read_setting", side_effect=lambda key, default=None: self.values.get(key, default)
        ).start()
        patch.object(
            lutriswindow.settings, "write_setting", side_effect=lambda key, value: self.values.__setitem__(key, value)
        ).start()

        class Banner:
            size = (100, 200)

        class Icon:
            size = (40, 40)

        self.banner = Banner
        self.icon = Icon
        patch.object(
            lutriswindow,
            "LutrisService",
            SimpleNamespace(id="lutris", medias={"icon": Icon, "banner": Banner}, default_format="banner"),
        ).start()
        self.window = WindowFixture()
        self.schedule = patch.object(lutriswindow, "schedule_at_idle", return_value=Mock()).start()

    def test_normalization_and_proportional_scale(self):
        for value, expected in (
            (50, 50),
            (125, 120),
            (200, 200),
            (-9, 50),
            (500, 200),
            ("bogus", 100),
            (float("nan"), 100),
            (float("inf"), 100),
        ):
            with self.subTest(value=value):
                self.assertEqual(lutriswindow.normalize_media_zoom(value), expected)
        self.assertEqual(lutriswindow.scale_media_size((100, 200), 150), (150, 300))

    def test_rebind_disconnects_old_handlers_and_builds_real_stringlist(self):
        self.window._bind_zoom_adjustment()
        model = self.window.media_type_dropdown.set_model.call_args.args[0]
        self.assertIsInstance(model, Gtk.StringList)
        self.assertEqual(model.get_string(0), "Icon")
        self.assertEqual(model.get_string(1), "Banner")
        self.window._bind_zoom_adjustment()
        self.window.zoom_adjustment.disconnect.assert_called_once_with(11)
        self.window.media_type_dropdown.disconnect.assert_called_once_with(21)
        self.assertEqual(self.window.zoom_adjustment.props.value, 100)

    def test_zoom_persistence_separate_from_artwork_and_class_size(self):
        self.window._bind_zoom_adjustment()
        self.window.zoom_adjustment.props.value = 150
        self.window.on_zoom_changed(self.window.zoom_adjustment)
        self.assertEqual(self.values, {"media_zoom_gridview": "150"})
        self.schedule.assert_called_once_with(self.window.update_store, delay_seconds=0.15)
        self.window.save_icon_type.assert_not_called()
        self.assertEqual(self.window.service_media.size, (150, 300))
        self.assertEqual(self.window.service_media.size, (150, 300))
        self.assertEqual(self.banner.size, (100, 200))
        self.window.on_zoom_changed(self.window.zoom_adjustment)
        self.schedule.assert_called_once()

    def test_slider_cancels_intermediate_refresh(self):
        self.window._bind_zoom_adjustment()
        self.window.zoom_adjustment.props.value = 140
        self.window.on_zoom_changed(self.window.zoom_adjustment)
        pending = self.window.media_zoom_timer_task
        self.window.zoom_adjustment.props.value = 150
        self.window.on_zoom_changed(self.window.zoom_adjustment)
        pending.unschedule.assert_called_once()
        self.assertEqual(self.values["media_zoom_gridview"], "150")
        self.assertEqual(self.schedule.call_count, 2)

    def test_selector_does_not_change_zoom_and_per_view_keys(self):
        self.values["media_zoom_gridview"] = "150"
        self.window._bind_zoom_adjustment()
        self.window.media_type_dropdown.get_selected.return_value = 0
        self.window.on_media_type_changed(self.window.media_type_dropdown, None)
        self.window.save_icon_type.assert_called_once_with("icon")
        self.assertEqual(self.values["media_zoom_gridview"], "150")
        self.window.current_view_type = "list"
        self.assertEqual(self.window.load_media_zoom(), 100)
        self.window.service = SimpleNamespace(id="steam")
        self.assertEqual(self.window._media_zoom_key(), "media_zoom_listview_steam")
