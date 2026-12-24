"""Steam service"""

import json
import os
import time
from collections import defaultdict
from collections.abc import Callable
from gettext import gettext as _

from lutris import settings
from lutris.config import LutrisConfig, write_game_config
from lutris.database import sql
from lutris.database.games import DbGameDict, add_game, delete_game, get_games, update_existing
from lutris.database.services import ServiceGameCollection
from lutris.game import Game
from lutris.installer.installer_file import InstallerFile
from lutris.services.base import BaseService, ServiceReloadIncomplete
from lutris.services.lutris import sync_media
from lutris.services.service_game import ServiceGame
from lutris.services.service_media import ServiceMedia
from lutris.util import xdgshortcuts
from lutris.util.log import logger
from lutris.util.merge_games import merge_library_data
from lutris.util.steam.appmanifest import AppManifest, get_appmanifests
from lutris.util.steam.config import (
    can_prune_missing_steam_games,
    get_active_steamid64,
    get_steam_library,
    get_steamapps_dirs,
    steam_directory_identity,
)
from lutris.util.strings import slugify


class SteamBanner(ServiceMedia):
    service = "steam"
    size = (184, 69)
    dest_path = os.path.join(settings.CACHE_DIR, "steam/banners")
    file_patterns = ["%s.jpg"]
    api_field = "appid"
    url_pattern = "http://cdn.akamai.steamstatic.com/steam/apps/%s/capsule_184x69.jpg"


class SteamCover(ServiceMedia):
    service = "steam"
    size = (200, 300)
    dest_path = os.path.join(settings.CACHE_DIR, "steam/covers")
    file_patterns = ["%s.jpg"]
    api_field = "appid"
    url_pattern = "http://cdn.steamstatic.com/steam/apps/%s/library_600x900.jpg"


class SteamBannerLarge(ServiceMedia):
    service = "steam"
    size = (460, 215)
    dest_path = os.path.join(settings.CACHE_DIR, "steam/header")
    file_patterns = ["%s.jpg"]
    api_field = "appid"
    url_pattern = "https://cdn.cloudflare.steamstatic.com/steam/apps/%s/header.jpg"


class SteamGame(ServiceGame):
    """ServiceGame for Steam games"""

    service = "steam"
    installer_slug = "steam"
    runner = "steam"

    @classmethod
    def new_from_steam_game(cls, steam_game):
        """Return a Steam game instance from an AppManifest"""
        game = cls()
        game.appid = steam_game["appid"]
        game.game_id = steam_game["appid"]
        game.name = steam_game["name"]
        game.slug = slugify(steam_game["name"])
        game.runner = cls.runner
        game.details = json.dumps(steam_game)
        return game


class SteamService(BaseService):
    id = "steam"
    name = _("Steam")
    icon = "steam-client"
    medias = {
        "banner": SteamBanner,
        "banner_large": SteamBannerLarge,
        "cover": SteamCover,
    }
    default_format = "banner"
    runner = "steam"
    excluded_appids = [
        "221410",  # Steam for Linux
        "228980",  # Steamworks Common Redistributables
        "1070560",  # Steam Linux Runtime
    ]
    game_class = SteamGame

    def load(self):
        """Return importable Steam games"""
        steamid = get_active_steamid64()
        if not steamid:
            raise RuntimeError(_("Unable to find your SteamID in the Steam configuration. Is Steam logged in?"))
        steam_games = get_steam_library(steamid)
        if not steam_games:
            # An empty library almost always means the separate "Game details"
            # setting is private, even when the profile itself is public.
            raise RuntimeError(
                _(
                    "Failed to load games. Check that your Steam profile and your game details "
                    "are both set to public during the sync."
                )
            )
        for steam_game in steam_games:
            if steam_game["appid"] in self.excluded_appids:
                continue
            game = self.game_class.new_from_steam_game(steam_game)
            game.save()
        self.match_games()
        return steam_games

    def match_game(self, service_game, lutris_game):
        super().match_game(service_game, lutris_game)

        if service_game:
            # Copy playtimes from Steam's data
            for game in get_games(filters={"service": self.id, "service_id": service_game["appid"]}):
                steam_game_playtime = json.loads(service_game["details"]).get("playtime_forever")
                playtime = steam_game_playtime / 60
                sql.db_update(settings.DB_PATH, "games", {"playtime": playtime}, conditions={"id": game["id"]})

    def get_installer_files(self, installer, _installer_file_id):
        steam_uri = "$STEAM:%s:."
        appid = str(installer.script["game"]["appid"])
        file = InstallerFile(installer.game_slug, "steam_game", {"url": steam_uri % appid, "filename": appid})
        return [file]

    def install_from_steam(self, manifest):
        """Create a Lutris game for an existing Steam install, or mark an uninstalled one as installed again"""
        if not manifest.is_installed():
            return
        appid = manifest.steamid
        if appid in self.excluded_appids:
            return
        try:
            service_game = ServiceGameCollection.get_game(self.id, appid)
            if not service_game:
                return
            lutris_game_id = "%s-%s" % (self.id, appid)
            existing_games = get_games(filters={"installer_slug": lutris_game_id})
            # Games installed with a Lutris installer have that installer's slug
            existing_ids = {game["id"] for game in existing_games}
            existing_games += [
                game
                for game in get_games(filters={"service": self.id, "service_id": appid})
                if game["id"] not in existing_ids
            ]
            if any(game["installed"] for game in existing_games):
                return
            game_config = LutrisConfig().game_level
            game_config["game"]["appid"] = appid
            configpath = write_game_config(lutris_game_id, game_config)
            if existing_games:
                # Steam has the game again after Lutris uninstalled it. Only put back the runner
                # and config so the name and categories set by the user are kept.
                existing_game = existing_games[0]
                update_existing(
                    id=existing_game["id"],
                    runner="steam",
                    installed=1,
                    installed_at=int(time.time()),
                    configpath=configpath,
                )
                return existing_game["slug"]
            slug = self.get_installed_slug(service_game)
            add_game(
                name=service_game["name"],
                runner="steam",
                slug=slug,
                installed=1,
                installer_slug=lutris_game_id,
                configpath=configpath,
                platform="Linux",
                service=self.id,
                service_id=appid,
            )
            return slug
        except Exception as ex:
            logger.error("Failed to install from Steam: %s", ex)
            return None

    def get_store_url(self, db_game: dict) -> str:
        appid = db_game.get("appid")
        if appid:
            return f"https://store.steampowered.com/app/{appid}"
        return ""

    @property
    def steamapps_paths(self):
        return get_steamapps_dirs()

    @staticmethod
    def _library_identity(path: str) -> tuple[int, int] | None:
        """Get the identity of the directory, following symlinks like library discovery."""
        try:
            return steam_directory_identity(path)
        except (OSError, ValueError) as ex:
            logger.warning("Unable to identify Steam library %s: %s", path, ex)
            return None

    def add_installed_games(self):
        """Sync installed Steam games while preserving existing games on an incomplete scan."""
        stats = {"installed": 0, "removed": 0, "deduped": 0, "paths": []}
        installed_slugs = []
        installed_appids = []

        # Do not discard the discovery status or its initial device/inode snapshots.
        steamapps_paths = self.steamapps_paths
        if not isinstance(steamapps_paths, list):
            steamapps_paths = list(steamapps_paths)
        scan_complete = getattr(steamapps_paths, "complete", True) and can_prune_missing_steam_games(steamapps_paths)
        identities = {path: self._library_identity(path) for path in steamapps_paths}
        discovered_identities = getattr(steamapps_paths, "identities", identities)
        if identities != discovered_identities or None in identities.values():
            scan_complete = False
        scanned_manifests: dict[str, set[str]] = {}

        def can_reconcile() -> bool:
            # A disk can disappear, reveal a different underlying directory or
            # gain a manifest after we read it. Re-check just before any
            # destructive operation.
            nonlocal scan_complete
            if scan_complete:
                for path, identity in identities.items():
                    if identity is None or self._library_identity(path) != identity:
                        logger.warning("Steam library changed during scan: %s", path)
                        scan_complete = False
                        break
            if scan_complete:
                for path, manifests in scanned_manifests.items():
                    try:
                        if set(get_appmanifests(path)) != manifests:
                            logger.warning("Steam library listing changed during scan: %s", path)
                            scan_complete = False
                            break
                    except OSError as ex:
                        logger.warning("Unable to recheck Steam library %s: %s", path, ex)
                        scan_complete = False
                        break
            return scan_complete

        for steamapps_path in steamapps_paths:
            identity = identities[steamapps_path]
            if identity is None or identity != discovered_identities.get(steamapps_path):
                scan_complete = False
                continue
            try:
                manifest_files = get_appmanifests(steamapps_path)
            except OSError as ex:
                logger.warning("Unable to scan Steam library %s: %s", steamapps_path, ex)
                scan_complete = False
                continue
            if self._library_identity(steamapps_path) != identity:
                scan_complete = False
                continue
            scanned_manifests[steamapps_path] = set(manifest_files)
            for appmanifest_file in manifest_files:
                if self._library_identity(steamapps_path) != identity:
                    scan_complete = False
                    break
                if steamapps_path not in stats["paths"]:
                    stats["paths"].append(steamapps_path)
                app_manifest_path = os.path.join(steamapps_path, appmanifest_file)
                try:
                    app_manifest = AppManifest(app_manifest_path)
                    if not getattr(app_manifest, "complete", True) or not app_manifest.app_state:
                        scan_complete = False
                        continue
                    installed_appids.append(app_manifest.steamid)
                    slug = self.install_from_steam(app_manifest)
                    if slug:
                        installed_slugs.append(slug)
                    stats["installed"] += 1
                except Exception as ex:
                    scan_complete = False
                    logger.error("Failed to process app manifest %s: %s", app_manifest_path, ex)

        if stats["paths"]:
            logger.debug("%s Steam games detected and installed", stats["installed"])
            logger.debug("Games found in: %s", ", ".join(stats["paths"]))
        else:
            logger.debug("No Steam folder found with games")

        # Discovery and scan are observations, not a filesystem transaction.
        # Reject any changed library configuration, directory identity or manifest
        # listing before inferring that a missing game was actually uninstalled.
        if can_reconcile():
            scan_complete = can_prune_missing_steam_games(steamapps_paths)

        db_games = get_games(filters={"runner": "steam"}) if can_reconcile() else []
        for db_game in db_games:
            steam_game = Game(db_game["id"])
            if steam_game.config is None:
                logger.warning("Steam game %s has no config", db_game["id"])
                continue
            try:
                appid = steam_game.config.game_level["game"]["appid"]
            except KeyError:
                logger.warning("Steam game %s has no AppID", db_game["id"])
                continue
            if appid not in installed_appids:
                if not can_reconcile():
                    break
                try:
                    steam_game.uninstall()
                    stats["removed"] += 1
                except Exception as ex:
                    logger.error("Failed to uninstall game %s: %s", appid, ex)

        logger.debug("%s Steam games removed", stats["removed"])

        db_appids = defaultdict(list)
        db_games = get_games(filters={"service": "steam"}) if can_reconcile() else []
        for db_game in db_games:
            db_appids[db_game["service_id"]].append(db_game)

        for appid, duplicates in db_appids.items():
            # Entries without a Steam ID have nothing in common, so they can't be duplicates
            if appid and len(duplicates) > 1:
                if not can_reconcile():
                    break
                try:
                    stats["deduped"] += self.remove_duplicates(appid, duplicates, can_reconcile)
                except Exception as ex:
                    logger.error("Failed to deduplicate Steam game %s: %s", appid, ex)

        sync_media(installed_slugs)
        logger.debug("%s Steam games deduplicated", stats["deduped"])
        if not scan_complete:
            logger.warning("Steam library scan incomplete; preserving existing installations and shortcuts")
            return ServiceReloadIncomplete(
                _(
                    "Some Steam libraries could not be fully scanned. Available games were imported, "
                    "but cleanup was skipped or stopped. Restore access to all Steam libraries and reload Steam."
                )
            )
        return None

    def is_unmodified_import(self, game: Game, db_game: DbGameDict) -> bool:
        """True if install_from_steam() added this entry and the user has not changed it since.
        Such an entry can be removed safely: the import would create the same one again."""
        # Entries from a Lutris installer have that installer's slug instead
        if db_game["installer_slug"] != "%s-%s" % (self.id, game.appid):
            return False

        # The import copies the name from Steam and leaves the other fields empty
        service_game = ServiceGameCollection.get_game(self.id, game.appid)
        if not service_game or game.name != service_game["name"]:
            return False
        if game.sortname or game.year or game.custom_images:
            return False

        # Shortcuts contain the ID of their entry, so they would stop working without it
        if xdgshortcuts.desktop_launcher_exists(game.slug, game.id):
            return False
        if xdgshortcuts.menu_launcher_exists(game.slug, game.id):
            return False

        # The import only sets the Steam ID; sections without options are not a change
        config = game.config.game_level if game.config else {}
        return {section: options for section, options in config.items() if options} == {"game": {"appid": game.appid}}

    def remove_duplicates(
        self, appid: str, db_games: list[DbGameDict], can_reconcile: Callable[[], bool] | None = None
    ) -> int:
        """Reduce the installed entries of a Steam game to one, and return the number of entries removed.

        Entries that the user changed are never removed, even if they were not played yet: they may be
        there on purpose, for instance to start the game with other options."""
        steam_games = []
        unmodified_imports = []
        # Oldest entry first
        for db_game in sorted(db_games, key=lambda game: int(game["id"])):
            steam_game = Game(db_game["id"])
            if steam_game.config is None:
                # Uninstalled entries have no config; install_from_steam() deals with those
                logger.warning("Steam game %s has no config for deduplication", db_game["id"])
                continue
            if steam_game.runner_name != self.runner:
                # Not a duplicate but another install, like the Windows version in Wine
                continue
            steam_games.append(steam_game)
            if self.is_unmodified_import(steam_game, db_game):
                unmodified_imports.append(steam_game)
        if len(steam_games) < 2:
            return 0

        # Prefer an entry the user changed, then a played one. False sorts before True, and min()
        # returns the first of several equal entries, which is the oldest.
        kept_game = min(steam_games, key=lambda game: (game in unmodified_imports, not game.playtime))

        removed = 0
        for steam_game in unmodified_imports:
            if steam_game is kept_game:
                continue
            if can_reconcile is not None and not can_reconcile():
                break
            # Merge first, so that nothing is lost if removing the entry fails.
            # Re-check after the merge, which can involve database and file I/O.
            merge_library_data(steam_game, kept_game)
            if can_reconcile is not None and not can_reconcile():
                break
            steam_games.remove(steam_game)
            if any(steam_game.game_config_id == game.game_config_id for game in steam_games):
                # A remaining entry uses the same config file, and uninstall() would delete it.
                # Only remove the entry from the database.
                delete_game(steam_game.id)
            else:
                # Unsafe to emit a signal from a worker thread!
                # Finish deleting even if the library changes now: uninstall()
                # has already removed the config and shortcuts, so aborting
                # here would leave an unusable row behind.
                steam_game.uninstall()
                steam_game.delete()
            removed += 1
        return removed

    def generate_installer(self, db_game):
        """Generate a basic Steam installer"""
        return {
            "name": db_game["name"],
            "version": self.name,
            "slug": slugify(db_game["name"]) + "-" + self.id,
            "game_slug": self.get_installed_slug(db_game),
            "runner": self.get_installed_runner_name(db_game),
            "appid": db_game["appid"],
            "script": {"game": {"appid": db_game["appid"]}},
        }

    def get_installed_runner_name(self, db_game):
        return self.runner

    def install(self, db_game):
        appid = db_game["appid"]
        db_games = get_games(filters={"service_id": appid, "installed": "1", "service": self.id})
        existing_game = self.match_existing_game(db_games, appid)
        if existing_game:
            logger.debug("Found steam game: %s", existing_game)
            game = Game(existing_game.id)
            game.save()
            return
        self.install_from_api(db_game, appid)
