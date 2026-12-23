import hashlib
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from lutris.runners import fsuae as fsuae_module


class TestFSUAERomSelection(unittest.TestCase):
    """Use real synthetic ROM files and the normal runner play entry point."""

    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        self.roms = {}
        self.extensions = {}
        defs = {}
        for i, model in enumerate(fsuae_module.AMIGAS):
            data = bytes([i + 1]) * 262144
            file = self.folder / (model + "-main.rom")
            file.write_bytes(data)
            self.roms[model] = str(file)
            defs[model] = {"name": model, "bios_sha1": [hashlib.sha1(data).hexdigest()]}
            if model in ("CD32", "CDTV"):
                ext_data = bytes([i + 40]) * 262144
                ext = self.folder / (model + "-extension.rom")
                ext.write_bytes(ext_data)
                self.extensions[model] = str(ext)
                defs[model]["bios_ext_sha1"] = [hashlib.sha1(ext_data).hexdigest()]
        self.addCleanup(patch.stopall)
        patch.object(fsuae_module, "AMIGAS", defs).start()
        self.runner = fsuae_module.fsuae()
        self.runner.get_command = lambda: ["fs-uae"]

    def command(self, settings, game=None):
        self.runner.config = SimpleNamespace(runner_config=settings, game_config=game or {}, system_config={})
        return self.runner.play()["command"]

    def test_select_each_model(self):
        for model, rom in self.roms.items():
            with self.subTest(model=model):
                command = self.command({"platform": model, "kickstarts_dir": str(self.folder)})
                self.assertIn(f"--amiga_model={model}", command)
                self.assertIn(f"--kickstart_file={rom}", command)
                if model in self.extensions:
                    self.assertIn(f"--kickstart_ext_file={self.extensions[model]}", command)

    def test_legacy_folder_and_floppy(self):
        disk = str(self.folder / "disk.adf")
        command = self.command({"platform": "A600", "kickstart_file": str(self.folder)}, {"main_file": disk})
        self.assertIn(f"--kickstart_file={self.roms['A600']}", command)
        self.assertIn(f"--floppy_drive_0={disk}", command)
        self.assertIn(f"--floppy_image_0={disk}", command)
        self.assertNotIn(f"--kickstart_file={self.folder}", command)

    def test_explicit_overrides(self):
        command = self.command(
            {
                "platform": "CD32",
                "kickstarts_dir": str(self.folder),
                "kickstart_file": "manual.rom",
                "kickstart_ext_file": "ext.rom",
            }
        )
        self.assertIn("--kickstart_file=manual.rom", command)
        self.assertIn("--kickstart_ext_file=ext.rom", command)
        self.assertNotIn(f"--kickstart_file={self.roms['CD32']}", command)

    def test_incomplete_cd_bundle(self):
        Path(self.extensions["CD32"]).unlink()
        command = self.command({"platform": "CD32", "kickstarts_dir": str(self.folder)})
        self.assertFalse(any(arg.startswith("--kickstart_file=") for arg in command))
        self.assertFalse(any(arg.startswith("--kickstart_ext_file=") for arg in command))
        self.assertIn(f"--kickstarts_dir={self.folder}", command)

    def test_invalid_folder_and_unknown_model(self):
        for settings in (
            {"platform": "A500", "kickstarts_dir": str(self.folder / "missing")},
            {"platform": "unknown", "kickstarts_dir": str(self.folder)},
        ):
            with self.subTest(settings=settings):
                command = self.command(settings)
                self.assertFalse(any(arg.startswith("--kickstart_file=") for arg in command))

    def test_legacy_model_alias(self):
        command = self.command({"model": "A1200", "kickstarts_dir": str(self.folder)})
        self.assertIn("--amiga_model=A1200", command)
        self.assertIn(f"--kickstart_file={self.roms['A1200']}", command)

    def test_manual_extension_completes_cd_bundle(self):
        Path(self.extensions["CD32"]).unlink()
        command = self.command(
            {"platform": "CD32", "kickstarts_dir": str(self.folder), "kickstart_ext_file": "manual-extension.rom"}
        )
        self.assertIn(f"--kickstart_file={self.roms['CD32']}", command)
        self.assertIn("--kickstart_ext_file=manual-extension.rom", command)

    def test_not_following_symlinks(self):
        original = Path(self.roms["A500"])
        outside = self.folder / "other"
        outside.mkdir()
        moved = outside / original.name
        original.rename(moved)
        original.symlink_to(moved)
        command = self.command({"platform": "A500", "kickstarts_dir": str(self.folder)})
        self.assertFalse(any(arg.startswith("--kickstart_file=") for arg in command))
