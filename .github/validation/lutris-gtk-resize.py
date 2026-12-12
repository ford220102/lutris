"""Functional GTK 3 A/B check of the actual Lutris UI template and resize callback.

No Lutris services, account data, app startup hooks, or network access.
"""

import ast
import json
import sys
import time
from pathlib import Path

import gi

gi.require_version("Gtk", "3.0")
gi.require_version("Gdk", "3.0")
from gi.repository import Gdk, Gio, GLib, Gtk


def drain(seconds):
    limit = time.monotonic() + seconds
    while time.monotonic() < limit:
        while GLib.MainContext.default().pending():
            GLib.MainContext.default().iteration(False)
        time.sleep(0.01)


def expect_state(window, maxed):
    for _ in range(50):
        drain(0.05)
        if bool(window.get_window().get_state() & Gdk.WindowState.MAXIMIZED) == maxed:
            drain(0.4)
            return
    raise AssertionError(f"window manager did not report maximized={maxed}")


root, label = Path(sys.argv[1]), sys.argv[2]
tree = ast.parse((root / "lutris/gui/lutriswindow.py").read_text())
source_class = next(node for node in tree.body if isinstance(node, ast.ClassDef) and node.name == "LutrisWindow")
resize = next(node for node in source_class.body if isinstance(node, ast.FunctionDef) and node.name == "on_resize")
resize.decorator_list = []
scope = {}
exec(compile(ast.Module(body=[resize], type_ignores=[]), f"{root}/lutris/gui/lutriswindow.py", "exec"), scope)

ui = root / "share/lutris/ui/lutris-window.ui"


def idle_handler(*_args):
    return False


callbacks = {
    "on_destroy",
    "on_hide",
    "on_show",
    "on_lutris_log_in_label_activate_link",
    "on_login_notification_close_button_clicked",
    "on_version_notification_close_button_clicked",
    "on_search_entry_key_press",
    "on_search_entry_changed",
}


def named_callback(name):
    def callback(*args):
        return idle_handler(*args)

    callback.__name__ = name
    return Gtk.Template.Callback()(callback)


members = {
    "__gtype_name__": "LutrisWindow",
    "__module__": __name__,
    "search_entry": Gtk.Template.Child(),
    "on_resize": Gtk.Template.Callback()(scope["on_resize"]),
    **{name: named_callback(name) for name in callbacks},
}
Window = Gtk.Template(filename=str(ui))(type("LutrisWindow", (Gtk.ApplicationWindow,), members))
app = Gtk.Application(flags=Gio.ApplicationFlags.NON_UNIQUE)
assert app.register(None)
window = Window(application=app)
window.set_default_size(705, 600)
window.set_title("Lutris resize audit")
window.show_all()
drain(0.7)
expect_state(window, False)
initial = window.get_size()[0]
minimum_before = window.get_preferred_width()[0]
window.maximize()
expect_state(window, True)
maximized = window.get_size()[0]
minimum_max = window.get_preferred_width()[0]
search_size_request = window.search_entry.get_size_request()[0]
window.unmaximize()
expect_state(window, False)
restored = window.get_size()[0]
window.resize(705, 600)
drain(0.7)
forced = window.get_size()[0]
result = {
    "label": label,
    "initial": initial,
    "maximized": maximized,
    "restored": restored,
    "after_resize": forced,
    "min_before": minimum_before,
    "min_max": minimum_max,
    "search_size_request": search_size_request,
    "max_width_chars": window.search_entry.get_max_width_chars(),
}
print(json.dumps(result), flush=True)
window.destroy()
assert 680 <= initial <= 820, (label, initial)
assert maximized >= 1300, (label, maximized)
if label == "baseline":
    assert search_size_request >= 750, search_size_request
    assert minimum_max >= minimum_before + 250, (minimum_before, minimum_max)
    assert forced >= initial + 250, (initial, forced)
else:
    assert search_size_request == -1, search_size_request
    assert window.search_entry.get_max_width_chars() == 90
    # Maximization can shrink the GTK minimum by omitting window decoration controls.
    # The regression to guard against is an increase that blocks the original width.
    assert minimum_max <= minimum_before + 5, (minimum_before, minimum_max)
    assert abs(restored - initial) <= 25, (initial, restored)
    assert abs(forced - 705) <= 25, forced
