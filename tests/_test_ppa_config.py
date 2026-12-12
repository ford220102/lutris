"""Exercise the PPA workflow preflight without publishing or using signing keys."""

import subprocess
from pathlib import Path
from unittest import TestCase

import yaml


class TestPpaPreflight(TestCase):
    @classmethod
    def setUpClass(cls):
        workflow_path = Path(__file__).resolve().parents[1] / ".github/workflows/publish-ppa.yml"
        workflow = yaml.load(workflow_path.read_text(encoding="utf-8"), Loader=yaml.BaseLoader)
        cls.steps = workflow["jobs"]["publish-ppa"]["steps"]
        cls.preflight = next(step for step in cls.steps if step["name"] == "Validate PPA configuration")

    def run_preflight(self, **overrides):
        env = {
            "PPA_URI": "ppa:example-owner/test-archive",
            "PPA_GPG_PRIVATE_KEY": "example-key-not-for-signing",
            "PPA_GPG_PASSPHRASE": "example-passphrase",
        }
        env.update(overrides)
        return subprocess.run(
            ["/bin/bash", "-e", "-o", "pipefail", "-c", self.preflight["run"]],
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )

    def test_preflight_runs_first(self):
        self.assertIs(self.steps[0], self.preflight)

    def test_accepts_configured_destination_and_signing_values(self):
        result = self.run_preflight()
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout + result.stderr, "")

    def test_rejects_missing_values_without_printing_signing_material(self):
        for name in ("PPA_URI", "PPA_GPG_PRIVATE_KEY", "PPA_GPG_PASSPHRASE"):
            with self.subTest(name=name):
                result = self.run_preflight(**{name: ""})
                self.assertEqual(result.returncode, 1)
                self.assertIn("::error::", result.stdout)
                self.assertNotIn("example-key-not-for-signing", result.stdout + result.stderr)
                self.assertNotIn("example-passphrase", result.stdout + result.stderr)

    def test_rejects_destination_without_archive(self):
        result = self.run_preflight(PPA_URI="ppa:example-owner")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ppa:owner/archive", result.stdout)
