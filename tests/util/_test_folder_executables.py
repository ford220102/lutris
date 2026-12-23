import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lutris.util.folder_executables import ExecutableCandidate, scan_folder


class TestFolderExecutables(TestCase):
    def setUp(self):
        self.temp = TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name) / "game"
        self.root.mkdir()

    def write(self, name, data, executable=False):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        path.chmod(0o700 if executable else 0o600)
        return path

    def scan(self, **kwargs):
        result = scan_folder(str(self.root), **kwargs)
        return {str(Path(x.path).relative_to(self.root)): x.runner for x in result.candidates}, result.truncated

    def test_windows_dos_linux_candidates_only(self):
        pe = bytearray(80)
        pe[:2] = b"MZ"
        pe[60:64] = (64).to_bytes(4, "little")
        pe[64:68] = b"PE\0\0"
        self.write("bin/Adventure.EXE", bytes(pe))
        self.write("dos/OLD.EXE", b"MZ" + bytes(58))
        self.write("dos/play.com", b"fixture")
        self.write("dos/play.bat", b"fixture")
        elf = bytearray(64)
        elf[:4] = b"\x7fELF"
        elf[5] = 1
        elf[16:18] = (2).to_bytes(2, "little")
        self.write("native/game", bytes(elf), True)
        self.write("native/start.sh", b"#!/bin/sh\nexit 0", True)
        self.write("native/nonexecutable", bytes(elf))
        self.write("fake.exe", b"not an executable")
        self.write("setup.exe", bytes(pe))
        self.write("_CommonRedist/other.exe", bytes(pe))
        self.write(".hidden/hidden.exe", bytes(pe))
        self.assertEqual(
            self.scan()[0],
            {
                "bin/Adventure.EXE": "wine",
                "dos/OLD.EXE": "dosbox",
                "dos/play.com": "dosbox",
                "dos/play.bat": "dosbox",
                "native/game": "linux",
                "native/start.sh": "linux",
            },
        )

    def test_links_and_fifos_ignored(self):
        outside = Path(self.temp.name) / "outside.com"
        outside.write_bytes(b"outside")
        (self.root / "link.com").symlink_to(outside)
        (self.root / "linked-dir").symlink_to(outside.parent, target_is_directory=True)
        os.mkfifo(self.root / "pipe.com")
        self.assertEqual(self.scan(), ({}, False))
        self.assertEqual(outside.read_bytes(), b"outside")

    def test_limits_and_cancel(self):
        self.write("a.com", b"a")
        self.write("b.com", b"b")
        self.write("sub/c.com", b"c")
        self.assertEqual(len(self.scan(max_candidates=1)[0]), 1)
        self.assertTrue(self.scan(max_candidates=1)[1])
        self.assertTrue(self.scan(max_entries=1)[1])
        self.assertTrue(self.scan(max_depth=0)[1])
        self.assertEqual(self.scan(cancelled=lambda: True), ({}, True))

    def test_root_symlink_rejected(self):
        link = self.root.parent / "link"
        link.symlink_to(self.root, target_is_directory=True)
        with self.assertRaises(OSError):
            scan_folder(str(link))

    def test_prefill_only_explicit_launch_path(self):
        for runner, key in (("linux", "exe"), ("wine", "exe"), ("dosbox", "main_file")):
            with self.subTest(runner=runner):
                selected = ExecutableCandidate(str(self.root / "chosen.exe"), runner)
                self.assertEqual(selected.game_options(), {key: selected.path, "working_dir": str(self.root)})
