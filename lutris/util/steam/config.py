"""Handle Steam configuration"""

import os
import stat
from collections import OrderedDict
from typing import Any, Callable, Iterable

import requests

from lutris import settings
from lutris.util import system
from lutris.util.log import logger
from lutris.util.steam.steamid import SteamID
from lutris.util.steam.vdfutils import vdf_parse, vdf_parse_with_status

STEAM_DATA_DIRS = (
    "~/.steam/debian-installation",
    "~/.steam",
    "~/.local/share/steam",
    "~/.local/share/Steam",
    "~/snap/steam/common/.local/share/Steam",
    "~/.steam/steam",
    # Flatpak Steam (com.valvesoftware.Steam). Current builds keep everything
    # under the app's sandboxed HOME at .local/share/Steam; older builds used
    # data/steam. Both are listed so either layout is detected.
    "~/.var/app/com.valvesoftware.Steam/.local/share/Steam",
    "~/.var/app/com.valvesoftware.Steam/.local/share/steam",
    "~/.var/app/com.valvesoftware.Steam/data/steam",
    "~/.var/app/com.valvesoftware.Steam/data/Steam",
    "/usr/share/steam",
    "/usr/local/share/steam",
)
STEAM_ACCOUNT_SETTING = "active_steam_account"


def get_steam_dir() -> str | None:
    """Main installation directory for Steam"""
    steam_dir = search_in_steam_dirs("steamapps")
    if steam_dir:
        return steam_dir[: -len("steamapps")]
    return None


def search_in_steam_dirs(file: str) -> str | None:
    """Find the (last) file/dir in all the Steam directories"""
    for candidate in STEAM_DATA_DIRS:
        path = system.fix_path_case(os.path.join(os.path.expanduser(candidate), file))
        if path and system.path_exists(path):
            return path
    return None


def get_default_acf(appid: str, name: str) -> dict[str, Any]:
    """Return a default configuration usable to
    create a runnable game in Steam"""

    userconfig = OrderedDict()
    userconfig["name"] = name
    userconfig["gameid"] = appid

    appstate = OrderedDict()
    appstate["appID"] = appid
    appstate["Universe"] = "1"
    appstate["StateFlags"] = "1026"
    appstate["installdir"] = name
    appstate["UserConfig"] = userconfig
    return {"AppState": appstate}


def read_user_config() -> dict[str, Any] | None:
    config_filename = search_in_steam_dirs("config/loginusers.vdf")
    if not config_filename or not system.path_exists(config_filename):
        return None
    with open(config_filename, "r", encoding="utf-8") as steam_config_file:
        config: dict[str, Any] = vdf_parse(steam_config_file, {})
    return config


def get_config_value(config: dict[str, Any], key: str, warn_if_missing: bool = True) -> Any:
    """Fetch a value from a configuration in a case insensitive way"""
    keymap = {k.lower(): k for k in config.keys()}
    if key.lower() not in keymap:
        if warn_if_missing:
            logger.warning("Config key %s not found in %s", key, ", ".join(list(config.keys())))
        return None
    return config[keymap[key.lower()]]


def get_user_data_dirs() -> tuple[str, list[str]]:
    """Return the list of available Steam user config directories (using a SteamID32)
    and the base path where the settings are located (Returns the 1st location found)
    """
    for steam_dir in STEAM_DATA_DIRS:
        userdata_path = os.path.join(os.path.expanduser(steam_dir), "userdata")
        if not os.path.exists(userdata_path):
            continue
        user_ids = [f for f in os.listdir(userdata_path) if f.isnumeric()]
        if user_ids:
            return userdata_path, user_ids
    return "", []


def _account_recency(account: dict[str, Any]) -> tuple[int, int]:
    """Sort key putting the most recently used account first"""
    most_recent = get_config_value(account, "mostrecent", warn_if_missing=False) == "1"
    try:
        timestamp = int(get_config_value(account, "timestamp", warn_if_missing=False) or 0)
    except (TypeError, ValueError):
        timestamp = 0
    return int(most_recent), timestamp


def get_steam_users() -> list[dict[str, Any]]:
    """Return a list of available Steam users.
    Most recently used account is 1st in the list."""
    user_config = read_user_config()
    if not user_config or "users" not in user_config:
        return []
    steam_users = []
    for steam_id, account in user_config["users"].items():
        account["steamid64"] = steam_id
        steam_users.append(account)
    # Steam stopped writing MostRecent, leaving the accounts in file order and
    # the wrong one syncing on a multi-account setup. Timestamp is the login
    # time and is still written, so it decides when MostRecent is absent.
    steam_users.sort(key=_account_recency, reverse=True)
    return steam_users


def get_active_steamid64() -> str:
    """Return the currently active Steam ID"""
    steam_ids = [u["steamid64"] for u in get_steam_users()]
    active_steam_id = settings.read_setting(STEAM_ACCOUNT_SETTING)
    if active_steam_id in steam_ids:
        return active_steam_id
    if steam_ids:
        return str(steam_ids[0])
    return ""


def convert_steamid64_to_steamid32(steamid64: str) -> str:
    """Return the 32-bit variant of SteamIDs, used for folder names in userdata"""
    if not steamid64.isnumeric():
        return ""
    steam_id = SteamID.from_steamid64(int(steamid64))
    return str(steam_id.get_32_bit_community_id())


def get_steam_library(steamid: str) -> list[dict[str, Any]]:
    """Return the list of games owned by a SteamID"""
    if not steamid:
        raise ValueError("Missing SteamID")
    steam_games_url = (
        "https://api.steampowered.com/"
        "IPlayerService/GetOwnedGames/v0001/"
        "?key={}&steamid={}&format=json&include_appinfo=1"
        "&include_played_free_games=1".format(settings.STEAM_API_KEY, steamid)
    )
    response = requests.get(steam_games_url, timeout=30)
    if response.status_code > 400:
        logger.error("Invalid response from steam: %s", response)
        return []
    json_data = response.json()
    response = json_data["response"]
    if not response:
        # Don't log the URL, it contains the Steam API key
        logger.info("No games returned for SteamID %s, its game details may be private", steamid)
        return []
    if "games" in response:
        games: list[dict[str, Any]] = response["games"]
        return games
    if "game_count" in response and response["game_count"] == 0:
        return []
    logger.error("Weird response: %s", json_data)
    return []


class SteamConfig(dict[str, Any]):
    """Best-effort VDF data accompanied by its structural completeness."""

    def __init__(self, data: dict[str, Any], complete: bool) -> None:
        super().__init__(data)
        self.complete = complete


def _read_vdf_config(filename: str, keys: list[str]) -> SteamConfig | None:
    try:
        with open(filename, "r", encoding="utf-8", errors="surrogateescape") as stream:
            before = os.fstat(stream.fileno())
            data, complete = vdf_parse_with_status(stream)
            after = os.fstat(stream.fileno())
    except FileNotFoundError:
        return None
    except (OSError, ValueError):
        logger.warning("Unable to read Steam configuration %s", filename, exc_info=True)
        return None

    def version(info: os.stat_result) -> tuple[int, int, int, int]:
        return info.st_dev, info.st_ino, info.st_size, info.st_mtime_ns

    try:
        # File replacement during the read is also an incomplete snapshot.
        current = os.stat(filename)
        complete = complete and version(before) == version(after) == version(current)
    except OSError:
        complete = False
    entry: Any = data
    for key in keys:
        if not isinstance(entry, dict):
            return None
        matches = [name for name in entry if name.lower() == key.lower()]
        if len(matches) > 1:
            logger.warning("Ambiguous Steam configuration key %s in %s", key, filename)
            return None
        entry = entry[matches[0]] if matches else None
    if not isinstance(entry, dict):
        logger.warning("Steam configuration %s does not contain %s", filename, keys[-1])
        return None
    if not complete:
        logger.warning("Incomplete Steam VDF: %s", filename)
    return SteamConfig(entry, complete)


def read_config(steam_data_dir: str | None) -> dict[str, Any] | None:
    """Read the Steam configuration, retaining partial data for non-destructive imports."""
    if not steam_data_dir:
        return None
    return _read_vdf_config(
        os.path.join(steam_data_dir, "config/config.vdf"),
        ["InstallConfigStore", "Software", "Valve", "Steam"],
    )


def read_library_folders(steam_data_dir: str | None) -> dict[str, Any] | None:
    """Read the libraryfolders configuration, retaining usable entries if truncated."""
    if not steam_data_dir:
        return None
    library = _read_vdf_config(os.path.join(steam_data_dir, "config/libraryfolders.vdf"), ["libraryfolders"])
    if library is not None:
        # The contentstatsid key is metadata, not a library path.
        for key in list(library):
            if key.lower() == "contentstatsid":
                del library[key]
    return library


def get_steam_config() -> dict[str, Any] | None:
    """Return the "Steam" part of Steam's config.vdf as a dict."""
    return read_config(get_steam_dir())


def get_library_config() -> dict[str, Any] | None:
    """Return the "libraryfolders" part of Steam's libraryfolders.vdf as a dict"""
    return read_library_folders(get_steam_dir())


DirectoryIdentity = tuple[int, int]


def steam_directory_identity(path: str) -> DirectoryIdentity:
    """Use the directory device and inode, matching system.list_unique_folders."""
    info = os.stat(path)
    if not stat.S_ISDIR(info.st_mode):
        raise NotADirectoryError(path)
    return info.st_dev, info.st_ino


class SteamAppsPaths(list[str]):
    """A list-compatible discovery snapshot, including errors and directory identities."""

    def __init__(self) -> None:
        super().__init__()
        self.complete = True
        self.identities: dict[str, DirectoryIdentity] = {}


def _discover_config(reader: Callable[[], dict[str, Any] | None]) -> dict[str, Any] | None:
    try:
        return reader()
    except (OSError, ValueError):
        logger.warning("Unable to discover Steam libraries from configuration", exc_info=True)
        return None


def _config_complete(config: dict[str, Any] | None) -> bool:
    return isinstance(config, dict) and getattr(config, "complete", True) is True


def _configured_libraries(
    steam_config: dict[str, Any] | None, library_config: dict[str, Any] | None
) -> tuple[list[str], bool]:
    """Extract valid configured roots without discarding the other entries on errors."""
    complete = _config_complete(steam_config) and _config_complete(library_config)
    roots = []
    if isinstance(steam_config, dict):
        for key, path in steam_config.items():
            if key.lower().startswith("baseinstallfolder_"):
                if not isinstance(path, str) or not path:
                    complete = False
                    continue
                roots.append(path)
    if isinstance(library_config, dict):
        for key, entry in library_config.items():
            if not str(key).isdigit():
                continue
            if isinstance(entry, str):
                path = entry
            elif isinstance(entry, dict):
                # Do not let a case-insensitive lookup pick an arbitrary path
                # or mounted flag from an ambiguous library entry.
                if len({name.lower() for name in entry}) != len(entry):
                    complete = False
                    continue
                mounted = get_config_value(entry, "mounted", warn_if_missing=False)
                if mounted is not None and str(mounted) != "1":
                    complete = False
                    continue
                path = get_config_value(entry, "path", warn_if_missing=False)
            else:
                complete = False
                continue
            if not isinstance(path, str) or not path:
                complete = False
                continue
            roots.append(path)
    return roots, complete and bool(roots)


def get_steamapps_dirs() -> SteamAppsPaths:
    """Discover readable Steam directories while retaining the completeness signal."""
    result = SteamAppsPaths()
    seen: set[DirectoryIdentity] = set()

    def add_path(path: str, required: bool = False) -> None:
        try:
            path = system.fix_path_case(path)
            identity = steam_directory_identity(path)
        except (FileNotFoundError, NotADirectoryError):
            if required:
                result.complete = False
                logger.warning("Steam directory is unavailable: %s", path)
            return
        except (OSError, ValueError):
            result.complete = False
            logger.warning("Unable to identify Steam directory %s", path, exc_info=True)
            return
        if identity not in seen:
            seen.add(identity)
            result.append(path)
            result.identities[path] = identity

    # Extra compatibility tool paths may be stale or inaccessible; do not let
    # stat failure here discard the ordinary Steam library paths.
    for path in os.getenv("STEAM_EXTRA_COMPAT_TOOLS_PATHS", "").split(":"):
        if path:
            add_path(path, required=True)
    for data_dir in STEAM_DATA_DIRS:
        for directory in ("steamapps", "compatibilitytools.d"):
            add_path(os.path.join(os.path.expanduser(data_dir), directory))

    # Read each source independently so a broken legacy config does not prevent
    # importing from readable libraryfolders, or vice versa.
    steam_config = _discover_config(get_steam_config)
    library_config = _discover_config(get_library_config)
    roots, complete = _configured_libraries(steam_config, library_config)
    result.complete = result.complete and complete
    for root in roots:
        add_path(os.path.join(root, "steamapps"), required=True)
    return result


def can_prune_missing_steam_games(scanned_paths: Iterable[str]) -> bool:
    """Only infer absence after complete discovery and matching directory identities."""
    if isinstance(scanned_paths, SteamAppsPaths) and not scanned_paths.complete:
        return False
    try:
        scanned = {path: steam_directory_identity(path) for path in scanned_paths}
        if isinstance(scanned_paths, SteamAppsPaths) and scanned != scanned_paths.identities:
            return False
        if not scanned:
            return False
        roots, complete = _configured_libraries(
            _discover_config(get_steam_config), _discover_config(get_library_config)
        )
        if not complete:
            return False
        scanned_identities = set(scanned.values())
        for root in roots:
            path = system.fix_path_case(os.path.join(root, "steamapps"))
            if steam_directory_identity(path) not in scanned_identities:
                return False
    except (OSError, ValueError):
        return False
    return True
