"""Read and write VDF files"""

import re
from typing import IO, Any

# Lutris Modules
from lutris.util.log import logger


def vdf_parse(steam_config_file: IO[str], config: dict[str, Any]) -> dict[str, Any]:
    """Parse a Steam config file and return the contents as a dict."""
    line = " "
    while line:
        try:
            line = steam_config_file.readline()

        except UnicodeDecodeError:
            logger.error(
                "Error while reading Steam VDF file %s. Returning %s",
                steam_config_file,
                config,
            )

            return config
        if not line or line.strip() == "}":
            return config
        while not line.strip().endswith('"'):
            nextline = steam_config_file.readline()
            if not nextline:
                break
            line = line[:-1] + nextline
        # Handle escaped quotes in values by temporarily replacing them
        # This allows split('"') to work correctly
        line = line.replace('\\"', "\x00")  # Use null as placeholder
        line_elements = line.strip().split('"')
        # Restore escaped quotes in the parsed values
        line_elements = [elem.replace("\x00", '"') for elem in line_elements]
        if len(line_elements) == 3:
            key = line_elements[1]
            steam_config_file.readline()  # skip '{'
            config[key] = vdf_parse(steam_config_file, {})
        else:
            try:
                config[line_elements[1]] = line_elements[3]
            except IndexError:
                logger.error("Malformed config file: %s", line)
    return config


def vdf_parse_with_status(steam_config_file: IO[str]) -> tuple[dict[str, Any], bool]:
    """Parse quoted Steam VDF, returning partial mappings and structural completeness.

    The legacy parser accepts EOF in nested objects. That is useful for best-effort
    importing, but not safe as evidence that an unlisted library is absent.
    """
    config: dict[str, Any] = {}
    lines: list[str] = []
    complete = True
    # Configuration readers use surrogateescape so a decoding failure cannot
    # swallow an otherwise readable prefix buffered in the same read. Never
    # accept the malformed token or anything following the first invalid byte.
    invalid_unicode = re.compile(r"[\ud800-\udfff]")
    try:
        for line in steam_config_file:
            invalid = invalid_unicode.search(line)
            if invalid is not None:
                lines.append(line[: invalid.start()])
                complete = False
                break
            lines.append(line)
    except (OSError, UnicodeDecodeError):
        # Keep text already delivered by a strict reader before its failure.
        complete = False
    text = "".join(lines)

    # Treat braces only as syntax outside quoted strings. A stack distinguishes
    # closing an individual library from closing the enclosing libraryfolders.
    # Track keys as Steam's case-insensitive lookups see them.
    stack: list[tuple[dict[str, Any], set[str]]] = [(config, set())]
    key = None
    pos = 0

    def store_value(name: str, value: Any) -> None:
        nonlocal complete
        current, seen_keys = stack[-1]
        normalized = name.lower()
        if normalized in seen_keys:
            complete = False
        seen_keys.add(normalized)
        current[name] = value

    while pos < len(text):
        char = text[pos]
        pos += 1
        if char.isspace() or (char == "\ufeff" and pos == 1):
            continue
        if char == "/" and text[pos : pos + 1] == "/":
            end = text.find("\n", pos)
            pos = len(text) if end == -1 else end + 1
            continue
        if char == "}":
            if key is not None or len(stack) == 1:
                return config, False
            stack.pop()
            continue
        if char == "{":
            if key is None:
                return config, False
            obj: dict[str, Any] = {}
            store_value(key, obj)
            stack.append((obj, set()))
            key = None
            continue
        if char != '"':
            return config, False

        value = []
        while pos < len(text):
            char = text[pos]
            pos += 1
            if char == '"':
                break
            if char == "\\" and pos < len(text) and text[pos] in ('"', "\\"):
                value.append(text[pos])
                pos += 1
            else:
                value.append(char)
        else:
            return config, False
        token = "".join(value)
        if key is None:
            key = token
        else:
            store_value(key, token)
            key = None

    return config, complete and len(stack) == 1 and key is None


def to_vdf(dict_data: dict[str, Any], level: int = 0) -> str:
    """Convert a dictionnary to Steam config file format"""
    vdf_data = ""
    for key in dict_data:
        value = dict_data[key]
        if isinstance(value, dict):
            vdf_data += '%s"%s"\n' % ("\t" * level, key)
            vdf_data += "%s{\n" % ("\t" * level)
            vdf_data += to_vdf(value, level + 1)
            vdf_data += "%s}\n" % ("\t" * level)
        else:
            vdf_data += '%s"%s"\t\t"%s"\n' % ("\t" * level, key, value)
    return vdf_data


def vdf_write(vdf_path: str, config: dict[str, Any]) -> None:
    """Write a Steam configuration to a vdf file"""
    vdf_data = to_vdf(config)
    with open(vdf_path, "w", encoding="utf-8") as vdf_file:
        vdf_file.write(vdf_data)
