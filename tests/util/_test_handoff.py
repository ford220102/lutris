import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from lutris.util.handoff import MAX_MANIFEST_SIZE, read_handoff_preview


class TestHandoffPreview(TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name) / "build"
        self.root.mkdir()
        self.program = self.root / "bin" / "test-port"
        self.program.parent.mkdir()
        # A regular executable fixture; it is deliberately never executed.
        self.program.touch(mode=0o700)
        self.manifest = self.root / "handoff.json"
        self.data = {
            "handoff": 1,
            "kind": "port",
            "name": "Preview test",
            "launch": {
                "program": {"linux": "bin/test-port"},
                "args": ["--data", "my assets"],
                "options": {"fullscreen": ["--fullscreen"], "windowed": ["--windowed"]},
            },
        }

    def read(self):
        self.manifest.write_text(json.dumps(self.data), encoding="utf-8")
        return read_handoff_preview(self.root)

    def test_preview_keeps_argument_boundaries_and_working_directory(self):
        preview = self.read()
        self.assertEqual(preview.root, self.root.resolve())
        self.assertEqual(preview.program, self.program.resolve())
        self.assertEqual(preview.arguments(), ("--data", "my assets"))
        self.assertEqual(preview.arguments("fullscreen"), ("--data", "my assets", "--fullscreen"))
        self.assertEqual(preview.arguments("windowed"), ("--data", "my assets", "--windowed"))
        with self.assertRaises(ValueError):
            preview.arguments("unsupported")

    def test_invalid_program_paths(self):
        for path in ("/usr/bin/true", "../outside", "bin/../bin/test-port", "C:/outside", "C:\\outside"):
            with self.subTest(path=path):
                self.data["launch"]["program"]["linux"] = path
                with self.assertRaises(ValueError):
                    self.read()

    def test_symlink_outside_build_is_rejected(self):
        outside = self.root.parent / "outside"
        outside.touch(mode=0o700)
        self.program.unlink()
        self.program.symlink_to(outside)
        with self.assertRaises(ValueError):
            self.read()

    def test_unsupported_format_and_kind(self):
        for version in (True, 2, "1"):
            with self.subTest(version=version):
                self.data["handoff"] = version
                with self.assertRaises(ValueError):
                    self.read()
        self.data["handoff"] = 1
        self.data["kind"] = "emulator"
        with self.assertRaises(ValueError):
            self.read()

    def test_invalid_arguments(self):
        for args in ("--data", [1], ["\x00"], ["a"] * 33):
            with self.subTest(args=args):
                self.data["launch"]["args"] = args
                with self.assertRaises(ValueError):
                    self.read()

    def test_unsupported_fields_are_not_interpreted(self):
        self.data["ready"] = ["--ready"]
        self.data["launch"]["env"] = {"HANDOFF_TEST": "unused"}
        self.data["launch"]["options"]["future-mode"] = ["--future"]
        preview = self.read()
        self.assertEqual(tuple(key for key, _args in preview.options), ("fullscreen", "windowed"))

    def test_oversized_manifest(self):
        self.manifest.write_bytes(b" " * (MAX_MANIFEST_SIZE + 1))
        with self.assertRaises(ValueError):
            read_handoff_preview(self.root)

    def test_duplicate_keys_are_rejected(self):
        self.manifest.write_text('{"handoff": 1, "handoff": 2}', encoding="utf-8")
        with self.assertRaises(ValueError):
            read_handoff_preview(self.root)
