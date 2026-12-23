"""Bounded, read-only discovery of possible launch files in a dropped folder.

Candidates are not proof a file is a game. The GUI must let the user choose
before writing any launch configuration or executing anything.
"""

import os
import stat
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Literal


@dataclass(frozen=True)
class ExecutableCandidate:
    path: str
    runner: str

    def game_options(self) -> dict[str, str]:
        """Prefill only the chosen launch path and working directory."""
        entry = "main_file" if self.runner == "dosbox" else "exe"
        return {entry: self.path, "working_dir": str(Path(self.path).parent)}


@dataclass(frozen=True)
class ScanResult:
    candidates: tuple[ExecutableCandidate, ...]
    truncated: bool = False


_IGNORED_DIRS = {"_commonredist", "redist", "redistributables", "__pycache__", "node_modules"}
_IGNORED_STEMS = {"notepad", "uninstall", "uninstaller", "unins000", "setup", "install", "crashreporter", "dxsetup"}


def _classify(fd: int, name: str, mode: int) -> str | None:
    path = Path(name)
    stem, suffix = path.stem.casefold(), path.suffix.casefold()
    if stem in _IGNORED_STEMS or stem.startswith(("unins00", "vcredist", "vc_redist")):
        return None
    if suffix in (".com", ".bat"):
        # DOS COM/BAT have no reliable magic. These remain user-selected hints.
        return "dosbox"
    header = os.pread(fd, 64, 0)
    if suffix == ".exe" and header.startswith(b"MZ"):
        if len(header) >= 64:
            pe_offset = int.from_bytes(header[60:64], "little")
            if 64 <= pe_offset <= 1024 * 1024:
                signature = os.pread(fd, 4, pe_offset)
                if signature == b"PE\0\0" or signature[:2] in (b"NE", b"LE", b"LX"):
                    return "wine"
        # MZ without a recognized secondary header is only a DOS candidate.
        return "dosbox" if len(header) >= 28 else None
    if not mode & 0o111 or ".so" in path.name.casefold():
        return None
    if header.startswith(b"\x7fELF") and len(header) >= 18 and header[5] in (1, 2):
        endian: Literal["little", "big"] = "little" if header[5] == 1 else "big"
        if int.from_bytes(header[16:18], endian) in (2, 3):
            return "linux"
    if header.startswith(b"#!") and suffix == ".sh":
        return "linux"
    return None


def scan_folder(
    directory: str,
    *,
    max_entries: int = 10000,
    max_depth: int = 8,
    max_candidates: int = 200,
    cancelled: Callable[[], bool] | None = None,
) -> ScanResult:
    """Return deterministic candidates; refuse links, mount crossings, and unbounded scans."""
    if min(max_entries, max_candidates) < 1 or max_depth < 0:
        raise ValueError("Invalid scan limits")
    root = os.path.abspath(directory)
    flags = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
    root_fd = os.open(root, flags)
    candidates: list[ExecutableCandidate] = []
    visited = 0
    truncated = False
    try:
        device = os.fstat(root_fd).st_dev

        def walk(parent: int, relative: str, depth: int) -> None:
            nonlocal visited, truncated
            # Bound collection before sorting, even if a directory is enormous.
            entries: list[str] = []
            with os.scandir(parent) as iterator:
                for entry in iterator:
                    if visited >= max_entries or (cancelled and cancelled()):
                        truncated = True
                        break
                    visited += 1
                    entries.append(entry.name)
            for name in sorted(entries, key=lambda value: (value.casefold(), value)):
                if len(candidates) >= max_candidates or (cancelled and cancelled()):
                    truncated = True
                    return
                if name.startswith(".") or name.casefold() in _IGNORED_DIRS:
                    continue
                try:
                    name.encode("utf-8")
                except UnicodeEncodeError:
                    continue
                path = os.path.join(relative, name)
                try:
                    info = os.stat(name, dir_fd=parent, follow_symlinks=False)
                    if info.st_dev != device:
                        continue
                    if stat.S_ISDIR(info.st_mode):
                        if depth >= max_depth:
                            truncated = True
                            continue
                        child = os.open(name, flags, dir_fd=parent)
                        try:
                            actual = os.fstat(child)
                            if (actual.st_dev, actual.st_ino) == (info.st_dev, info.st_ino):
                                walk(child, path, depth + 1)
                        finally:
                            os.close(child)
                    elif stat.S_ISREG(info.st_mode):
                        if Path(name).suffix.casefold() not in (".exe", ".com", ".bat") and not info.st_mode & 0o111:
                            continue
                        fd = os.open(name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=parent)
                        try:
                            actual = os.fstat(fd)
                            if stat.S_ISREG(actual.st_mode) and (actual.st_dev, actual.st_ino) == (
                                info.st_dev,
                                info.st_ino,
                            ):
                                runner = _classify(fd, name, actual.st_mode)
                                if runner:
                                    candidates.append(ExecutableCandidate(os.path.join(root, path), runner))
                        finally:
                            os.close(fd)
                except OSError:
                    # Disappearing files, inaccessible directories and raced links do not abort the scan.
                    continue

        walk(root_fd, "", 0)
    finally:
        os.close(root_fd)
    return ScanResult(tuple(candidates), truncated)
