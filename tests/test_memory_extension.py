"""Contract tests for the memory prompt section.

The extension is imported against a stand-in for a0lite's core, as tests/test_scratchpad.py does,
with the store in a temporary home: what the section keeps, in what order, and how much.
"""

import importlib.util
import json
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"


def entry(id: str, text: str, kind: str = "heuristic", importance: float = 0.5, created: str = "") -> dict:
    """One store line, shaped as `braid memory add` writes it."""
    return {"id": id, "text": text, "type": kind, "tags": [], "importance": importance, "source": "", "created": created}


class MemoryExtensionTest(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)

    def load(self) -> list:
        """Import the plugin's memory extension against a stand-in for a0lite's core.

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
            spec = importlib.util.spec_from_file_location("braid_memory", PLUGIN / "extensions" / "memory.py")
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

    @property
    def store(self) -> Path:
        return self.home / "braid" / "memory" / "entries.jsonl"

    def write_store(self, *lines) -> None:
        """The store: entries are JSON lines, strings are written as they are (a torn line)."""
        self.store.parent.mkdir(parents=True, exist_ok=True)
        text = "".join((line if isinstance(line, str) else json.dumps(line)) + "\n" for line in lines)
        self.store.write_text(text, encoding="utf-8")

    def test_registers_the_memory_section(self) -> None:
        self.assertEqual([target for target, _ in self.load()], ["extensions.agent.sections"])

    def test_nothing_to_say_adds_no_key(self) -> None:
        registered = self.load()
        self.assertEqual(self.section(registered), {"cwd": "kept"})  # no store
        self.write_store(entry("a", "a fact", kind="semantic"))  # no heuristic
        self.assertEqual(self.section(registered), {"cwd": "kept"})

    def test_order_is_importance_then_newest(self) -> None:
        self.write_store(
            entry("a", "low old", importance=0.2, created="2026-01-01T00:00:00Z"),
            entry("b", "low new", importance=0.2, created="2026-02-01T00:00:00Z"),
            entry("c", "high old", importance=0.9, created="2026-01-01T00:00:00Z"),
            entry("d", "high new", importance=0.9, created="2026-02-01T00:00:00Z"),
            entry("e", "a fact", kind="semantic", importance=1.0, created="2026-03-01T00:00:00Z"),
        )
        self.assertEqual(
            self.section(self.load())["memory"],
            "- high new\n- high old\n- low new\n- low old",
        )

    def test_at_most_five(self) -> None:
        self.write_store(*[entry(f"h{i}", f"rule {i}", importance=i / 10) for i in range(7)])
        text = self.section(self.load())["memory"]
        self.assertEqual(text.splitlines(), ["- rule 6", "- rule 5", "- rule 4", "- rule 3", "- rule 2"])

    def test_at_most_1200_characters(self) -> None:
        self.write_store(*[entry(f"h{i}", f"{i}" + "x" * 500, importance=0.9 - i / 10) for i in range(5)])
        text = self.section(self.load())["memory"]
        self.assertLessEqual(len(text), 1200)
        self.assertTrue(text.startswith("- 0"))
        self.assertNotIn("- 2", text)  # two entries fit, the third did not

    def test_one_entry_longer_than_the_section_is_cut(self) -> None:
        self.write_store(entry("h", "x" * 5000))
        text = self.section(self.load())["memory"]
        self.assertEqual(len(text), 1200)
        self.assertTrue(text.startswith("- xxx"))

    def test_a_multiline_text_is_one_line(self) -> None:
        self.write_store(entry("h", "first line\nsecond line"))
        self.assertEqual(self.section(self.load())["memory"], "- first line second line")

    def test_a_corrupt_line_costs_one_entry(self) -> None:
        self.write_store(
            '{"id": "torn"',
            entry("good", "kept"),
            "not json at all",
            "[]",
            entry("bad importance", "dropped", importance="high"),
        )
        self.assertEqual(self.section(self.load())["memory"], "- kept")

    def test_a_bool_importance_is_not_an_entry(self) -> None:
        self.write_store(entry("bool", "dropped", importance=True), entry("good", "kept"))
        self.assertEqual(self.section(self.load())["memory"], "- kept")

    def test_an_unreadable_store_is_no_section(self) -> None:
        self.store.parent.mkdir(parents=True)
        self.store.mkdir()  # a directory where the file should be: reading it is an OSError
        self.assertEqual(self.section(self.load()), {"cwd": "kept"})


if __name__ == "__main__":
    unittest.main()
