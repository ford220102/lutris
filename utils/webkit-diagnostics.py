#!/usr/bin/env python3
"""Opt-in WebKitGTK diagnostics for issue #7068, separate from account login."""

import argparse
import sys

import gi

gi.require_version("Gtk", "3.0")
try:
    gi.require_version("WebKit2", "4.1")
except ValueError:
    gi.require_version("WebKit2", "4.0")

from gi.repository import GLib, Gtk, WebKit2  # type: ignore[attr-defined]  # noqa: E402

DIAGNOSTICS_URL = "https://debug.challenges.cloudflare.com/"
OFFLINE_HTML = "<html><head><title>Lutris WebKit self-test</title></head><body>Offline test</body></html>"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--self-test", action="store_true", help="Load only local HTML and exit")
    mode.add_argument("--live", action="store_true", help="Open Cloudflare's public diagnostics page")
    args = parser.parse_args()
    if not Gtk.init_check()[0]:
        print("A GTK display is required.", file=sys.stderr)
        return 1

    print(
        "WebKitGTK version: %s.%s.%s"
        % (WebKit2.get_major_version(), WebKit2.get_minor_version(), WebKit2.get_micro_version()),
        flush=True,
    )
    print("WebKit2 API: " + gi.get_required_version("WebKit2"), flush=True)
    context = WebKit2.WebContext.new_ephemeral()
    if not context.is_ephemeral():
        print("Unable to create isolated WebKit context.", file=sys.stderr)
        return 1
    view = WebKit2.WebView.new_with_context(context)
    window = Gtk.Window(title="Lutris WebKit diagnostics (not GOG login)")
    window.set_default_size(720, 780)
    window.add(view)
    window.connect("destroy", Gtk.main_quit)
    outcome = 1 if args.self_test else 0
    finished = False
    failed = False

    def on_failed(_view, _event, _uri, error):
        nonlocal outcome, failed
        failed = True
        print("WebKit load failed: domain=%s code=%s" % (error.domain, error.code), file=sys.stderr)
        outcome = 1
        if args.self_test:
            Gtk.main_quit()
        return False

    def check_offline_title(widget, *_args):
        nonlocal outcome
        if args.self_test and finished and not failed and widget.get_title() == "Lutris WebKit self-test":
            outcome = 0
            print("Offline HTML test: PASS", flush=True)
            Gtk.main_quit()

    def on_loaded(widget, event):
        nonlocal finished
        if event != WebKit2.LoadEvent.FINISHED:
            return
        finished = True
        if args.self_test:
            # Title changes can arrive after FINISHED in the UI process.
            check_offline_title(widget)
        else:
            print("Page load finished. This tool does not upload a diagnostic report.", flush=True)

    def on_timeout():
        print("Offline WebKit self-test timed out.", file=sys.stderr)
        Gtk.main_quit()
        return GLib.SOURCE_REMOVE

    view.connect("load-failed", on_failed)
    view.connect("load-changed", on_loaded)
    view.connect("notify::title", check_offline_title)
    window.show_all()
    if args.self_test:
        GLib.timeout_add_seconds(30, on_timeout)
        view.load_html(OFFLINE_HTML, None)
    else:
        print("Opening the public diagnostics page in a temporary browser session.", flush=True)
        print("Do not enter credentials; redact IP addresses and identifiers before sharing.", flush=True)
        view.load_uri(DIAGNOSTICS_URL)
    Gtk.main()
    return outcome


if __name__ == "__main__":
    sys.exit(main())
