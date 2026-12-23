from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import Mock, patch

from lutris.gui.dialogs.folder_game_import import FolderGameImportDialog
from lutris.gui.lutriswindow import LutrisWindow
from lutris.util.folder_executables import ExecutableCandidate, ScanResult


class TestFolderDropRouting(TestCase):
    def test_local_folder_uses_selector_and_regular_file_keeps_rom_import(self):
        with TemporaryDirectory() as tmp:
            folder = Path(tmp) / "game"
            folder.mkdir()
            rom = Path(tmp) / "game.rom"
            rom.touch()
            window, value = Mock(), Mock()
            with (
                patch("lutris.gui.lutriswindow.FolderGameImportDialog") as selector,
                patch("lutris.gui.lutriswindow.ImportGameDialog") as rom_import,
            ):
                value.get_path.return_value = str(folder)
                self.assertTrue(LutrisWindow.on_drag_drop(window, None, value, 0, 0))
                selector.assert_called_once_with(str(folder), parent=window)
                selector.return_value.present.assert_called_once()
                rom_import.assert_not_called()
                value.get_path.return_value = str(rom)
                self.assertTrue(LutrisWindow.on_drag_drop(window, None, value, 0, 0))
                rom_import.assert_called_once_with([str(rom)], parent=window)
                value.get_path.return_value = None
                self.assertFalse(LutrisWindow.on_drag_drop(window, None, value, 0, 0))

    def test_scan_results_only_fill_selector_without_creating_game(self):
        window = Mock()
        window.cancelled.is_set.return_value = False
        window.directory = "/fixture"
        candidates = (ExecutableCandidate("/fixture/sample.exe", "wine"),)
        with patch("lutris.gui.dialogs.folder_game_import.AddGameDialog") as add_game:
            FolderGameImportDialog._scan_finished(window, ScanResult(candidates), None)
            window.model.append.assert_called_once_with("sample.exe (wine)")
            window.choose_button.set_sensitive.assert_called_once_with(True)
            add_game.assert_not_called()

    def test_cancelled_scan_does_not_touch_widgets(self):
        window = Mock()
        window.cancelled.is_set.return_value = True
        FolderGameImportDialog._scan_finished(window, ScanResult(()), None)
        window.summary.set_text.assert_not_called()
        window.model.append.assert_not_called()
