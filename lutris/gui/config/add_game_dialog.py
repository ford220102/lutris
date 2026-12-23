from gettext import gettext as _
from pathlib import Path
from typing import TYPE_CHECKING

from lutris.config import LutrisConfig
from lutris.gui.config.game_common import GameDialogCommon
from lutris.util.folder_executables import ExecutableCandidate

if TYPE_CHECKING:
    from gi.repository import Gtk

    from lutris.game import Game


class AddGameDialog(GameDialogCommon):
    """Add game dialog class."""

    def __init__(
        self,
        parent: "Gtk.Widget",
        game: "Game | None" = None,
        runner: str | None = None,
        candidate: ExecutableCandidate | None = None,
    ):
        super().__init__(_("Add a new game"), config_level="game", parent=parent)
        self.game = game
        self.saved = False

        if candidate is not None:
            self.runner_name = candidate.runner
            runner = candidate.runner

        self.lutris_config = LutrisConfig(
            runner_slug=game.runner_name if game else runner,
            level="game",
        )
        if candidate is not None:
            self.lutris_config.raw_game_config.update(candidate.game_options())
            self.lutris_config.update_cascaded_config()
        self.build_notebook()
        self.build_tabs()
        if self.info_box:
            if candidate is not None:
                self.info_box.name_entry.set_text(Path(candidate.path).stem[:150])
            self.info_box.grab_focus()
