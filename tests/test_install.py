"""The installer: the plugin's place in a0lite's global config root, and what it refuses to replace."""

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = (ROOT / ".a0lite" / "plugins" / "braid" / "braid").resolve()
SCRIPT = ROOT / "scripts" / "install.py"


def run(home):
    env = dict(os.environ, A0LITE_HOME=str(home))
    return subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)


class InstallTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="a0lite-install-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = Path(folder)

    def link(self):
        return self.home / "config" / ".a0lite" / "plugins" / "braid" / "braid"

    def test_links_the_plugin_into_the_global_config_root(self):
        result = run(self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue(self.link().is_symlink(), result.stdout)
        self.assertEqual(self.link().resolve(), PLUGIN)
        self.assertTrue((self.link() / "plugin.json").is_file())

    def test_a_second_run_changes_nothing(self):
        self.assertEqual(run(self.home).returncode, 0)
        second = run(self.home)
        self.assertEqual(second.returncode, 0, second.stderr)
        self.assertIn("already installed", second.stdout)
        self.assertEqual(self.link().resolve(), PLUGIN)

    def test_refuses_a_folder_it_did_not_make(self):
        self.link().mkdir(parents=True)
        kept = self.link() / "kept.txt"
        kept.write_text("kept", encoding="utf-8")
        result = run(self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused", result.stderr)
        self.assertFalse(self.link().is_symlink())
        self.assertEqual(kept.read_text(encoding="utf-8"), "kept")

    def test_refuses_a_link_to_another_folder(self):
        elsewhere = self.home / "elsewhere"
        elsewhere.mkdir()
        self.link().parent.mkdir(parents=True)
        self.link().symlink_to(elsewhere)
        result = run(self.home)
        self.assertEqual(result.returncode, 1)
        self.assertIn("refused", result.stderr)
        self.assertEqual(self.link().resolve(), elsewhere.resolve())

    def test_home_expands_a_tilde(self):
        env = dict(os.environ, A0LITE_HOME="~/x", HOME=str(self.home))
        result = subprocess.run([sys.executable, str(SCRIPT)], env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertTrue((self.home / "x" / "config" / ".a0lite" / "plugins" / "braid" / "braid").is_symlink())


if __name__ == "__main__":
    unittest.main()
