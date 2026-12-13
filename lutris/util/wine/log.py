"""Recognize missing-library errors in Wine output."""

import re
from itertools import islice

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


_VC_RUNTIME = re.compile(r"(?:msvcp140(?:_[12])?|mfc140u?|vcruntime140(?:_1)?)[.]dll", re.IGNORECASE | re.ASCII)
_D3DX9_RUNTIME = re.compile(r"d3dx9_[0-9]{2}[.]dll", re.IGNORECASE | re.ASCII)
_VULKAN_MAP_FAILURE = re.compile(r"\bVK_ERROR_MEMORY_MAP_FAILED\b")
_SHADER_DEBUG = re.compile(
    r"^[ \t]*(?:[0-9]+\.[0-9]+:)?(?:[0-9a-f]{4,8}:){0,2}fixme:d3dcompiler:",
    re.MULTILINE | re.ASCII,
)


def identify_log_hints(log: str, missing_dlls: list[str]) -> list[str]:
    """Recognize reported patterns without assuming an exact cause or changing settings."""
    hints = []
    if any(_VC_RUNTIME.fullmatch(dll) for dll in missing_dlls):
        hints.append("vc_runtime")
    if any(_D3DX9_RUNTIME.fullmatch(dll) for dll in missing_dlls):
        hints.append("d3dx9")
    if _VULKAN_MAP_FAILURE.search(log):
        hints.append("vulkan_map")
    # Stop counting once the threshold is reached; avoid retaining matches.
    if sum(1 for _ in islice(_SHADER_DEBUG.finditer(log), 1000)) == 1000:
        hints.append("shader_noise")
    return hints
