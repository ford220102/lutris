"""Read-only preview of the launch subset of Handoff version 1 for Linux ports."""

import json
import os
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath
from typing import Any

MAX_MANIFEST_SIZE = 256 * 1024
DISPLAY_OPTIONS = ("fullscreen", "borderless", "windowed")


def _arguments(value: Any) -> tuple[str, ...]:
    if not isinstance(value, list) or len(value) > 32:
        raise ValueError("Expected an argument list with at most 32 entries")
    if any(not isinstance(arg, str) or not 1 <= len(arg) <= 512 or "\x00" in arg for arg in value):
        raise ValueError("Invalid launch argument")
    return tuple(value)


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate manifest field")
        result[key] = value
    return result


@dataclass(frozen=True)
class HandoffPreview:
    name: str
    root: Path
    program: Path
    args: tuple[str, ...]
    options: tuple[tuple[str, tuple[str, ...]], ...]

    def arguments(self, option: str | None = None) -> tuple[str, ...]:
        """Return literal argument tokens for a selected display mode."""
        if option is None:
            return self.args
        for key, args in self.options:
            if key == option:
                return self.args + args
        raise ValueError("Unsupported display option")


def read_handoff_preview(build: Path) -> HandoffPreview:
    """Inspect a selected build directory without launching or importing anything."""
    root = build.resolve(strict=True)
    manifest = root / "handoff.json"
    if manifest.is_symlink() or not manifest.is_file():
        raise ValueError("Expected a regular handoff.json in the selected directory")
    with manifest.open("rb") as stream:
        raw = stream.read(MAX_MANIFEST_SIZE + 1)
    if len(raw) > MAX_MANIFEST_SIZE:
        raise ValueError("Manifest exceeds 256 KiB")

    data = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique_object)
    if not isinstance(data, dict) or type(data.get("handoff")) is not int or data["handoff"] != 1:
        raise ValueError("Expected Handoff version 1")
    if data.get("kind") != "port":
        raise ValueError("Only native ports are supported by this preview")
    name = data.get("name")
    if not isinstance(name, str) or not 1 <= len(name) <= 100 or not name.strip():
        raise ValueError("Invalid port name")

    launch = data.get("launch")
    if not isinstance(launch, dict) or not isinstance(launch.get("program"), dict):
        raise ValueError("Missing launch program")
    program = launch["program"].get("linux")
    if not isinstance(program, str) or not 1 <= len(program) <= 260 or "\x00" in program:
        raise ValueError("Missing or invalid Linux program")
    # Reject Windows absolute/drive-relative paths as well as POSIX escapes.
    if "\\" in program or PureWindowsPath(program).drive or program.startswith("/") or ".." in program.split("/"):
        raise ValueError("Program must be a relative path inside the build")
    executable = (root / program).resolve(strict=True)
    if not executable.is_relative_to(root) or not executable.is_file() or not os.access(executable, os.X_OK):
        raise ValueError("Program must be an executable file inside the build")

    args = _arguments(launch.get("args", []))
    options = launch.get("options", {})
    if not isinstance(options, dict):
        raise ValueError("Invalid launch options")
    display_options = tuple((key, _arguments(options[key])) for key in DISPLAY_OPTIONS if key in options)
    # No other fields are interpreted, including env, ready, files or saves.
    return HandoffPreview(name, root, executable, args, display_options)
