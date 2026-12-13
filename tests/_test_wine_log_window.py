from typing import TYPE_CHECKING, cast
from unittest import TestCase
from unittest.mock import Mock

from gi.repository import GLib, Gtk

from lutris.gui.dialogs.log import LogWindow

if TYPE_CHECKING:
    from lutris.game import Game


class TestWineLogWindow(TestCase):
    def test_diagnostic_leaves_raw_log_intact_and_clears_on_new_output(self):
        if not Gtk.init_check([])[0]:
            self.skipTest("An X11 or Wayland display is required")
        buffer = Gtk.TextBuffer()
        dlls = ("mfc140.dll", "MFC140.DLL", "vcruntime140.dll", "d3dx9_43.dll", "a.dll", "b.dll", "c.dll")
        original = "".join(f"0138:err:module:import_dll Library {dll} not found\n" for dll in dlls)
        original += "Exit with return code 0\n"
        buffer.set_text(original)
        dialog = LogWindow(game=cast("Game", Mock()), buffer=buffer)
        try:
            self.assertTrue(dialog._diagnostic.get_visible())
            summary = dialog._diagnostic.get_text()
            self.assertEqual(summary.lower().count("mfc140.dll"), 1)
            self.assertIn("vcruntime140.dll", summary)
            self.assertIn("Visual C++ runtime", summary)
            self.assertIn("DirectX 9", summary)
            self.assertNotIn("c.dll", summary)
            self.assertIn("(+1 more)", summary)
            self.assertEqual(buffer.get_text(buffer.get_start_iter(), buffer.get_end_iter(), True), original)

            # A new launch replaces the buffer contents. The warning must disappear.
            buffer.set_text("Exit with return code 53\n")
            context = GLib.MainContext.default()
            while dialog._diagnostic_source is not None:
                context.iteration(True)
            self.assertFalse(dialog._diagnostic.get_visible())

            buffer.set_text(original)
            source_id = dialog._diagnostic_source
            self.assertIsNotNone(source_id)
        finally:
            dialog.window.destroy()
        self.assertIsNone(dialog._diagnostic_source)
        buffer.set_text("another launch")
        self.assertIsNone(dialog._diagnostic_source)
