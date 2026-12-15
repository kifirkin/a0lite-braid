"""The journal end to end: the CLI runs as a process against a temporary A0LITE_HOME."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Journal(unittest.TestCase):
    def setUp(self):
        self.home = tempfile.TemporaryDirectory()
        self.addCleanup(self.home.cleanup)

    def braid(self, *args, json_output=True, expect=0):
        command = [sys.executable, "-m", "braid", "journal", *args, *(["--json"] if json_output else [])]
        env = {**os.environ, "A0LITE_HOME": self.home.name}
        result = subprocess.run(command, cwd=ROOT, env=env, capture_output=True, text=True)
        self.assertEqual(result.returncode, expect, result.stderr)
        return result

    def added(self, *args):
        return json.loads(self.braid("add", *args).stdout)["entry"]

    def listed(self, *args):
        return json.loads(self.braid("list", *args).stdout)["entries"]

    @property
    def store(self):
        return Path(self.home.name) / "braid" / "journal"

    def write_day(self, day, *entries):
        file = self.store / f"{day}.jsonl"
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text("".join(json.dumps(entry) + "\n" for entry in entries), encoding="utf-8")
        return file

    def test_add_writes_todays_file_under_the_a0lite_home(self):
        entry = self.added("first entry")
        self.assertEqual(entry["text"], "first entry")
        self.assertEqual(entry["tags"], [])
        self.assertEqual(entry["cwd"], str(ROOT))
        self.assertEqual(len(entry["id"]), 12)
        self.assertRegex(entry["ts"], r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{3}[+-]\d{2}:\d{2}$")
        file = self.store / f"{entry['ts'][:10]}.jsonl"
        self.assertTrue(file.is_file())
        self.assertEqual(json.loads(file.read_text(encoding="utf-8").splitlines()[0]), entry)

    def test_without_a_verb_the_words_are_the_text(self):
        result = self.braid("just some words")
        self.assertEqual(json.loads(result.stdout)["entry"]["text"], "just some words")

    def test_ids_are_unique(self):
        first, second = self.added("one"), self.added("two")
        self.assertNotEqual(first["id"], second["id"])

    def test_tags_are_kept(self):
        entry = self.added("tagged", "--tag", "one", "--tag", "two")
        self.assertEqual(entry["tags"], ["one", "two"])

    def test_list_is_today_newest_first_and_limited(self):
        ids = [self.added(text)["id"] for text in ("one", "two", "three")]
        self.assertEqual([entry["id"] for entry in self.listed()], list(reversed(ids)))
        self.assertEqual([entry["id"] for entry in self.listed("--limit", "2")], list(reversed(ids))[:2])

    def test_list_reads_another_day(self):
        self.write_day("2001-01-01", {"id": "aaaaaaaaaaaa", "ts": "2001-01-01T10:00:00.000+00:00", "text": "old", "tags": []})
        self.added("today")
        self.assertEqual([entry["text"] for entry in self.listed("--date", "2001-01-01")], ["old"])
        self.assertEqual(len(self.listed()), 1)
        self.braid("list", "--date", "2001-13-01", expect=1)

    def test_search_is_case_insensitive_and_newest_first(self):
        self.added("Alpha one")
        self.added("beta two")
        self.added("ALPHA three")
        found = json.loads(self.braid("search", "alpha").stdout)["entries"]
        self.assertEqual([entry["text"] for entry in found], ["ALPHA three", "Alpha one"])

    def test_search_across_days(self):
        self.write_day("2001-01-01", {"id": "aaaaaaaaaaaa", "ts": "2001-01-01T10:00:00.000+00:00", "text": "needle", "tags": []})
        self.added("a needle today")
        self.assertEqual(len(json.loads(self.braid("search", "needle").stdout)["entries"]), 2)

    def test_empty_text_is_refused(self):
        for args in (("add",), (), ("search", "")):
            with self.subTest(args=args):
                result = self.braid(*args, expect=1)
                self.assertEqual(result.stdout, "")
                self.assertIn("empty", result.stderr)

    def test_show_by_id_and_unique_prefix(self):
        entry = self.added("shown")
        self.assertEqual(json.loads(self.braid("show", entry["id"]).stdout)["entry"], entry)
        self.assertEqual(json.loads(self.braid("show", entry["id"][:6]).stdout)["entry"], entry)

    def test_show_refuses_unknown_and_ambiguous_prefixes(self):
        self.braid("show", "zzzzzz", expect=1)
        self.write_day(
            "2001-01-01",
            {"id": "abcdef000001", "ts": "2001-01-01T10:00:00.000+00:00", "text": "one", "tags": []},
            {"id": "abcdef000002", "ts": "2001-01-01T11:00:00.000+00:00", "text": "two", "tags": []},
        )
        result = self.braid("show", "abcdef", expect=1)
        self.assertIn("abcdef000001", result.stderr)
        self.assertIn("abcdef000002", result.stderr)

    def test_a_line_without_ts_is_skipped(self):
        self.write_day("2001-01-01", {"id": "aaaaaaaaaaaa", "text": "no ts here"})
        self.added("today")
        self.assertEqual([entry["text"] for entry in self.listed()], ["today"])
        self.assertEqual(self.listed("--date", "2001-01-01"), [])
        self.assertEqual(json.loads(self.braid("search", "no ts").stdout)["entries"], [])

    def test_limit_zero_is_refused(self):
        self.added("one")
        self.assertIn("limit", self.braid("list", "--limit", "0", expect=1).stderr)
        self.assertIn("limit", self.braid("search", "one", "--limit", "0", expect=1).stderr)

    def test_json_before_the_group_is_not_reset(self):
        self.added("one")
        env = {**os.environ, "A0LITE_HOME": self.home.name}
        result = subprocess.run(
            [sys.executable, "-m", "braid", "--json", "journal", "list"], cwd=ROOT, env=env, capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)["entries"]), 1)

    def test_a0lite_home_works_without_core(self):
        """A copy of the package away from a0lite: A0LITE_HOME is enough, core need not import."""
        with tempfile.TemporaryDirectory() as folder:
            shutil.copytree(ROOT / "braid", Path(folder) / "braid", ignore=shutil.ignore_patterns("__pycache__"))
            home = Path(folder) / "home"
            env = {key: value for key, value in os.environ.items() if key not in ("PYTHONPATH", "A0LITE_HOME")}
            env["A0LITE_HOME"] = str(home)
            hidden = subprocess.run([sys.executable, "-c", "import core"], cwd=folder, env=env, capture_output=True)
            self.assertNotEqual(hidden.returncode, 0)  # the check is worth nothing unless core is really out of reach
            done = subprocess.run(
                [sys.executable, "-m", "braid", "journal", "add", "hello"], cwd=folder, env=env, capture_output=True, text=True
            )
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertEqual(len(list((home / "braid" / "journal").glob("*.jsonl"))), 1)

    def test_rm_removes_one_entry(self):
        first, second = self.added("one"), self.added("two")
        removed = json.loads(self.braid("rm", first["id"][:6]).stdout)["removed"]
        self.assertEqual(removed["id"], first["id"])
        self.assertEqual([entry["id"] for entry in self.listed()], [second["id"]])
        self.braid("show", first["id"], expect=1)
        self.braid("rm", first["id"], expect=1)

    def test_json_output_is_one_object_per_verb(self):
        entry = self.added("json")
        self.assertTrue(json.loads(self.braid("list").stdout)["ok"])
        self.assertEqual(json.loads(self.braid("search", "json").stdout)["query"], "json")
        self.assertTrue(json.loads(self.braid("show", entry["id"]).stdout)["ok"])
        self.assertTrue(json.loads(self.braid("rm", entry["id"]).stdout)["ok"])

    def test_text_output_is_one_line_per_entry(self):
        result = self.braid("add", "plain words", json_output=False)
        self.assertRegex(result.stdout, r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}  [0-9a-f]{8}  plain words\n$")

    def test_home_option_moves_the_store(self):
        with tempfile.TemporaryDirectory() as other:
            result = subprocess.run(
                [sys.executable, "-m", "braid", "--home", other, "journal", "add", "elsewhere", "--json"],
                cwd=ROOT,
                env=os.environ,
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(len(list((Path(other) / "braid" / "journal").glob("*.jsonl"))), 1)
            self.assertFalse(self.store.exists())


if __name__ == "__main__":
    unittest.main()
