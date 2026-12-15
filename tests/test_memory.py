"""Contract tests for the memory CLI: the store, the four verbs and their refusals.

Every test runs the real entry point in a home of its own, as a shell would.
"""

import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from braid.cli import main


class MemoryTest(unittest.TestCase):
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

    def entries(self) -> list[dict]:
        """What the store holds, as the CLI wrote it."""
        return [json.loads(line) for line in self.store.read_text(encoding="utf-8").splitlines() if line]

    def texts(self, out: str) -> list[str]:
        """The text of each entry line the CLI printed."""
        return [line.split("  ")[2] for line in out.splitlines()]

    @property
    def store(self) -> Path:
        return self.home / "braid" / "memory" / "entries.jsonl"

    def test_add_keeps_an_entry(self) -> None:
        code, out, err = self.braid(
            "memory", "add", "the gate runs before the merge", "--tags", "Gates, merge", "--importance", "0.8", "--source", "w1221"
        )
        self.assertEqual((code, err), (0, ""))
        [entry] = self.entries()
        self.assertEqual(entry["text"], "the gate runs before the merge")
        self.assertEqual(entry["type"], "semantic")
        self.assertEqual(entry["tags"], ["gates", "merge"])
        self.assertEqual(entry["importance"], 0.8)
        self.assertEqual(entry["source"], "w1221")
        self.assertTrue(entry["id"])
        self.assertTrue(entry["created"])
        self.assertIn(entry["id"], out)

    def test_list_is_newest_first(self) -> None:
        self.braid("memory", "add", "first")
        self.braid("memory", "add", "second")
        code, out, _ = self.braid("memory", "list")
        self.assertEqual(code, 0)
        self.assertEqual(self.texts(out), ["second", "first"])

    def test_list_filters_by_type_and_limits(self) -> None:
        self.braid("memory", "add", "a fact")
        self.braid("memory", "add", "a case", "--type", "episodic")
        self.braid("memory", "add", "a rule", "--type", "heuristic")
        _, out, _ = self.braid("memory", "list", "--type", "episodic")
        self.assertEqual(self.texts(out), ["a case"])
        _, out, _ = self.braid("memory", "list", "--limit", "2")
        self.assertEqual(self.texts(out), ["a rule", "a case"])

    def test_search_ranks_more_hits_then_importance(self) -> None:
        self.braid("memory", "add", "gate alpha", "--importance", "0.9")
        self.braid("memory", "add", "gate merge", "--importance", "0.1")
        self.braid("memory", "add", "gate beta", "--importance", "0.2")
        self.braid("memory", "add", "unrelated")
        _, out, _ = self.braid("memory", "search", "gate merge")
        self.assertEqual(self.texts(out), ["gate merge", "gate alpha", "gate beta"])

    def test_search_is_substring_and_filters(self) -> None:
        self.braid("memory", "add", "alpha", "--type", "episodic", "--tags", "x")
        self.braid("memory", "add", "alpha", "--type", "semantic", "--tags", "y")
        _, out, _ = self.braid("memory", "search", "alph")
        self.assertEqual(len(out.splitlines()), 2)
        _, out, _ = self.braid("memory", "search", "alpha", "--type", "episodic")
        self.assertEqual(len(out.splitlines()), 1)
        _, out, _ = self.braid("memory", "search", "alpha", "--tag", "y")
        self.assertEqual(len(out.splitlines()), 1)

    def test_search_without_matches_is_empty_and_succeeds(self) -> None:
        self.braid("memory", "add", "something")
        self.assertEqual(self.braid("memory", "search", "nothing"), (0, "", ""))

    def test_empty_store_writes_nothing(self) -> None:
        self.assertEqual(self.braid("memory", "list"), (0, "", ""))
        self.assertEqual(self.braid("memory", "search", "x"), (0, "", ""))
        self.assertFalse(self.store.exists())

    def test_corrupt_lines_are_skipped(self) -> None:
        good = {"id": "abc12345", "text": "kept", "type": "semantic", "tags": [], "importance": 0.5, "created": ""}
        self.store.parent.mkdir(parents=True)
        self.store.write_text('{"id": "torn"\n' + json.dumps(good) + "\nnot json at all\n[]\n", encoding="utf-8")
        code, out, _ = self.braid("memory", "list")
        self.assertEqual(code, 0)
        self.assertEqual(self.texts(out), ["kept"])
        self.braid("memory", "forget", "abc12345")  # and the good entry is still usable
        self.assertEqual(self.entries(), [])

    def test_multiline_text_stays_one_entry(self) -> None:
        self.braid("memory", "add", "first line\nsecond line")
        [entry] = self.entries()
        self.assertEqual(entry["text"], "first line\nsecond line")
        _, out, _ = self.braid("memory", "list")
        self.assertEqual(len(out.splitlines()), 1)

    def test_forget_removes_one_entry(self) -> None:
        self.braid("memory", "add", "kept")
        self.braid("memory", "add", "dropped")
        dropped = self.entries()[1]["id"]
        code, out, _ = self.braid("memory", "forget", dropped)
        self.assertEqual(code, 0)
        self.assertIn(dropped, out)
        self.assertEqual([entry["text"] for entry in self.entries()], ["kept"])

    def test_forget_unknown_id_refuses(self) -> None:
        code, out, err = self.braid("memory", "forget", "deadbeef")
        self.assertEqual((code, out), (1, ""))
        self.assertIn("deadbeef", err)

    def test_forget_removes_one_of_two_rows_with_the_same_id(self) -> None:
        self.store.parent.mkdir(parents=True)
        row = {"id": "abcdefabcdef", "text": "one", "type": "semantic", "tags": [], "importance": 0.5, "created": ""}
        self.store.write_text(json.dumps(row) + "\n" + json.dumps({**row, "text": "two"}) + "\n", encoding="utf-8")
        code, out, err = self.braid("memory", "forget", "abcdef")
        self.assertEqual(code, 0, err)
        self.assertIn("abcdefabcdef", out)
        self.assertEqual([entry["text"] for entry in self.entries()], ["two"])

    def test_forget_refuses_an_ambiguous_prefix(self) -> None:
        self.store.parent.mkdir(parents=True)
        rows = [
            {"id": f"abcdef00000{i}", "text": text, "type": "semantic", "tags": [], "importance": 0.5, "created": ""}
            for i, text in ((1, "one"), (2, "two"))
        ]
        self.store.write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
        code, _, err = self.braid("memory", "forget", "abcdef")
        self.assertEqual(code, 1)
        self.assertIn("abcdef000001", err)
        self.assertIn("abcdef000002", err)
        self.assertEqual(len(self.entries()), 2)

    def test_ids_are_twelve_hex_characters(self) -> None:
        self.braid("memory", "add", "one")
        [entry] = self.entries()
        self.assertEqual(len(entry["id"]), 12)

    def test_add_draws_an_id_the_store_does_not_have(self) -> None:
        self.store.parent.mkdir(parents=True)
        taken = {"id": "deadbeefdead", "text": "old", "type": "semantic", "tags": [], "importance": 0.5, "created": ""}
        self.store.write_text(json.dumps(taken) + "\n", encoding="utf-8")
        with patch("braid.memory.secrets.token_hex", side_effect=["deadbeefdead", "cafebabecafe"]):
            code, _, err = self.braid("memory", "add", "new")
        self.assertEqual(code, 0, err)
        self.assertEqual([entry["id"] for entry in self.entries()], ["deadbeefdead", "cafebabecafe"])

    def test_a_bool_importance_is_not_an_entry(self) -> None:
        self.store.parent.mkdir(parents=True)
        good = {"id": "abc12345", "text": "kept", "type": "semantic", "tags": [], "importance": 0.5, "created": ""}
        wrong = {**good, "id": "bool0001", "text": "dropped", "importance": True}
        self.store.write_text(json.dumps(wrong) + "\n" + json.dumps(good) + "\n", encoding="utf-8")
        code, out, _ = self.braid("memory", "list")
        self.assertEqual(code, 0)
        self.assertEqual(self.texts(out), ["kept"])

    def test_limit_zero_is_refused(self) -> None:
        self.braid("memory", "add", "one")
        code, _, err = self.braid("memory", "list", "--limit", "0")
        self.assertEqual(code, 1)
        self.assertIn("limit", err)

    def test_json_flag_after_the_verb(self) -> None:
        self.braid("memory", "add", "alpha")
        code, out, err = self.braid("memory", "list", "--json")
        self.assertEqual(code, 0, err)
        self.assertEqual(json.loads(out)["entries"][0]["text"], "alpha")

    def test_home_expands_a_tilde(self) -> None:
        with patch.dict(os.environ, {"HOME": str(self.home)}):
            code, _, err = self.braid("--home", "~/x", "memory", "add", "tilde", home=False)
        self.assertEqual(code, 0, err)
        self.assertTrue((self.home / "x" / "braid" / "memory" / "entries.jsonl").is_file())

    def test_add_refuses_an_unknown_type(self) -> None:
        code, _, err = self.braid("memory", "add", "x", "--type", "dream")
        self.assertEqual(code, 1)
        self.assertIn("dream", err)
        self.assertFalse(self.store.exists())

    def test_add_refuses_importance_out_of_range(self) -> None:
        code, _, err = self.braid("memory", "add", "x", "--importance", "1.5")
        self.assertEqual(code, 1)
        self.assertIn("importance", err)

    def test_add_refuses_empty_text(self) -> None:
        code, _, err = self.braid("memory", "add", "   ")
        self.assertEqual(code, 1)
        self.assertIn("empty", err)

    def test_json_output_parses(self) -> None:
        _, out, _ = self.braid("--json", "memory", "add", "alpha", "--tags", "x")
        added = json.loads(out)
        self.assertEqual(added["tags"], ["x"])
        _, out, _ = self.braid("--json", "memory", "list")
        self.assertEqual(json.loads(out)["entries"][0]["id"], added["id"])
        _, out, _ = self.braid("--json", "memory", "search", "alpha")
        self.assertEqual(json.loads(out)["entries"][0]["id"], added["id"])
        _, out, _ = self.braid("--json", "memory", "forget", added["id"])
        self.assertEqual(json.loads(out), {"id": added["id"], "forgotten": True})
        _, out, _ = self.braid("--json", "memory", "list")
        self.assertEqual(json.loads(out), {"entries": []})

    def test_home_comes_from_the_environment_without_the_flag(self) -> None:
        with patch.dict(os.environ, {"A0LITE_HOME": str(self.home)}):
            code, _, _ = self.braid("memory", "add", "through the variable", home=False)
        self.assertEqual(code, 0)
        self.assertTrue(self.store.is_file())

    def test_home_flag_wins_over_the_environment(self) -> None:
        other = self.home / "other"
        with patch.dict(os.environ, {"A0LITE_HOME": str(other)}):
            self.braid("memory", "add", "the flag wins")
        self.assertTrue(self.store.is_file())
        self.assertFalse((other / "braid" / "memory" / "entries.jsonl").exists())


if __name__ == "__main__":
    unittest.main()
