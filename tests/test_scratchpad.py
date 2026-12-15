"""Contract tests for the scratchpad: the pad file, the three verbs and the prompt section.

The CLI runs in a home of its own, as a shell would; the extension is imported
against a stand-in for a0lite's core, as tests/test_plugin.py does for identity.
"""

import importlib.util
import io
import json
import os
import sys
import tempfile
import types
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from braid.cli import main

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"


class ScratchpadTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        environment = patch.dict(os.environ)
        environment.start()
        self.addCleanup(environment.stop)
        os.environ.pop("A0LITE_HOME", None)  # --home is the only source unless a test says otherwise

    def braid(self, *argv: str, home: bool = True) -> tuple[int, str, str]:
        """The exit code, stdout and stderr of one `braid` command."""
        out, err = io.StringIO(), io.StringIO()
        prefix = ["--home", str(self.home)] if home else []
        with redirect_stdout(out), redirect_stderr(err):
            code = main([*prefix, *argv])
        return code, out.getvalue(), err.getvalue()

    @property
    def store(self) -> Path:
        return self.home / "braid" / "scratchpad.json"

    def pad(self) -> dict:
        """What the pad file holds, as the CLI wrote it."""
        return json.loads(self.store.read_text(encoding="utf-8"))

    def test_get_of_an_empty_pad_prints_nothing_and_writes_nothing(self) -> None:
        self.assertEqual(self.braid("scratchpad", "get"), (0, "", ""))
        self.assertFalse(self.store.exists())

    def test_add_keeps_a_line(self) -> None:
        code, out, err = self.braid("scratchpad", "add", "root cause: the lock is taken twice")
        self.assertEqual((code, err), (0, ""))
        self.assertEqual(out, "root cause: the lock is taken twice\n")
        self.assertEqual(self.pad()["text"], "root cause: the lock is taken twice")
        self.assertTrue(self.pad()["updated"])

    def test_add_appends_lines_in_order(self) -> None:
        self.braid("scratchpad", "add", "first")
        self.braid("scratchpad", "add", "second")
        self.assertEqual(self.pad()["text"], "first\nsecond")
        _, out, _ = self.braid("scratchpad", "get")
        self.assertEqual(out, "first\nsecond\n")

    def test_set_replaces_the_pad(self) -> None:
        self.braid("scratchpad", "add", "old line")
        code, out, _ = self.braid("scratchpad", "set", "new plan")
        self.assertEqual(code, 0)
        self.assertEqual(out, "new plan\n")
        self.assertEqual(self.pad()["text"], "new plan")

    def test_set_without_words_clears_the_pad(self) -> None:
        self.braid("scratchpad", "add", "something")
        self.assertEqual(self.braid("scratchpad", "set"), (0, "", ""))
        self.assertEqual(self.pad()["text"], "")
        self.assertEqual(self.braid("scratchpad", "get"), (0, "", ""))

    def test_add_without_words_refuses(self) -> None:
        code, out, err = self.braid("scratchpad", "add")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("empty", err)
        self.assertFalse(self.store.exists())

    def test_multiline_text_stays_one_pad(self) -> None:
        self.braid("scratchpad", "set", "first line\nsecond line")
        self.assertEqual(self.pad()["text"], "first line\nsecond line")

    def test_corrupt_pad_is_refused_and_left_alone(self) -> None:
        self.store.parent.mkdir(parents=True)
        self.store.write_text("not a pad\n", encoding="utf-8")
        for argv in (("get",), ("add", "more")):
            with self.subTest(argv=argv):
                code, out, err = self.braid("scratchpad", *argv)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(str(self.store), err)
                self.assertEqual(self.store.read_text(encoding="utf-8"), "not a pad\n")

    def test_a_directory_at_the_pad_is_refused(self) -> None:
        self.store.mkdir(parents=True)
        for argv in (("get",), ("add", "more"), ("set", "new")):
            with self.subTest(argv=argv):
                code, out, err = self.braid("scratchpad", *argv)
                self.assertEqual((code, out), (1, ""))
                self.assertIn(str(self.store), err)

    def test_json_output_parses(self) -> None:
        _, out, _ = self.braid("--json", "scratchpad", "add", "alpha")
        added = json.loads(out)
        self.assertEqual((added["ok"], added["text"]), (True, "alpha"))
        _, out, _ = self.braid("--json", "scratchpad", "get")
        self.assertEqual(json.loads(out)["text"], "alpha")
        _, out, _ = self.braid("--json", "scratchpad", "set", "beta")
        self.assertEqual(json.loads(out)["text"], "beta")

    def test_home_comes_from_the_environment_without_the_flag(self) -> None:
        with patch.dict(os.environ, {"A0LITE_HOME": str(self.home)}):
            code, _, _ = self.braid("scratchpad", "add", "through the variable", home=False)
        self.assertEqual(code, 0)
        self.assertTrue(self.store.is_file())

    def test_home_flag_wins_over_the_environment(self) -> None:
        other = self.home / "other"
        with patch.dict(os.environ, {"A0LITE_HOME": str(other)}):
            self.braid("scratchpad", "add", "the flag wins")
        self.assertTrue(self.store.is_file())
        self.assertFalse((other / "braid" / "scratchpad.json").exists())


class ExtensionTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def load(self) -> list:
        """Import the plugin's scratchpad extension against a stand-in for a0lite's core.

        Returns what it registered as (target, extension) pairs; paths.HOME is the test's home.
        """
        registered = []

        def after(target):
            def register(extension):
                registered.append((target, extension))
                return extension

            return register

        core = types.ModuleType("core")
        extensions = types.ModuleType("core.extensions")
        extensions.after = after
        extensions.Call = object
        paths = types.ModuleType("core.paths")
        paths.HOME = self.home
        core.extensions = extensions
        core.paths = paths

        names = ("core", "core.extensions", "core.paths")
        saved = {name: sys.modules.get(name) for name in names}
        sys.modules.update({"core": core, "core.extensions": extensions, "core.paths": paths})
        try:
            spec = importlib.util.spec_from_file_location("braid_scratchpad", PLUGIN / "extensions" / "scratchpad.py")
            module = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(module)
        finally:
            for name, previous in saved.items():
                if previous is None:
                    sys.modules.pop(name, None)
                else:
                    sys.modules[name] = previous
        return registered

    def section(self, registered) -> dict:
        """The sections result after the extension ran on a result that already has one."""
        call = types.SimpleNamespace(result={"cwd": "kept"})
        for _, extension in registered:
            extension(call)
        return call.result

    def write_pad(self, text: str) -> None:
        store = self.home / "braid" / "scratchpad.json"
        store.parent.mkdir(parents=True, exist_ok=True)
        store.write_text(json.dumps({"text": text, "updated": ""}), encoding="utf-8")

    def test_registers_the_scratchpad_section(self) -> None:
        self.assertEqual([target for target, _ in self.load()], ["extensions.agent.sections"])

    def test_no_section_for_a_missing_or_empty_pad(self) -> None:
        registered = self.load()
        self.assertEqual(self.section(registered), {"cwd": "kept"})
        self.write_pad("   ")
        self.assertEqual(self.section(registered), {"cwd": "kept"})

    def test_the_pad_is_the_section(self) -> None:
        self.write_pad("goal: ship\n- done: tests")
        self.assertEqual(self.section(self.load()), {"cwd": "kept", "scratchpad": "goal: ship\n- done: tests"})

    def test_a_long_pad_keeps_the_newest(self) -> None:
        self.write_pad("oldest\n" + "x" * 100_000 + "\nnewest")
        text = self.section(self.load())["scratchpad"]
        self.assertTrue(text.endswith("newest"))
        self.assertNotIn("oldest", text)
        self.assertIn("characters dropped", text)

    def test_a_corrupt_pad_is_no_section(self) -> None:
        store = self.home / "braid" / "scratchpad.json"
        store.parent.mkdir(parents=True)
        store.write_text("{torn", encoding="utf-8")
        self.assertEqual(self.section(self.load()), {"cwd": "kept"})

    def test_a_directory_at_the_pad_is_no_section(self) -> None:
        store = self.home / "braid" / "scratchpad.json"
        store.mkdir(parents=True)
        self.assertEqual(self.section(self.load()), {"cwd": "kept"})


if __name__ == "__main__":
    unittest.main()
