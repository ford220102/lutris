"""Recognize missing-library errors in Wine output."""

import re

_MISSING_DLL = re.compile(
    r"^[ \t]*(?:[0-9]+\.[0-9]+:)?(?:[0-9a-f]{4,8}:){0,2}err:module:import_dll Library "
    r'([a-z0-9_.+-]{1,128}\.dll)(?: \(which is needed by L?"[^\r\n]*"\))? not found[ \t]*\r?$',
    re.IGNORECASE | re.MULTILINE | re.ASCII,
)


def find_missing_dlls(log: str) -> list[str]:
    """Return distinct DLLs explicitly reported missing, in first-seen order."""
    missing: dict[str, str] = {}
    for match in _MISSING_DLL.finditer(log):
        dll = match[1]
        missing.setdefault(dll.lower(), dll)
    return list(missing.values())
