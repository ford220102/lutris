"""Read-only metadata exposed by the Lutris game detail endpoint."""

from typing import Any


def _short_text(value: Any, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return " ".join(value.split())[:limit].strip()


def normalize_public_game_metadata(details: Any) -> dict[str, Any]:
    """Select public display fields; ignore unknown values and never change game data."""
    if not isinstance(details, dict) or details.get("is_public") is False:
        return {}
    result: dict[str, Any] = {}
    year = details.get("year")
    if type(year) is int and 1800 <= year <= 2200:
        result["year"] = year
    for field in ("publisher", "developer"):
        name = _short_text(details.get(field), 127)
        if name:
            result[field] = name
    for field in ("genres", "platforms"):
        values = details.get(field)
        if not isinstance(values, list):
            continue
        names = []
        for item in values[:100]:
            name = _short_text(item.get("name"), 50) if isinstance(item, dict) else ""
            if name and name not in names:
                names.append(name)
            if len(names) >= 20:
                break
        if names:
            result[field] = names
    return result
