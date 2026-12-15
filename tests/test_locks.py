"""The one lock over braid's state, proven with real processes.

Every command runs as its own process, as a shell would: a lock that only
serialized threads would pass a thread test and still lose entries between a
session and the workers it starts.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from braid.store import locked

ROOT = Path(__file__).resolve().parent.parent

HOLDER = """
import sys, time
from braid.store import locked
with locked(sys.argv[1]):
    print("held", flush=True)
    time.sleep(0.6)
"""


class Locks(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.env = {**os.environ, "A0LITE_HOME": str(self.home), "A0LITE_BIN": "true"}

    def braid(self, *argv: str) -> subprocess.CompletedProcess:
        """One CLI command as a process, in this test's home."""
        result = subprocess.run(
            [sys.executable, "-m", "braid", *argv], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=60
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        return result

    def together(self, commands: list[tuple[str, ...]]) -> list[str]:
        """Run every command at once, each its own process, and return their stdout."""
        processes = [
            subprocess.Popen(
                [sys.executable, "-m", "braid", *argv],
                cwd=ROOT,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for argv in commands
        ]
        outputs = []
        for process in processes:
            out, err = process.communicate(timeout=60)
            self.assertEqual(process.returncode, 0, err)
            outputs.append(out)
        return outputs

    def entries(self, folder: str) -> list[dict]:
        """Every JSONL entry under A0LITE_HOME/braid/<folder>, in file order."""
        files = sorted((self.home / "braid" / folder).glob("*.jsonl"))
        return [json.loads(line) for file in files for line in file.read_text(encoding="utf-8").splitlines() if line]

    def test_concurrent_memory_adds_keep_every_entry(self) -> None:
        self.together([("memory", "add", f"n{i}", "--type", "semantic") for i in range(8)])
        found = self.entries("memory")
        self.assertEqual(len(found), 8)
        self.assertEqual(len({entry["id"] for entry in found}), 8)
        self.assertEqual(sorted(entry["text"] for entry in found), [f"n{i}" for i in range(8)])

    def test_concurrent_journal_adds_keep_every_entry(self) -> None:
        self.together([("journal", "add", f"j{i}") for i in range(8)])
        found = self.entries("journal")
        self.assertEqual(len(found), 8)
        self.assertEqual(len({entry["id"] for entry in found}), 8)
        self.assertEqual(sorted(entry["text"] for entry in found), [f"j{i}" for i in range(8)])

    def test_concurrent_scratchpad_adds_keep_every_line(self) -> None:
        # the pad is read, changed and rewritten: without the lock, the last writer wins
        self.together([("scratchpad", "add", f"s{i}") for i in range(8)])
        pad = json.loads((self.home / "braid" / "scratchpad.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(pad["text"].splitlines()), [f"s{i}" for i in range(8)])

    def test_concurrent_worker_starts_keep_every_row(self) -> None:
        # the registry is read, changed and written back: without the lock, the last writer wins
        brief = self.home / "brief.md"
        brief.write_text("do it\n", encoding="utf-8")
        self.together(
            [("workers", "start", f"w{i}", "--brief", str(brief), "--cwd", str(self.home)) for i in range(1, 9)]
        )
        registry = json.loads((self.home / "braid" / "workers.json").read_text(encoding="utf-8"))
        self.assertEqual(sorted(registry), [f"w{i}" for i in range(1, 9)])

    def test_a_write_creates_the_lock_file_and_a_read_does_not(self) -> None:
        for argv in (("memory", "list"), ("journal", "list"), ("scratchpad", "get")):
            self.braid(*argv)
        self.assertFalse((self.home / "braid" / ".lock").exists())
        self.braid("memory", "add", "one")
        self.assertTrue((self.home / "braid" / ".lock").is_file())

    def test_a_second_process_waits_while_the_lock_is_held(self) -> None:
        holder = subprocess.Popen(
            [sys.executable, "-c", HOLDER, str(self.home)], cwd=ROOT, env=self.env, stdout=subprocess.PIPE, text=True
        )
        self.addCleanup(holder.wait, 60)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        holder.stdout.close()
        start = time.monotonic()
        with locked(self.home):
            waited = time.monotonic() - start
        self.assertGreaterEqual(waited, 0.4)
        self.assertLess(waited, 10)


if __name__ == "__main__":
    unittest.main()
