"""The CLI from a directory that is not the repository, and the identity section that names it."""

import json
import os
import shlex
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path

from tests.test_plugin import load_identity

ROOT = Path(__file__).resolve().parent.parent
LAUNCHER = ROOT / "bin" / "braid.py"


def run(args, cwd, home):
    """The launcher as an agent would run it: another directory, a home of its own, and no PYTHONPATH."""
    env = dict(os.environ, A0LITE_HOME=str(home))
    env.pop("PYTHONPATH", None)
    return subprocess.run([sys.executable, str(LAUNCHER), *args], cwd=cwd, env=env, capture_output=True, text=True)


class AnywhereTest(unittest.TestCase):
    def test_the_cli_runs_from_another_directory(self):
        with tempfile.TemporaryDirectory() as cwd, tempfile.TemporaryDirectory() as home:
            result = run(["memory", "add", "from anywhere"], cwd, Path(home))
            self.assertEqual(result.returncode, 0, result.stderr)
            store = Path(home) / "braid" / "memory" / "entries.jsonl"
            self.assertTrue(store.is_file(), result.stdout)
            entry = json.loads(store.read_text(encoding="utf-8").splitlines()[0])
            self.assertEqual(entry["text"], "from anywhere")


class IdentityCommandTest(unittest.TestCase):
    def test_the_section_names_the_absolute_launcher(self):
        registered, _ = load_identity("{braid} --help")
        call = types.SimpleNamespace(result={})
        registered[0][1](call)
        self.assertEqual(call.result["braid"], f"{shlex.join([sys.executable, str(LAUNCHER)])} --help")


if __name__ == "__main__":
    unittest.main()
