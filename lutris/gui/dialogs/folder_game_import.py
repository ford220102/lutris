"""Choose a launch candidate from a local folder without launching or moving files."""

import os
import threading
from gettext import gettext as _

from gi.repository import Gtk

from lutris.gui.config.add_game_dialog import AddGameDialog
from lutris.gui.dialogs import Dialog, ModelessDialog
from lutris.util.folder_executables import ExecutableCandidate, ScanResult, scan_folder
from lutris.util.jobs import AsyncCall


class FolderGameImportDialog(ModelessDialog):
    """Scan a folder in the background and require an explicit selection."""

    def __init__(self, directory: str, parent: Gtk.Widget):
        super().__init__(_("Choose a game executable"), parent=parent, border_width=12)
        self.parent_window = parent
        self.directory = directory
        self.cancelled = threading.Event()
        self.candidates: tuple[ExecutableCandidate, ...] = ()
        self.set_default_size(600, 240)
        self.summary = Gtk.Label(label=_("Looking for possible game executables..."), wrap=True, xalign=0)
        self.get_content_area().append(self.summary)
        self.model = Gtk.StringList.new([])
        self.choice = Gtk.DropDown(model=self.model, visible=False)
        self.get_content_area().append(self.choice)
        self.add_button(_("_Cancel"), Gtk.ResponseType.CANCEL)
        self.choose_button = self.add_button(_("_Continue"), Gtk.ResponseType.OK)
        self.choose_button.set_sensitive(False)
        self.scan_call = AsyncCall(scan_folder, self._scan_finished, directory, cancelled=self.cancelled.is_set)

    def _scan_finished(self, result: ScanResult | None, error: Exception | None) -> None:
        if self.cancelled.is_set():
            return
        if error or result is None:
            self.summary.set_text(_("The folder could not be scanned."))
            return
        self.candidates = result.candidates
        for candidate in self.candidates:
            relative = os.path.relpath(candidate.path, self.directory)
            self.model.append(f"{relative} ({candidate.runner})")
        if not self.candidates:
            self.summary.set_text(_("No possible game executables found. Add the game manually instead."))
            return
        self.summary.set_text(
            _("The scan reached its limit. Choose a possible executable, or add the game manually.")
            if result.truncated
            else _("Choose a possible executable. Review the game options before saving.")
        )
        self.choice.set_visible(True)
        self.choice.set_selected(0)
        self.choose_button.set_sensitive(True)

    def on_response(self, dialog: Dialog, response: Gtk.ResponseType) -> None:
        candidate = None
        if response == Gtk.ResponseType.OK:
            index = self.choice.get_selected()
            if 0 <= index < len(self.candidates):
                candidate = self.candidates[index]
            else:
                return
        self.cancelled.set()
        super().on_response(dialog, response)
        if candidate:
            AddGameDialog(parent=self.parent_window, candidate=candidate).present()
