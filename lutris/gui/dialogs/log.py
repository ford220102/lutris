"""Window to show game logs"""

import os
from datetime import datetime
from gettext import gettext as _
from gettext import ngettext
from typing import TYPE_CHECKING

from gi.repository import Gdk, GLib, GObject, Gtk, Pango

from lutris.gui.dialogs import FileDialog
from lutris.gui.widgets.log_text_view import LogTextView
from lutris.util import datapath
from lutris.util.wine.log import find_missing_dlls, identify_log_hints

if TYPE_CHECKING:
    from lutris.game import Game
    from lutris.gui.application import LutrisApplication


class LogWindow(GObject.Object):
    def __init__(self, game: "Game", buffer: Gtk.TextBuffer, application: "LutrisApplication | None" = None):
        super().__init__()
        ui_filename = os.path.join(datapath.get(), "ui/log-window.ui")
        builder = Gtk.Builder()
        builder.add_from_file(ui_filename)
        builder.connect_signals(self)
        self.window: Gtk.ApplicationWindow = builder.get_object("log_window")

        self.title = _("Log for {}").format(game)
        self.window.set_title(self.title)

        self.buffer = buffer
        self.logtextview = LogTextView(self.buffer)
        self._diagnostic: Gtk.Label = builder.get_object("wine_diagnostic")
        self._diagnostic_source: int | None = None
        self._buffer_handler = self.buffer.connect("changed", self._on_buffer_changed)
        self.window.connect("destroy", self._on_destroy)
        self._refresh_diagnostic()

        scrolled_window: Gtk.ScrolledWindow = builder.get_object("scrolled_window")
        scrolled_window.add(self.logtextview)

        self.search_entry: Gtk.SearchEntry = builder.get_object("search_entry")
        self.search_entry.connect("search-changed", self.logtextview.find_first)
        self.search_entry.connect("next-match", self.logtextview.find_next)
        self.search_entry.connect("previous-match", self.logtextview.find_previous)

        save_button: Gtk.Button = builder.get_object("save_button")
        save_button.connect("clicked", self.on_save_clicked)

        # Add zoom buttons
        zoom_in_button: Gtk.Button = builder.get_object("zoom_in_button")
        zoom_out_button: Gtk.Button = builder.get_object("zoom_out_button")
        zoom_in_button.connect("clicked", self.on_zoom_in_clicked)
        zoom_out_button.connect("clicked", self.on_zoom_out_clicked)

        self.window.connect("key-press-event", self.on_key_press_event)
        self.window.show_all()

    def _on_buffer_changed(self, _buffer: Gtk.TextBuffer) -> None:
        # Scan after a burst of output, not on every chunk inserted into the log.
        if self._diagnostic_source is not None:
            GLib.source_remove(self._diagnostic_source)
        self._diagnostic_source = GLib.timeout_add(250, self._refresh_diagnostic)

    def _refresh_diagnostic(self) -> bool:
        self._diagnostic_source = None
        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)
        dlls = find_missing_dlls(text)
        messages = []
        if dlls:
            limit = 5
            names = ", ".join(dlls[:limit])
            if len(dlls) > limit:
                names = _("{names} (+{count} more)").format(names=names, count=len(dlls) - limit)
            message = ngettext(
                "Wine could not find a required DLL: {}",
                "Wine could not find required DLLs: {}",
                len(dlls),
            )
            messages.append(message.format(names))
        hints = {
            "vc_runtime": _("Check whether the game's Wine prefix has the required Microsoft Visual C++ runtime."),
            "d3dx9": _("Check whether the game requires legacy DirectX 9 runtime components."),
            "vulkan_map": _("Vulkan reported a memory mapping failure; check GPU memory and driver diagnostics."),
            "shader_noise": _("The log contains extensive shader compiler debug output."),
        }
        messages.extend(hints[hint] for hint in identify_log_hints(text, dlls))
        self._diagnostic.set_text("\n".join(messages))
        self._diagnostic.set_visible(bool(messages))
        return GLib.SOURCE_REMOVE

    def _on_destroy(self, _window: Gtk.Window) -> None:
        self.buffer.disconnect(self._buffer_handler)
        if self._diagnostic_source is not None:
            GLib.source_remove(self._diagnostic_source)
            self._diagnostic_source = None

    def on_key_press_event(self, widget: Gtk.ApplicationWindow, event: Gdk.EventKey) -> None:
        shift = event.state & Gdk.ModifierType.SHIFT_MASK
        if event.keyval == Gdk.KEY_Return:
            if shift:
                self.search_entry.emit("previous-match")
            else:
                self.search_entry.emit("next-match")

    def on_save_clicked(self, _button: Gtk.Button) -> None:
        """Handler to save log to a file"""
        now = datetime.now()
        log_filename = "%s (%s).log" % (self.title, now.strftime("%Y-%m-%d-%H-%M"))
        file_dialog = FileDialog(
            message="Save the logs to...", default_path=os.path.expanduser("~/%s" % log_filename), mode="save"
        )
        log_path = file_dialog.filename
        if not log_path:
            return None

        text = self.buffer.get_text(self.buffer.get_start_iter(), self.buffer.get_end_iter(), True)
        with open(log_path, "w", encoding="utf-8") as log_file:
            log_file.write(text)

    def on_zoom_in_clicked(self, _button: Gtk.Button) -> None:
        """Increase font size"""
        font = self.logtextview.get_style_context().get_font(Gtk.StateFlags.NORMAL)
        size = font.get_size() / Pango.SCALE
        if size < 48:  # Maximum size
            self.logtextview.override_font(Pango.FontDescription.from_string(f"monospace {size + 1}"))

    def on_zoom_out_clicked(self, _button: Gtk.Button) -> None:
        """Decrease font size"""
        font = self.logtextview.get_style_context().get_font(Gtk.StateFlags.NORMAL)
        size = font.get_size() / Pango.SCALE
        if size > 6:  # Minimum size
            self.logtextview.override_font(Pango.FontDescription.from_string(f"monospace {size - 1}"))
