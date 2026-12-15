"""Contract tests for the worker registry and the a0lite launch of a worker.

The CLI runs as the command does, in a process of its own, so a worker is a real detached child:
it outlives the command that started it and is reaped by init, as in a session.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

from braid import launch, workers

ROOT = Path(__file__).resolve().parent.parent
FIELDS = {"id", "pid", "pidStarted", "cwd", "branch", "brief", "output", "startedAt", "status", "closedAt"}

# What A0LITE_BIN is in the tests: a stand-in that records how it was called and then stays up.
FAKE = """#!/bin/sh
{
  printf 'worker=%s\\n' "$BRAID_WORKER"
  printf 'brief=%s\\n' "$BRAID_WORKER_BRIEF"
  printf 'session=%s\\n' "$A0LITE_SESSION"
  printf 'arg=%s\\n' "$@"
  printf 'cwd=%s\\n' "$(pwd)"
} > "$FAKE_RECORD"
sleep "${FAKE_SLEEP:-5}"
"""


class WorkerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.mkdtemp(prefix="braid-workers-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.tmp = Path(folder)
        self.home = self.tmp / "home"
        self.project = self.tmp / "project"
        self.home.mkdir()
        self.project.mkdir()
        self.brief = self.tmp / "brief.md"
        self.brief.write_text("# Brief\nDo the thing.\n", encoding="utf-8")
        self.record = self.tmp / "record.txt"
        self.binary = self.tmp / "fake-a0lite"
        self.binary.write_text(FAKE, encoding="utf-8")
        self.binary.chmod(0o755)
        self.env = os.environ | {
            "A0LITE_HOME": str(self.home),
            "A0LITE_BIN": str(self.binary),
            "A0LITE_SESSION": "the-session-that-started-it",
            "FAKE_RECORD": str(self.record),
            "FAKE_SLEEP": "5",
        }

    def tearDown(self):
        """End workers a test left running, as a session would."""
        path = self.home / "braid" / "workers.json"
        try:
            workers = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        for id, worker in workers.items():
            if not worker.get("closedAt"):
                self.braid("workers", "close", id)

    def braid(self, *args, env=None):
        return subprocess.run([sys.executable, "-m", "braid", *args], cwd=ROOT, env=env or self.env, capture_output=True, text=True, timeout=60)

    def start(self, *args):
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project), *args)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done

    def registry(self) -> dict:
        return json.loads((self.home / "braid" / "workers.json").read_text(encoding="utf-8"))

    def wait_for(self, check, timeout=10.0):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if result := check():
                return result
            time.sleep(0.05)
        self.fail("the worker did not get there in time")

    def test_start_records_a_worker(self):
        self.start("--branch", "feature")
        entry = self.registry()["w1"]
        self.assertEqual(set(entry), FIELDS)
        self.assertGreater(entry["pid"], 0)
        self.assertEqual(entry["cwd"], str(self.project.resolve()))
        self.assertEqual(entry["brief"], str(self.brief.resolve()))
        self.assertEqual(entry["branch"], "feature")
        self.assertEqual(entry["status"], "running")
        self.assertIsNone(entry["closedAt"])
        self.assertTrue(entry["startedAt"])
        self.assertTrue(Path(entry["output"]).is_file())

    def test_the_brief_reaches_the_worker(self):
        self.start()

        def recorded():
            return self.record.read_text(encoding="utf-8") if self.record.is_file() else ""

        text = self.wait_for(recorded)
        self.assertIn("worker=w1", text)
        self.assertIn(f"brief={self.brief.resolve()}", text)
        self.assertIn("Do the thing.", text)
        self.assertIn("arg=--isolated", text)
        self.assertIn("arg=message", text)
        self.assertIn("session=\n", text)  # the session that started it is not handed down

    def test_check_and_list_read_the_process(self):
        self.start()
        checked = self.braid("workers", "check", "w1")
        self.assertEqual(checked.returncode, 0, checked.stderr)
        self.assertIn("w1 running", checked.stdout)
        listed = self.braid("workers", "list")
        self.assertIn("w1 running", listed.stdout)

    def test_close_ends_the_worker_and_records_it(self):
        self.start()
        pid = self.registry()["w1"]["pid"]
        done = self.braid("workers", "close", "w1", "--outcome", "completed")
        self.assertEqual(done.returncode, 0, done.stderr)
        entry = self.registry()["w1"]
        self.assertEqual(entry["status"], "completed")
        self.assertTrue(entry["closedAt"])
        self.assertFalse(worker_alive(pid))

    def test_start_refuses_an_id_that_runs(self):
        self.start()
        again = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project))
        self.assertEqual(again.returncode, 1)
        self.assertIn("runs already", again.stderr)

    def test_start_refuses_a_missing_brief(self):
        done = self.braid("workers", "start", "w1", "--brief", str(self.tmp / "none.md"), "--cwd", str(self.project))
        self.assertEqual(done.returncode, 1)
        self.assertIn("No brief", done.stderr)

    def test_start_refuses_a_missing_directory(self):
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.tmp / "none"))
        self.assertEqual(done.returncode, 1)
        self.assertIn("No directory", done.stderr)

    def repository(self) -> Path:
        """A real git repository to add a worktree to: the project directory, with one commit."""
        subprocess.run(["git", "init", "-q", "-b", "main"], cwd=self.project, check=True)
        (self.project / "a.txt").write_text("one\n", encoding="utf-8")
        subprocess.run(["git", "add", "a.txt"], cwd=self.project, check=True)
        subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "init"],
            cwd=self.project,
            check=True,
        )
        return self.project

    def test_start_in_a_worktree_records_the_tree(self):
        repo = self.repository()
        tree = self.tmp / "wt"
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--worktree", str(tree), "--repo", str(repo))
        self.assertEqual(done.returncode, 0, done.stderr)
        entry = self.registry()["w1"]
        self.assertEqual(set(entry), FIELDS)
        self.assertEqual(entry["cwd"], str(tree.resolve()))
        self.assertEqual(entry["branch"], "worker/w1/wt")
        head = subprocess.run(["git", "rev-parse", "--abbrev-ref", "HEAD"], cwd=tree, capture_output=True, text=True)
        self.assertEqual(head.stdout.strip(), "worker/w1/wt")

        def recorded():
            return self.record.read_text(encoding="utf-8") if self.record.is_file() else ""

        self.assertIn(f"cwd={tree.resolve()}", self.wait_for(recorded))

    def test_start_in_a_worktree_takes_the_branch(self):
        repo = self.repository()
        done = self.braid(
            "workers", "start", "w1", "--brief", str(self.brief), "--worktree", str(self.tmp / "wt"), "--branch", "worker/w1/mine", "--repo", str(repo)
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(self.registry()["w1"]["branch"], "worker/w1/mine")

    def test_start_refuses_cwd_with_worktree(self):
        repo = self.repository()
        done = self.braid(
            "workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(repo), "--worktree", str(self.tmp / "wt"), "--repo", str(repo)
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("not both", done.stderr)

    def test_start_refuses_neither_cwd_nor_worktree(self):
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief))
        self.assertEqual(done.returncode, 1)
        self.assertIn("--worktree", done.stderr)

    def test_start_refuses_base_without_worktree(self):
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project), "--base", "main")
        self.assertEqual(done.returncode, 1)
        self.assertIn("belong with --worktree", done.stderr)

    def test_start_worktree_needs_a_repository(self):
        done = self.braid(
            "workers", "start", "w1", "--brief", str(self.brief), "--worktree", str(self.tmp / "wt"), "--repo", str(self.tmp)
        )
        self.assertEqual(done.returncode, 1)
        self.assertIn("No git repository", done.stderr)

    def test_start_removes_the_worktree_when_the_launch_fails(self):
        repo = self.repository()
        env = dict(self.env, A0LITE_BIN=str(self.tmp / "missing"))
        tree = self.tmp / "wt"
        done = self.braid(
            "workers", "start", "w1", "--brief", str(self.brief), "--worktree", str(tree), "--repo", str(repo), env=env
        )
        self.assertEqual(done.returncode, 1)
        self.assertFalse(tree.exists())
        listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
        self.assertNotIn(f"worktree {tree}", listed)
        self.assertFalse((self.home / "braid" / "workers.json").exists())

    def test_start_reuses_an_id_that_ended(self):
        fast = dict(self.env, FAKE_SLEEP="0.1")
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project), env=fast)
        self.assertEqual(done.returncode, 0, done.stderr)
        pid = self.registry()["w1"]["pid"]
        self.wait_for(lambda: not worker_alive(pid))
        self.start()  # the old worker is gone: the id may be used again
        self.assertNotEqual(self.registry()["w1"]["pid"], pid)

    def test_close_refuses_a_closed_worker(self):
        self.start()
        self.assertEqual(self.braid("workers", "close", "w1").returncode, 0)
        again = self.braid("workers", "close", "w1")
        self.assertEqual(again.returncode, 1)
        self.assertIn("already closed", again.stderr)

    def test_close_refuses_an_unknown_worker(self):
        done = self.braid("workers", "close", "ghost")
        self.assertEqual(done.returncode, 1)
        self.assertIn("No worker ghost", done.stderr)

    def test_list_refuses_a_broken_registry(self):
        path = self.home / "braid" / "workers.json"
        path.parent.mkdir(parents=True)
        path.write_text("{not json", encoding="utf-8")
        done = self.braid("workers", "list")
        self.assertEqual(done.returncode, 1)

    def test_start_records_the_process_start_time(self):
        self.start()
        entry = self.registry()["w1"]
        self.assertTrue(entry["pidStarted"])
        self.assertEqual(entry["pidStarted"], workers.pid_started(entry["pid"]))
        checked = self.braid("workers", "check", "w1")
        self.assertIn("w1 running", checked.stdout)

    def test_close_does_not_signal_a_recycled_pid(self):
        self.start()
        sleeper = subprocess.Popen(["sleep", "30"])
        self.addCleanup(sleeper.wait)
        self.addCleanup(sleeper.kill)
        path = self.home / "braid" / "workers.json"
        registry = json.loads(path.read_text(encoding="utf-8"))
        registry["w1"]["pid"] = sleeper.pid  # the row's worker is gone and its pid now belongs to the sleeper
        registry["w1"]["pidStarted"] = "Thu Jan  1 00:00:00 1970"
        path.write_text(json.dumps(registry), encoding="utf-8")
        done = self.braid("workers", "close", "w1", "--outcome", "completed")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("stale pid", done.stdout)
        self.assertIsNone(sleeper.poll())  # the unrelated process is still alive
        self.assertTrue(self.registry()["w1"]["closedAt"])

    def test_start_removes_the_worktree_when_the_brief_has_a_nul(self):
        repo = self.repository()
        self.brief.write_bytes(b"bad \x00 brief\n")
        tree = self.tmp / "wt"
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--worktree", str(tree), "--repo", str(repo))
        self.assertEqual(done.returncode, 1)
        self.assertIn("NUL", done.stderr)
        self.assertFalse(tree.exists())
        listed = subprocess.run(["git", "worktree", "list", "--porcelain"], cwd=repo, capture_output=True, text=True).stdout
        self.assertNotIn(f"worktree {tree}", listed)
        branches = subprocess.run(["git", "branch", "--list", "worker/w1/wt"], cwd=repo, capture_output=True, text=True).stdout
        self.assertEqual(branches.strip(), "")
        self.assertFalse((self.home / "braid" / "workers.json").exists())

    def test_start_refuses_a_brief_larger_than_argv(self):
        self.brief.write_text("x" * (launch.ARGV_LIMIT + 1), encoding="utf-8")
        done = self.braid("workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project))
        self.assertEqual(done.returncode, 1)
        self.assertIn("100_000", done.stderr)
        self.assertIn("argv", done.stderr)
        self.assertFalse((self.home / "braid" / "workers.json").exists())

    def test_home_expands_a_tilde(self):
        home = self.tmp / "h"
        env = dict(self.env, HOME=str(home))
        done = self.braid(
            "--home", "~/x", "workers", "start", "w1", "--brief", str(self.brief), "--cwd", str(self.project), env=env
        )
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertTrue((home / "x" / "braid" / "workers.json").is_file())

    def test_json_output(self):
        self.start()
        listed = self.braid("--json", "workers", "list")
        self.assertEqual(listed.returncode, 0, listed.stderr)
        entry = json.loads(listed.stdout)["w1"]
        self.assertEqual(entry["id"], "w1")
        self.assertTrue(entry["alive"])
        after = self.braid("workers", "list", "--json")
        self.assertEqual(after.returncode, 0, after.stderr)
        self.assertEqual(json.loads(after.stdout)["w1"]["id"], "w1")

    def test_home_option_names_the_state(self):
        env = dict(self.env)
        env.pop("A0LITE_HOME")
        self.start()  # through A0LITE_HOME
        listed = self.braid("--home", str(self.home), "workers", "list", env=env)
        self.assertEqual(listed.returncode, 0, listed.stderr)
        self.assertIn("w1", listed.stdout)


def worker_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class LaunchTests(unittest.TestCase):
    def test_binary_is_a0lite_bin_when_set(self):
        with mock.patch.dict(os.environ, {"A0LITE_BIN": "python3 -m a0lite"}):
            self.assertEqual(launch.binary(), ["python3", "-m", "a0lite"])

    def test_binary_defaults_to_this_python(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(launch.binary(), [sys.executable, "-m", "a0lite"])

    def test_environment_has_its_home_and_no_session(self):
        with mock.patch.dict(os.environ, {"A0LITE_SESSION": "abc", "A0LITE_HOME": "/elsewhere"}, clear=True):
            env = launch.environment(Path("/home/x"))
        self.assertEqual(env["A0LITE_HOME"], "/home/x")
        self.assertNotIn("A0LITE_SESSION", env)

    def test_environment_takes_extra_values(self):
        env = launch.environment(Path("/home/x"), {"BRAID_WORKER": "w1"})
        self.assertEqual(env["BRAID_WORKER"], "w1")

    def test_command_runs_one_isolated_message(self):
        with mock.patch.dict(os.environ, {"A0LITE_BIN": "a0lite"}):
            self.assertEqual(launch.command("do it"), ["a0lite", "--isolated", "message", "do it"])


if __name__ == "__main__":
    unittest.main()
