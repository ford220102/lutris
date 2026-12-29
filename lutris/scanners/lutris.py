import os

from lutris.api import get_api_games, get_game_installers
from lutris.database.games import get_games
from lutris.installer.errors import MissingGameDependencyError
from lutris.installer.interpreter import ScriptInterpreter
from lutris.services.lutris import download_lutris_media
from lutris.util.log import logger
from lutris.util.strings import slugify


def get_game_slugs_and_folders(dirname):
    """Scan a directory for games previously installed with lutris.

    Returns a dict mapping a game slug to the list of folders that slugify to it.
    Distinct folders can share a slug (e.g. "Game" and "game"); every folder is
    kept so no installed game is silently dropped during a library scan.
    """
    folders = sorted(os.listdir(dirname))
    game_folders: dict[str, list[str]] = {}
    for folder in folders:
        if not os.path.isdir(os.path.join(dirname, folder)):
            continue
        slug = slugify(folder)
        game_folders.setdefault(slug, []).append(folder)
    return game_folders


def _alias_slugs(api_game):
    """Yield the api_game slug and every alias slug.

    Accepts aliases as strings or dicts with a "slug" key, and tolerates a
    missing or None aliases value so real API responses never raise TypeError.
    """
    yield api_game["slug"]
    for alias in api_game.get("aliases", []) or []:
        if isinstance(alias, dict):
            alias = alias.get("slug")
        if isinstance(alias, str) and alias:
            yield alias


def find_game_folder(dirname, api_game, slugs_map):
    for slug in _alias_slugs(api_game):
        if not slug:
            continue
        for folder in slugs_map.get(slug, []):
            game_folder = os.path.join(dirname, folder)
            if os.path.isdir(game_folder):
                return game_folder
    return None


def find_game_folders(dirname, api_game, slugs_map):
    """Return all existing folders matching the api_game slug or any alias slug.

    Every colliding folder is returned so scan_directory can evaluate each one
    instead of stopping at the first existing candidate.
    """
    found = []
    for slug in _alias_slugs(api_game):
        if not slug:
            continue
        for folder in slugs_map.get(slug, []):
            game_folder = os.path.join(dirname, folder)
            if os.path.isdir(game_folder) and game_folder not in found:
                found.append(game_folder)
    return found


def detect_game_from_installer(game_folder, installer):
    try:
        exe_path = installer["script"]["game"].get("exe")
    except KeyError:
        exe_path = installer["script"].get("exe")
    if not exe_path:
        try:
            exe_path = installer["script"]["game"].get("main_file")
        except KeyError:
            pass
    if not exe_path:
        return None
    exe_path = exe_path.replace("$GAMEDIR/", "")
    full_path = os.path.join(game_folder, exe_path)
    if os.path.exists(full_path):
        return full_path


def find_game(game_folder, api_game):
    installers = get_game_installers(api_game["slug"])
    for installer in installers:
        full_path = detect_game_from_installer(game_folder, installer)
        if full_path:
            return full_path, installer
    return None, None


def get_used_directories():
    directories = set()
    for game in get_games():
        if game["directory"]:
            directories.add(game["directory"])
    return directories


def install_game(installer, game_folder):
    interpreter = ScriptInterpreter(installer)
    interpreter.target_path = game_folder
    interpreter.installer.save()


def scan_directory(dirname):
    """Scan all folders and report each as installed or missing.

    Both result maps use the local folder slug as the key and a list of folder
    names as the value, just like get_game_slugs_and_folders. A colliding
    slug can occur in both maps when only some of its folders are installed.
    """
    slugs_map = get_game_slugs_and_folders(dirname)
    directories = get_used_directories()
    api_games = get_api_games(list(slugs_map.keys()))
    slugs_seen = set()
    for api_game in api_games:
        if api_game["slug"] in slugs_seen:
            continue
        slugs_seen.add(api_game["slug"])
        for game_folder in find_game_folders(dirname, api_game, slugs_map):
            if game_folder in directories:
                continue
            full_path, installer = find_game(game_folder, api_game)
            if not full_path:
                continue
            logger.info("Found %s in %s", api_game["name"], full_path)
            try:
                install_game(installer, game_folder)
            except MissingGameDependencyError as ex:
                logger.error("Skipped %s: %s", api_game["name"], ex)
                continue
            directories.add(game_folder)
            download_lutris_media(installer["game_slug"])

    # Partition the original folder inventory, not the API's canonical slugs:
    # aliases, unknown folders and unsuccessful installs must remain visible.
    installed_map: dict[str, list[str]] = {}
    missing_map: dict[str, list[str]] = {}
    for slug, folders in slugs_map.items():
        for folder in folders:
            if os.path.join(dirname, folder) in directories:
                installed_map.setdefault(slug, []).append(folder)
            else:
                missing_map.setdefault(slug, []).append(folder)
    return installed_map, missing_map
