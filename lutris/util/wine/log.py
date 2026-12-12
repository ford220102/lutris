"""Recognize missing-library errors in Wine output."""

import re

_MISSING_DLL = re.compile(
    r"^[ \t]*(?:[0-9]+\.[0-9]+:)?(?:[0-9a-f]{4,8}:){0,2}err:module:import_dll Library "
    r'([a-z0-9_.+-]{1,128}\.dll)(?: \(which is needed by L?"[^\r\n]*"\))? not found[ \t]*\r?$',
    re.IGNORECASE | re.MULTILINE | re.ASCII,
)


def find_missing_dll(log: str) -> str | None:
    """Return the first DLL Wine explicitly reported missing, if present."""
    match = _MISSING_DLL.search(log)
    return match[1] if match else None
