"""Regression tests for Steam AppManifest StateFlags bit mapping.

Steam's EAppState leaves bits 13-15 unused, so APP_STATE_FLAGS[index + 1]
must stay aligned with bit index. Previously bits after Backup Running
(1 << 12) were shifted by three, naming e.g. Reconfiguring as Preallocating
and raising IndexError for Staging, Committing and Update Stopping.
"""

import os
import tempfile
from textwrap import dedent
from unittest import TestCase

from lutris.util.steam.appmanifest import AppManifest, APP_STATE_FLAGS

APPMANIFEST = dedent(
    """\
    "AppState"
    {
        "appid"       "12345"
        "name"        "Test Game"
        "StateFlags"  "%s"
    }
    """
)


def make_manifest(state_flags):
    directory = tempfile.mkdtemp()
    path = os.path.join(directory, "appmanifest_12345.acf")
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(APPMANIFEST % state_flags)
    return AppManifest(path)


class TestAppManifestStateFlags(TestCase):
    def test_flags_up_to_apprunning_unchanged(self):
        # bit 0 = Uninstalled, bit 2 = Fully Installed, bit 7 = Files Corrupt
        manifest = make_manifest(1 << 0 | 1 << 2 | 1 << 7)
        self.assertEqual(
            manifest.states,
            ["Uninstalled", "Fully Installed", "Files Corrupt"],
        )

    def test_fully_installed_validating_downloading(self):
        # bit 2 = Fully Installed, bit 17 = Validating, bit 20 = Downloading
        manifest = make_manifest(1 << 2 | 1 << 17 | 1 << 20)
        self.assertEqual(
            manifest.states,
            ["Fully Installed", "Validating", "Downloading"],
        )

    def test_staging_committing_update_stopping_no_indexerror(self):
        # bits 21, 22, 23 previously raised IndexError
        manifest = make_manifest(1 << 21 | 1 << 22 | 1 << 23)
        self.assertEqual(
            manifest.states,
            ["Staging", "Committing", "Update Stopping"],
        )

    def test_is_installed_with_staging_committing_update_stopping(self):
        manifest = make_manifest(1 << 2 | 1 << 21 | 1 << 22 | 1 << 23)
        self.assertTrue(manifest.is_installed())

    def test_unused_bits_13_to_15_are_ignored(self):
        manifest = make_manifest(1 << 13 | 1 << 14 | 1 << 15)
        self.assertEqual(manifest.states, [])

    def test_unknown_bit_is_ignored(self):
        manifest = make_manifest(1 << 30)
        self.assertEqual(manifest.states, [])

    def test_appstateflags_index_still_works(self):
        # APP_STATE_FLAGS.index(...) must keep working for existing tests
        index = APP_STATE_FLAGS.index("Fully Installed")
        self.assertEqual(index, 3)


if __name__ == "__main__":
    import unittest

    unittest.main()
