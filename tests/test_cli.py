import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from braid import __version__, cli

ROOT = Path(__file__).resolve().parent.parent


def run(*args):
    return subprocess.run([sys.executable, "-m", "braid", *args], cwd=ROOT, capture_output=True, text=True)


class ProcessTest(unittest.TestCase):
    """The CLI as a process, through its real entry point."""

    def test_no_group_prints_help_and_fails(self):
        result = run()
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: braid", result.stdout)

    def test_unknown_group_is_refused(self):
        result = run("nope")
        self.assertEqual(result.returncode, 2)
        self.assertIn("usage: braid", result.stderr)

    def test_help_succeeds(self):
        result = run("--help")
        self.assertEqual(result.returncode, 0)
        self.assertIn("usage: braid", result.stdout)

    def test_version_prints_version_and_succeeds(self):
        result = run("--version")
        self.assertEqual(result.returncode, 0)
        self.assertEqual(result.stdout.strip(), f"braid {__version__}")


class JsonFlagTest(unittest.TestCase):
    """--json works wherever it is written: before the group and after the verb."""

    def test_both_spellings_on_two_groups(self):
        with tempfile.TemporaryDirectory() as home:
            env = {**os.environ, "A0LITE_HOME": home}
            for argv in (
                ("--json", "memory", "list"),
                ("memory", "list", "--json"),
                ("--json", "journal", "list"),
                ("journal", "list", "--json"),
            ):
                with self.subTest(argv=argv):
                    result = subprocess.run(
                        [sys.executable, "-m", "braid", *argv], cwd=ROOT, env=env, capture_output=True, text=True
                    )
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIsInstance(json.loads(result.stdout), dict)


class Fake:
    """A group module as `cli.py` expects one: add_arguments(sub) and run(args) -> int."""

    HELP = "a fake group"

    @staticmethod
    def add_arguments(sub):
        sub.add_argument("--number", type=int, default=0)

    @staticmethod
    def run(args):
        if args.number < 0:
            raise ValueError("negative")
        return args.number


class DispatchTest(unittest.TestCase):
    def main(self, argv):
        with mock.patch.object(cli, "GROUPS", ("fake",)), mock.patch.dict(sys.modules, {"braid.fake": Fake}):
            return cli.main(argv)

    def test_a_group_module_is_its_subcommand(self):
        self.assertEqual(self.main(["fake", "--number", "7"]), 7)

    def test_a_refusal_is_a_message_and_exit_1(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            code = self.main(["fake", "--number", "-1"])
        self.assertEqual(code, 1)
        self.assertEqual(stderr.getvalue().strip(), "braid fake: negative")
