"""Installer entry points parse their arguments before any check or write."""
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
ENTRY_POINTS = ["install.sh", "scripts/install-release.sh", "scripts/verify-release.sh"]


def run(script, *args):
    with tempfile.TemporaryDirectory() as home:
        env = dict(os.environ, HOME=home, CODEX_HOME=f"{home}/.codex", CLAUDE_CONFIG_DIR=f"{home}/.claude")
        result = subprocess.run(["bash", str(ROOT / script), *args], env=env, capture_output=True, text=True, timeout=60)
        written = sorted(str(p.relative_to(home)) for p in Path(home).rglob("*"))
    return result, written


class InstallArgumentTests(unittest.TestCase):
    def test_help_prints_usage_and_writes_nothing(self):
        for script in ENTRY_POINTS:
            for flag in ("--help", "-h"):
                with self.subTest(script=script, flag=flag):
                    result, written = run(script, flag)
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("usage:", result.stdout)
                    self.assertEqual(written, [])

    def test_unexpected_arguments_are_refused_before_writes(self):
        cases = [("install.sh", "--bogus"), ("install.sh", "extra"), ("install.sh", "--verify", "extra"),
                 ("install.sh", "--verify", "--verify-runtime"),
                 ("scripts/install-release.sh", "a", "b"), ("scripts/install-release.sh", "a", "b", "c", "d"),
                 ("scripts/verify-release.sh", "a"), ("scripts/verify-release.sh", "a", "b", "c", "d")]
        for script, *args in cases:
            with self.subTest(script=script, args=args):
                result, written = run(script, *args)
                self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
                self.assertIn("usage:", result.stderr)
                self.assertEqual(written, [])

    def test_runs_remove_their_temporary_homes(self):
        created = []
        real = tempfile.TemporaryDirectory

        def recorded(*args, **kwargs):
            directory = real(*args, **kwargs)
            created.append(directory.name)
            return directory

        with mock.patch.object(tempfile, "TemporaryDirectory", recorded):
            self.test_help_prints_usage_and_writes_nothing()
            self.test_unexpected_arguments_are_refused_before_writes()
        self.assertTrue(created)
        self.assertEqual([path for path in created if os.path.exists(path)], [])


if __name__ == "__main__":
    unittest.main()
