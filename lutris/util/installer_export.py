"""Export the saved installer recipe, without replaying or modifying it."""

import os
import tempfile
from copy import deepcopy
from typing import Any

import yaml


def build_saved_installer(config: dict[str, Any], runner: str) -> dict[str, Any]:
    """Return a local recipe for review; do not infer missing install steps."""
    script = config.get("script")
    if not isinstance(script, dict) or not script:
        raise ValueError("No saved installer recipe")
    result: dict[str, Any] = {}
    for key in ("name", "slug", "game_slug", "version"):
        value = config.get(key)
        if not isinstance(value, str) or not value.strip():
            raise ValueError("Saved installer metadata is incomplete: %s" % key)
        result[key] = value
    if not isinstance(runner, str) or not runner:
        raise ValueError("Saved installer runner is missing")
    result["runner"] = runner
    if isinstance(config.get("year"), int):
        result["year"] = config["year"]
    exported_script = deepcopy(script)
    # Local environment overrides can contain passwords and tokens. Other arbitrary
    # commands and URLs still require human review before sharing the saved recipe.
    if isinstance(exported_script.get("system"), dict):
        exported_script["system"].pop("env", None)
    result["script"] = exported_script
    return result


def write_saved_installer(config: dict[str, Any], path: str) -> None:
    """Write a private YAML file without replacing an existing destination."""
    directory = os.path.dirname(os.path.abspath(path))
    temporary_path = None
    try:
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=directory, delete=False) as handle:
            temporary_path = handle.name
            yaml.safe_dump(config, handle, default_flow_style=False, sort_keys=False)
        # Publishing a new hard link is atomic and refuses an existing path.
        os.link(temporary_path, path)
    finally:
        if temporary_path:
            os.unlink(temporary_path)
