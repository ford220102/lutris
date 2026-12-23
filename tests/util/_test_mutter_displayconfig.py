import unittest
from unittest.mock import Mock, patch

from gi.repository import Gio, GLib

from lutris.util.graphics import displayconfig

# Signatures defined by Mutter's org.gnome.Mutter.DisplayConfig interface.
RESOURCES_SIGNATURE = "(ua(uxiiiiiuaua{sv})a(uxiausauaua{sv})a(uxuudu)ii)"
STATE_SIGNATURE = "(ua((ssss)a(siiddada{sv})a{sv})a(iiduba(ssss)a{sv})a{sv})"
APPLY_SIGNATURE = "(uua(iiduba(ssa{sv}))a{sv})"


def state(serial):
    spec = ("HDMI-1", "Vendor", "Panel", "serial")
    mode = ("preferred", 1920, 1080, 60.0, 1.0, [1.0, 1.25], {"is-current": GLib.Variant("b", True)})
    monitor = (spec, [mode], {"is-builtin": GLib.Variant("b", False), "display-name": GLib.Variant("s", "Panel")})
    logical = (0, 0, 1.25, 0, True, [spec], {})
    return GLib.Variant(STATE_SIGNATURE, (serial, [monitor], [logical], {}))


class TestMutterGioDisplay(unittest.TestCase):
    def setUp(self):
        self.resources = GLib.Variant(RESOURCES_SIGNATURE, (1, [], [], [], 4096, 4096))
        self.serials = iter((10, 11, 12))
        self.proxy = Mock()
        self.proxy.call_sync.side_effect = self.call
        self.factory = patch.object(Gio.DBusProxy, "new_for_bus_sync", return_value=self.proxy).start()
        self.addCleanup(patch.stopall)

    def call(self, method, parameters, flags, timeout, cancellable):
        self.assertEqual(flags, Gio.DBusCallFlags.NO_AUTO_START)
        self.assertEqual(timeout, 5000)
        if method == "GetResources":
            return self.resources
        if method == "GetCurrentState":
            return state(next(self.serials))
        if method == "ApplyMonitorsConfig":
            return GLib.Variant("()", ())
        self.fail(f"Unexpected method {method}")

    def test_reads_real_variant_state_with_fractional_scale(self):
        config = displayconfig.MutterDisplayConfig()
        self.assertEqual(config.resources, self.resources.unpack())
        self.assertEqual(config.current_state.serial, 10)
        primary = config.current_state.get_primary_logical_monitor().get_config()
        self.assertEqual(primary.monitors, [("HDMI-1", "preferred")])
        self.assertEqual(primary.scale, 1.25)
        mode = config.current_state.get_current_mode()
        self.assertEqual((mode.width, mode.height), (1920, 1080))
        flags = self.factory.call_args.args[1]
        self.assertTrue(flags & Gio.DBusProxyFlags.DO_NOT_AUTO_START)

    def test_apply_refreshes_serial_and_sends_exact_signature(self):
        config = displayconfig.MutterDisplayConfig()
        primary = config.current_state.get_primary_logical_monitor().get_config()
        config.apply_monitors_config([primary])
        method, parameters, *_ = self.proxy.call_sync.call_args.args
        self.assertEqual(method, "ApplyMonitorsConfig")
        self.assertEqual(parameters.get_type_string(), APPLY_SIGNATURE)
        serial, apply_method, monitors, properties = parameters.unpack()
        self.assertEqual(serial, 11)
        self.assertEqual(apply_method, 1)
        self.assertEqual(monitors[0][2], 1.25)
        self.assertEqual(monitors[0][5][0][:2], ("HDMI-1", "preferred"))
        self.assertEqual(properties, {})

    def test_empty_config_never_calls_apply(self):
        config = displayconfig.MutterDisplayConfig()
        count = self.proxy.call_sync.call_count
        config.apply_monitors_config([])
        self.assertEqual(self.proxy.call_sync.call_count, count)

    def test_bad_reply_is_rejected(self):
        self.proxy.call_sync.side_effect = None
        self.proxy.call_sync.return_value = GLib.Variant("(u)", (1,))
        with self.assertRaisesRegex(ValueError, "GetResources"):
            displayconfig.MutterDisplayConfig()
        self.proxy.call_sync.side_effect = [self.resources, GLib.Variant("(u)", (1,))]
        with self.assertRaisesRegex(ValueError, "GetCurrentState"):
            displayconfig.MutterDisplayConfig()
