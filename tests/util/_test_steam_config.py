import os
import tempfile
from unittest import TestCase
from unittest.mock import patch

from lutris.util.steam import config

LIBRARY_FOLDERS_VDF = """\
"libraryfolders"
{
\t"contentstatsid"\t\t"5678"
\t"0"
\t{
\t\t"path"\t\t"/home/user/.local/share/Steam"
\t\t"label"\t\t""
\t\t"contentid"\t\t"1234"
\t\t"totalsize"\t\t"0"
\t\t"apps"
\t\t{
\t\t\t"228980"\t\t"123456"
\t\t}
\t}
}
"""

# Steam is not required to write the "libraryfolders" key first.
LIBRARY_FOLDERS_VDF_WITH_TRAILING_KEY = """\
"somethingelse"
{
\t"foo"\t\t"bar"
}
"libraryfolders"
{
\t"0"
\t{
\t\t"path"\t\t"/home/user/.local/share/Steam"
\t}
}
"""


class TestReadLibraryFolders(TestCase):
    def _write_library_folders(self, steam_dir, content):
        config_dir = os.path.join(steam_dir, "config")
        os.makedirs(config_dir)
        with open(os.path.join(config_dir, "libraryfolders.vdf"), "w", encoding="utf-8") as vdf_file:
            vdf_file.write(content)

    def test_returns_none_without_a_steam_data_dir(self):
        self.assertIsNone(config.read_library_folders(None))

    def test_returns_none_without_a_libraryfolders_file(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            self.assertIsNone(config.read_library_folders(steam_dir))

    def test_returns_none_when_libraryfolders_is_missing(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            self._write_library_folders(steam_dir, '"somethingelse"\n{\n\t"foo"\t\t"bar"\n}\n')

            self.assertIsNone(config.read_library_folders(steam_dir))

    def test_returns_library_folders_and_drops_contentstatsid(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            self._write_library_folders(steam_dir, LIBRARY_FOLDERS_VDF)

            library_folders = config.read_library_folders(steam_dir)

        self.assertIn("0", library_folders)
        self.assertEqual(library_folders["0"]["path"], "/home/user/.local/share/Steam")
        self.assertNotIn("contentstatsid", library_folders)

    def test_finds_libraryfolders_when_it_is_not_the_first_key(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            self._write_library_folders(steam_dir, LIBRARY_FOLDERS_VDF_WITH_TRAILING_KEY)

            library_folders = config.read_library_folders(steam_dir)

        self.assertIn("0", library_folders)

    def test_returns_none_when_libraryfolders_is_not_a_dictionary(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            self._write_library_folders(steam_dir, '"libraryfolders"\t\t"4567"\n')

            self.assertIsNone(config.read_library_folders(steam_dir))

    def test_drops_contentstatsid_regardless_of_the_key_case(self):
        content = (
            '"LibraryFolders"\n'
            "{\n"
            '\t"contentstatsid"\t\t"5678"\n'
            '\t"0"\n'
            "\t{\n"
            '\t\t"path"\t\t"/home/user/.local/share/Steam"\n'
            "\t}\n"
            "}\n"
        )
        with tempfile.TemporaryDirectory() as steam_dir:
            self._write_library_folders(steam_dir, content)

            library_folders = config.read_library_folders(steam_dir)

        self.assertIn("0", library_folders)
        self.assertNotIn("contentstatsid", library_folders)


class TestGetSteamappsDirs(TestCase):
    def _get_steamapps_dirs(self, library_config):
        with (
            patch.object(config, "STEAM_DATA_DIRS", ()),
            patch.object(config, "get_steam_config", return_value={}),
            patch.object(config, "get_library_config", return_value=library_config),
            patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
        ):
            return list(config.get_steamapps_dirs())

    def test_ignores_library_entries_without_a_path(self):
        self.assertEqual(self._get_steamapps_dirs({"0": {"totalsize": "0"}}), [])

    def test_includes_mounted_library_entries(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps_dir = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps_dir)

            steamapps_dirs = self._get_steamapps_dirs({"0": {"path": steam_dir, "mounted": "1"}})

        self.assertEqual(steamapps_dirs, [steamapps_dir])

    def test_ignores_unmounted_library_entries(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            os.makedirs(os.path.join(steam_dir, "steamapps"))

            steamapps_dirs = self._get_steamapps_dirs({"0": {"path": steam_dir, "mounted": "0"}})

        self.assertEqual(steamapps_dirs, [])

    def test_ignores_library_entries_that_are_not_dicts(self):
        # Old-format libraryfolders.vdf mixes plain string values with library entries.
        self.assertEqual(self._get_steamapps_dirs({"TimeNextStatsReport": "1234", "1": "/media/games"}), [])


class TestSteamPruneSafety(TestCase):
    def test_only_complete_configured_libraries_can_prune(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            cases = [
                ({"0": {"path": steam_dir}}, {}, [steamapps], True),
                ({"0": steam_dir}, {}, [steamapps], True),
                ({"0": {"path": steam_dir, "mounted": "0"}}, {}, [steamapps], False),
                ({"0": {"path": steam_dir}, "1": {"path": "/not-mounted"}}, {}, [steamapps], False),
                ({"0": {"path": steam_dir}}, {"BaseInstallFolder_1": "/not-mounted"}, [steamapps], False),
                ({"0": {"path": steam_dir}}, {}, [], False),
                ({"0": {"path": None}}, {}, [steamapps], False),
                (None, {}, [steamapps], False),
            ]
            for library_config, legacy_config, paths, expected in cases:
                with (
                    self.subTest(library_config=library_config, legacy_config=legacy_config),
                    patch.object(config, "get_library_config", return_value=library_config),
                    patch.object(config, "get_steam_config", return_value=legacy_config),
                ):
                    self.assertEqual(config.can_prune_missing_steam_games(paths), expected)


class TestIncompleteSteamDiscovery(TestCase):
    def _write_configs(self, steam_dir, library):
        config_dir = os.path.join(steam_dir, "config")
        os.makedirs(config_dir)
        with open(os.path.join(config_dir, "libraryfolders.vdf"), "w", encoding="utf-8") as stream:
            stream.write(library)
        with open(os.path.join(config_dir, "config.vdf"), "w", encoding="utf-8") as stream:
            stream.write('"InstallConfigStore"\n{\n"Software"\n{\n"Valve"\n{\n"Steam"\n{\n}\n}\n}\n}\n')

    def test_truncated_libraries_are_not_trusted_for_removal(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            complete = '"libraryfolders"\n{\n"0"\n{\n"path" "%s"\n}\n}\n' % steam_dir
            self._write_configs(steam_dir, complete)
            config_filename = os.path.join(steam_dir, "config/libraryfolders.vdf")
            for truncated in (complete[:-2], complete[:-2] + '"1', complete[:-2] + '"1"\n{\n'):
                with self.subTest(truncated=truncated):
                    with open(config_filename, "w", encoding="utf-8") as stream:
                        stream.write(truncated)
                    with patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)):
                        self.assertIn(steamapps, config.get_steamapps_dirs())
                        self.assertFalse(config.can_prune_missing_steam_games([steamapps]))

    def test_missing_extra_path_preserves_available_library(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "get_steam_config", return_value={}),
                patch.object(config, "get_library_config", return_value={"0": {"path": steam_dir}}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": os.path.join(steam_dir, "missing")}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertIn(steamapps, paths)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_permission_error_in_legacy_config_preserves_library(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            with (
                patch.object(config, "STEAM_DATA_DIRS", ()),
                patch.object(config, "get_steam_config", side_effect=PermissionError("unreadable config")),
                patch.object(config, "get_library_config", return_value={"0": {"path": steam_dir}}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertIn(steamapps, paths)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_bind_alias_matches_same_identity(self):
        from types import SimpleNamespace

        with tempfile.TemporaryDirectory() as steam_dir:
            a = os.path.join(steam_dir, "a", "steamapps")
            b = os.path.join(steam_dir, "b", "steamapps")
            os.makedirs(a)
            os.makedirs(b)
            real_stat = os.stat

            def fake_stat(path, *args, **kwargs):
                original = real_stat(path, *args, **kwargs)
                if path == b:
                    alias = real_stat(a, *args, **kwargs)
                    return SimpleNamespace(st_mode=original.st_mode, st_dev=alias.st_dev, st_ino=alias.st_ino)
                return original

            with (
                patch.object(config, "get_library_config", return_value={"0": {"path": os.path.dirname(b)}}),
                patch.object(config, "get_steam_config", return_value={}),
                patch("os.stat", side_effect=fake_stat),
            ):
                self.assertTrue(config.can_prune_missing_steam_games([a]))

    def test_denied_library_config_preserves_legacy_import(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            extra_dir = os.path.join(steam_dir, "old-library")
            os.makedirs(os.path.join(extra_dir, "steamapps"))
            self._write_configs(steam_dir, '"libraryfolders"\n{\n}\n')
            legacy_filename = os.path.join(steam_dir, "config/config.vdf")
            with open(legacy_filename, "w", encoding="utf-8") as stream:
                stream.write(
                    '"InstallConfigStore"\n{\n"Software"\n{\n"Valve"\n{\n"Steam"\n{\n'
                    f'"BaseInstallFolder_1" "{extra_dir}"\n'
                    "}\n}\n}\n}\n"
                )
            real_open = open

            def denied_open(path, *args, **kwargs):
                if str(path).endswith("libraryfolders.vdf"):
                    raise PermissionError("test denial")
                return real_open(path, *args, **kwargs)

            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch("builtins.open", side_effect=denied_open),
            ):
                paths = config.get_steamapps_dirs()
                self.assertIn(steamapps, paths)
                self.assertIn(os.path.join(extra_dir, "steamapps"), paths)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_denied_extra_path_and_regular_file_do_not_abort_discovery(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            denied = os.path.join(steam_dir, "denied")
            os.makedirs(denied)
            regular = os.path.join(steam_dir, "file")
            with open(regular, "w", encoding="utf-8"):
                pass
            real_stat = os.stat

            def denied_stat(path, *args, **kwargs):
                if str(path) == denied:
                    raise PermissionError("test denial")
                return real_stat(path, *args, **kwargs)

            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "get_steam_config", return_value={}),
                patch.object(config, "get_library_config", return_value={"0": steam_dir}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": f":{denied}:{regular}:"}),
                patch("os.stat", side_effect=denied_stat),
            ):
                paths = config.get_steamapps_dirs()
                self.assertEqual(list(paths), [steamapps])
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_legacy_string_libraries_and_symlink_are_supported(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            alias = os.path.join(steam_dir, "alias")
            os.symlink(steam_dir, alias)
            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "get_library_config", return_value={"0": steam_dir, "1": alias}),
                patch.object(config, "get_steam_config", return_value={}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertEqual(list(paths), [steamapps])
                self.assertTrue(config.can_prune_missing_steam_games(paths))

    def test_replaced_directory_invalidates_snapshot(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "get_library_config", return_value={"0": steam_dir}),
                patch.object(config, "get_steam_config", return_value={}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertTrue(config.can_prune_missing_steam_games(paths))
                os.rename(steamapps, steamapps + "-old")
                os.makedirs(steamapps)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_identity_read_error_fails_closed(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "get_library_config", return_value={"0": steam_dir}),
                patch.object(config, "get_steam_config", return_value={}),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertTrue(config.can_prune_missing_steam_games(paths))
                with patch.object(config, "steam_directory_identity", side_effect=PermissionError("gone")):
                    self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_config_modified_while_opened_preserves_best_effort_paths(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            steamapps = os.path.join(steam_dir, "steamapps")
            os.makedirs(steamapps)
            complete = '"libraryfolders"\n{\n"0"\n{\n"path" "%s"\n}\n}\n' % steam_dir
            self._write_configs(steam_dir, complete)
            config_filename = os.path.join(steam_dir, "config/libraryfolders.vdf")
            real_parse = config.vdf_parse_with_status

            def replace_during_parse(stream):
                parsed = real_parse(stream)
                if str(stream.name) == config_filename:
                    replacement = config_filename + ".new"
                    with open(replacement, "w", encoding="utf-8") as output:
                        output.write(complete)
                    os.replace(replacement, config_filename)
                return parsed

            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.object(config, "vdf_parse_with_status", side_effect=replace_during_parse),
            ):
                paths = config.get_steamapps_dirs()
                self.assertIn(steamapps, paths)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_ambiguous_library_entry_is_not_scanned_but_other_roots_are(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            base = os.path.join(steam_dir, "steamapps")
            roots = [os.path.join(steam_dir, name) for name in ("ambiguous-a", "ambiguous-b", "good")]
            os.makedirs(base)
            for root in roots:
                os.makedirs(os.path.join(root, "steamapps"))
            first, second, good = roots
            self._write_configs(steam_dir, '"libraryfolders" {}')
            filename = os.path.join(steam_dir, "config/libraryfolders.vdf")
            cases = (
                f'"path" "{first}" "Path" "{second}"',
                f'"path" {{"nested" "{first}"}} "PATH" "{second}"',
                f'"path" "{second}" "mounted" {{"x" "0"}} "Mounted" "1"',
            )
            for collision in cases:
                with self.subTest(collision=collision):
                    text = (
                        f'"libraryfolders" {{"0" {{"path" "{steam_dir}"}} '
                        f'"1" {{{collision}}} "2" {{"PATH" "{good}"}}}}'
                    )
                    with open(filename, "w", encoding="utf-8") as stream:
                        stream.write(text)
                    with (
                        patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                        patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
                    ):
                        paths = config.get_steamapps_dirs()
                        self.assertEqual(list(paths), [base, os.path.join(good, "steamapps")])
                        self.assertFalse(paths.complete)
                        self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_ambiguous_root_key_is_not_selected_by_last_spelling(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            base = os.path.join(steam_dir, "steamapps")
            ambiguous = os.path.join(steam_dir, "ambiguous")
            os.makedirs(base)
            os.makedirs(os.path.join(ambiguous, "steamapps"))
            self._write_configs(
                steam_dir,
                f'"libraryfolders" {{}} "LibraryFolders" {{"0" {{"path" "{ambiguous}"}}}}',
            )
            with (
                patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
            ):
                paths = config.get_steamapps_dirs()
                self.assertEqual(list(paths), [base])
                self.assertFalse(paths.complete)
                self.assertFalse(config.can_prune_missing_steam_games(paths))

    def test_invalid_utf8_preserves_short_and_long_readable_prefixes(self):
        with tempfile.TemporaryDirectory() as steam_dir:
            base = os.path.join(steam_dir, "steamapps")
            good = os.path.join(steam_dir, "good")
            suffix = os.path.join(steam_dir, "after-corruption")
            for path in (base, os.path.join(good, "steamapps"), os.path.join(suffix, "steamapps")):
                os.makedirs(path)
            self._write_configs(steam_dir, '"libraryfolders" {}')
            filename = os.path.join(steam_dir, "config/libraryfolders.vdf")
            for padding in (0, 16384):
                with self.subTest(padding=padding):
                    prefix = f'"libraryfolders" {{"0" {{"path" "{good}"}} '.encode() + b'\n' * padding
                    after = f'"1" {{"path" "{suffix}"}}}}'.encode()
                    with open(filename, "wb") as stream:
                        stream.write(prefix + b'\xff' + after)
                    with (
                        patch.object(config, "STEAM_DATA_DIRS", (steam_dir,)),
                        patch.dict(os.environ, {"STEAM_EXTRA_COMPAT_TOOLS_PATHS": ""}),
                    ):
                        paths = config.get_steamapps_dirs()
                        self.assertEqual(list(paths), [base, os.path.join(good, "steamapps")])
                        self.assertFalse(paths.complete)
                        self.assertFalse(config.can_prune_missing_steam_games(paths))
