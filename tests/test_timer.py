"""Contract tests for durable timers: the JSON store and every timer verb."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FIELDS = {"id", "createdAt", "dueAt", "seconds", "reason", "tag", "firedAt"}


def parse_stamp(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


class TimerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="braid-timer-")
        self.addCleanup(folder.cleanup)
        self.home = Path(folder.name)
        self.env = {**os.environ, "A0LITE_HOME": str(self.home)}

    def braid(self, *args, env=None, check=True):
        done = subprocess.run(
            [sys.executable, "-m", "braid", *args], cwd=ROOT, env=env or self.env, capture_output=True, text=True, timeout=60
        )
        if check:
            self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        return done

    def store(self) -> list[dict]:
        return json.loads((self.home / "braid" / "timers.json").read_text(encoding="utf-8"))["timers"]

    def store_path(self) -> Path:
        return self.home / "braid" / "timers.json"

    def test_set_round_trips_through_the_store(self):
        done = self.braid("timer", "set", "60", "check", "the", "log", "--tag", "bodyguard", "--json")
        entry = json.loads(done.stdout)
        self.assertEqual(set(entry), FIELDS)
        self.assertEqual(len(entry["id"]), 12)
        int(entry["id"], 16)
        self.assertEqual(entry["seconds"], 60)
        self.assertEqual(entry["reason"], "check the log")
        self.assertEqual(entry["tag"], "bodyguard")
        self.assertIsNone(entry["firedAt"])
        created, due = parse_stamp(entry["createdAt"]), parse_stamp(entry["dueAt"])
        self.assertEqual(created.utcoffset().total_seconds(), 0)
        self.assertAlmostEqual((due - created).total_seconds(), 60.0, delta=0.01)
        self.assertEqual(self.store(), [entry])

        listed = self.braid("timer", "list")
        self.assertIn(entry["id"], listed.stdout)
        self.assertIn("check the log", listed.stdout)
        self.assertIn("bodyguard", listed.stdout)

    def test_tag_is_optional(self):
        entry = json.loads(self.braid("timer", "set", "30", "plain", "--json").stdout)
        self.assertEqual(set(entry), FIELDS)
        self.assertIsNone(entry["tag"])

    def test_set_refuses_seconds_below_one_and_an_empty_reason(self):
        zero = self.braid("timer", "set", "0", "soon", check=False)
        self.assertEqual(zero.returncode, 1)
        self.assertIn("1 or more", zero.stderr)
        blank = self.braid("timer", "set", "5", "   ", check=False)
        self.assertEqual(blank.returncode, 1)
        self.assertIn("empty", blank.stderr)
        self.assertFalse(self.store_path().exists())

    def test_list_is_pending_newest_due_first_and_all_adds_fired(self):
        first = json.loads(self.braid("timer", "set", "60", "a", "--json").stdout)
        second = json.loads(self.braid("timer", "set", "30", "b", "--json").stdout)
        third = json.loads(self.braid("timer", "set", "10", "c", "--json").stdout)
        ordered = [first["id"], second["id"], third["id"]]  # due 60s, 30s, 10s from now: newest due first
        listed = json.loads(self.braid("timer", "list", "--json").stdout)
        self.assertEqual([entry["id"] for entry in listed["timers"]], ordered)

        self.braid("timer", "fire", second["id"])
        pending = json.loads(self.braid("timer", "list", "--json").stdout)
        self.assertEqual([entry["id"] for entry in pending["timers"]], [first["id"], third["id"]])
        everything = json.loads(self.braid("timer", "list", "--all", "--json").stdout)
        self.assertEqual([entry["id"] for entry in everything["timers"]], ordered)
        self.assertIsNotNone(everything["timers"][1]["firedAt"])

    def test_cancel_removes_a_pending_timer_and_refuses_fired_or_unknown(self):
        entry = json.loads(self.braid("timer", "set", "60", "x", "--json").stdout)
        done = self.braid("timer", "cancel", entry["id"], "--json")
        self.assertEqual(json.loads(done.stdout)["id"], entry["id"])
        self.assertEqual(self.store(), [])
        again = self.braid("timer", "cancel", entry["id"], check=False)
        self.assertEqual(again.returncode, 1)
        self.assertIn("no timer", again.stderr)
        unknown = self.braid("timer", "cancel", "000000000000", check=False)
        self.assertEqual(unknown.returncode, 1)
        self.assertIn("no timer", unknown.stderr)

        fired = json.loads(self.braid("timer", "set", "60", "y", "--json").stdout)
        self.braid("timer", "fire", fired["id"])
        refused = self.braid("timer", "cancel", fired["id"], check=False)
        self.assertEqual(refused.returncode, 1)
        self.assertIn("already fired", refused.stderr)

    def test_due_selects_only_past_unfired_timers_earliest_first_without_writing(self):
        timers = [
            {
                "id": "aaaaaaaaaaaa",
                "createdAt": "2020-01-01T00:00:00.000Z",
                "dueAt": "2020-01-01T00:00:02.000Z",
                "seconds": 2,
                "reason": "later past",
                "tag": None,
                "firedAt": None,
            },
            {
                "id": "bbbbbbbbbbbb",
                "createdAt": "2020-01-01T00:00:00.000Z",
                "dueAt": "2020-01-01T00:00:01.000Z",
                "seconds": 1,
                "reason": "earlier past",
                "tag": None,
                "firedAt": None,
            },
            {
                "id": "cccccccccccc",
                "createdAt": "2020-01-01T00:00:00.000Z",
                "dueAt": "2020-01-01T00:00:00.000Z",
                "seconds": 1,
                "reason": "fired",
                "tag": None,
                "firedAt": "2020-01-01T00:00:00.500Z",
            },
            {
                "id": "dddddddddddd",
                "createdAt": "2020-01-01T00:00:00.000Z",
                "dueAt": "2099-01-01T00:00:00.000Z",
                "seconds": 1,
                "reason": "future",
                "tag": None,
                "firedAt": None,
            },
        ]
        path = self.store_path()
        path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"timers": timers}, indent=2) + "\n", encoding="utf-8")
        before = path.read_text(encoding="utf-8")

        lines = self.braid("timer", "due")
        found = [json.loads(line) for line in lines.stdout.splitlines() if line.strip()]
        self.assertEqual([entry["id"] for entry in found], ["bbbbbbbbbbbb", "aaaaaaaaaaaa"])
        as_array = json.loads(self.braid("timer", "due", "--json").stdout)
        self.assertEqual([entry["id"] for entry in as_array], ["bbbbbbbbbbbb", "aaaaaaaaaaaa"])
        self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_fire_stamps_once_and_refuses_a_second_fire(self):
        entry = json.loads(self.braid("timer", "set", "60", "once", "--json").stdout)
        done = self.braid("timer", "fire", entry["id"], "--json")
        fired = json.loads(done.stdout)
        self.assertIsNotNone(fired["firedAt"])
        self.assertGreaterEqual(parse_stamp(fired["firedAt"]), parse_stamp(fired["createdAt"]))
        self.assertEqual(self.store()[0]["firedAt"], fired["firedAt"])

        again = self.braid("timer", "fire", entry["id"], check=False)
        self.assertEqual(again.returncode, 1)
        self.assertIn("already fired", again.stderr)
        self.assertEqual(self.store()[0]["firedAt"], fired["firedAt"])
        unknown = self.braid("timer", "fire", "ffffffffffff", check=False)
        self.assertEqual(unknown.returncode, 1)
        self.assertIn("no timer", unknown.stderr)

    def test_json_flag_works_before_and_after_the_group(self):
        self.braid("timer", "set", "60", "flag")
        for argv in (("--json", "timer", "list"), ("timer", "list", "--json")):
            with self.subTest(argv=argv):
                done = self.braid(*argv)
                self.assertIsInstance(json.loads(done.stdout), dict)
        self.assertIsInstance(json.loads(self.braid("--json", "timer", "due").stdout), list)

    def test_home_option_names_the_store(self):
        env = {k: v for k, v in self.env.items() if k != "A0LITE_HOME"}
        done = self.braid("--home", str(self.home), "timer", "set", "60", "here", "--json", env=env)
        self.assertEqual(json.loads(done.stdout)["reason"], "here")
        self.assertTrue(self.store_path().is_file())

    def test_a_broken_store_is_refused(self):
        path = self.store_path()
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        done = self.braid("timer", "list", check=False)
        self.assertEqual(done.returncode, 1)
        self.assertIn("Invalid timer store", done.stderr)

    def test_concurrent_sets_keep_every_timer(self):
        processes = [
            subprocess.Popen(
                [sys.executable, "-m", "braid", "timer", "set", "60", f"n{i}"],
                cwd=ROOT,
                env=self.env,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
            )
            for i in range(8)
        ]
        for process in processes:
            out, err = process.communicate(timeout=60)
            self.assertEqual(process.returncode, 0, err + out)
        store = self.store()
        self.assertEqual(len(store), 8)
        self.assertEqual(len({entry["id"] for entry in store}), 8)
        self.assertEqual(sorted(entry["reason"] for entry in store), [f"n{i}" for i in range(8)])


if __name__ == "__main__":
    unittest.main()
