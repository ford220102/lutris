#!/usr/bin/env bash
set -euo pipefail

# Use distro Python for the GTK, Cairo and D-Bus bindings installed by apt.
cd "$(dirname "$0")/.."
/usr/bin/python3 -m venv --system-site-packages .venv
.venv/bin/python -m pip install --upgrade pip
# Both application and developer dependencies come from pyproject.toml.
.venv/bin/python -m pip install --no-cache-dir --editable . --group dev
# Match the upstream make dev recipe: a default stub install uses GTK 3.
.venv/bin/python -m pip install --force-reinstall --no-deps --no-cache-dir \
    --config-settings=config=Gtk4,Gdk4,Soup2 'pygobject-stubs>=2.18.0'
export PATH="$PWD/.venv/bin:$PATH"
make install-hooks
python -c 'import gi, cairo, dbus; gi.require_version("Gtk", "4.0"); gi.require_version("Gdk", "4.0"); gi.require_version("WebKit", "6.0"); from gi.repository import Gtk, Gdk, WebKit'
echo "Lutris devcontainer ready. Run make check and make test."
