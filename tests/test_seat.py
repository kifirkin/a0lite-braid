"""Tests for the seat: the always-online supervisor, its state queue and its trust answers.

The end-to-end test boots the seat against the boot smoke's stub model and a temporary
A0LITE_HOME under /tmp, so nothing writes the user's ~/.a0lite and the session socket path
stays short enough for a unix socket.
"""

import json
import os
import re
import shutil
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

from braid import seat, timer
from tests.test_e2e_boot import A0LITE, ROOT, StubModel, environment, write_home

ANSI = re.compile(r"\x1b\[[\d;]*m")


def alive(pid) -> bool:
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


class SeatHelpersTest(unittest.TestCase):
    """The state and queue helpers, without a0lite or a running supervisor."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="braid-seat-")
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.home = self.root / "home"
        self.env = {**os.environ, "A0LITE_HOME": str(self.home)}

    def braid(self, *args, check=True):
        done = subprocess.run(
            [sys.executable, "-m", "braid", *args], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=60
        )
        if check:
            self.assertEqual(done.returncode, 0, done.stderr + done.stdout)
        return done

    def state(self) -> dict:
        return json.loads((self.home / "braid" / "seat.json").read_text(encoding="utf-8"))

    def test_say_queues_until_a_session_exists_and_status_reports_counts(self):
        first = json.loads(self.braid("seat", "say", "hello", "there", "--json").stdout)
        self.assertFalse(first["sent"])
        self.assertTrue(first["queued"])
        self.assertEqual(first["pending"], 1)
        self.assertEqual(self.state()["pending"], ["hello there"])
        self.braid("seat", "say", "again")
        self.assertEqual(self.state()["pending"], ["hello there", "again"])
        self.braid("timer", "set", "60", "later")
        status = json.loads(self.braid("seat", "status", "--json").stdout)
        self.assertFalse(status["running"])
        self.assertIsNone(status["chat"])
        self.assertEqual(status["pendingMessages"], 2)
        self.assertEqual(status["pendingTimers"], 1)
        self.assertEqual(status["restarts"], 0)
        self.assertIsNone(status["lastEvent"])

    def test_status_text_when_never_started(self):
        done = self.braid("seat", "status")
        self.assertIn("not running", done.stdout)
        self.assertIn("pending timers 0", done.stdout)

    def test_stop_and_transcript_refuse_when_not_running(self):
        stopped = self.braid("seat", "stop", check=False)
        self.assertEqual(stopped.returncode, 1)
        self.assertIn("not running", stopped.stderr)
        transcript = self.braid("seat", "transcript", check=False)
        self.assertEqual(transcript.returncode, 1)
        self.assertIn("not running", transcript.stderr)

    def test_queue_helper_refuses_empty_text_and_keeps_order(self):
        self.assertEqual(seat.queue(self.home, " one "), 1)
        self.assertEqual(seat.queue(self.home, "two"), 2)
        self.assertEqual(self.state()["pending"], ["one", "two"])
        with self.assertRaises(ValueError):
            seat.queue(self.home, "  ")

    def test_trust_chain_answers_only_unanswered_project_folders(self):
        root = self.root / "project"
        nested = root / "a" / "b"
        nested.mkdir(parents=True)
        (root / "AGENTS.md").write_text("# x\n", encoding="utf-8")
        trust = self.home / "trust.json"
        self.home.mkdir()
        trust.write_text(json.dumps({"elsewhere": True}), encoding="utf-8")
        added = seat.trust_chain(self.home, nested)
        self.assertEqual(added, [root.resolve()])
        known = json.loads(trust.read_text(encoding="utf-8"))
        self.assertEqual(known, {"elsewhere": True, str(root.resolve()): True})
        self.assertEqual(seat.trust_chain(self.home, nested), [])

        known[str(root.resolve())] = False  # a refusal is an answer: it is not overwritten
        trust.write_text(json.dumps(known), encoding="utf-8")
        self.assertEqual(seat.trust_chain(self.home, nested), [])
        self.assertFalse(json.loads(trust.read_text(encoding="utf-8"))[str(root.resolve())])


class SeatTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if not (A0LITE / "a0lite" / "__main__.py").is_file():
            raise unittest.SkipTest(f"no a0lite checkout at {A0LITE}; set A0LITE_CHECKOUT")
        try:
            cls.server = StubModel()
        except OSError as error:
            raise unittest.SkipTest(f"no local port for the stub model: {error}")
        cls.addClassCleanup(cls.server.stop)

    def setUp(self):
        folder = tempfile.mkdtemp(dir="/tmp", prefix="a0lite-seat-")  # short: the socket path is bounded
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = Path(folder) / "home"
        write_home(self.home, self.server.url, ROOT)
        self.env = environment(self.home)
        self.addCleanup(self.cleanup_seat)
        self.server.requests.clear()

    def cleanup_seat(self):
        path = self.home / "braid" / "seat.json"
        if not path.is_file():
            return
        try:
            state = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return
        pids = [pid for key in ("supervisorPid", "childPid") if isinstance((pid := state.get(key)), int) and pid > 0]
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline and any(alive(pid) for pid in pids):
            time.sleep(0.05)
        for pid in pids:
            if alive(pid):
                try:
                    os.kill(pid, signal.SIGKILL)
                except ProcessLookupError:
                    pass

    def braid(self, *args, timeout=60):
        return subprocess.run(
            [sys.executable, "-m", "braid", *args], cwd=ROOT, env=self.env, capture_output=True, text=True, timeout=timeout
        )

    def status(self) -> dict:
        done = self.braid("seat", "status", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def wait_for(self, check, timeout=10.0, interval=0.1, message="the seat did not get there in time"):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if value := check():
                return value
            time.sleep(interval)
        self.fail(message)

    def wait_for_request(self, needle: str, start: int = 0, timeout=10.0):
        """Wait until the stub got a request whose last message contains `needle`."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for request in self.server.requests[start:]:
                messages = request["body"].get("messages") or []
                content = messages[-1].get("content", "") if messages else ""
                if isinstance(content, str) and needle in content:
                    return content
            time.sleep(0.05)
        self.fail(f"the stub did not receive {needle!r}")

    def timer_entry(self, id: str) -> dict:
        done = self.braid("timer", "list", "--all", "--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        return next(entry for entry in json.loads(done.stdout)["timers"] if entry["id"] == id)

    def test_seat_starts_says_wakes_on_timers_restarts_and_stops(self):
        queued = self.braid("seat", "say", "from the queue")
        self.assertEqual(queued.returncode, 0, queued.stderr)
        self.assertIn("queued", queued.stdout)
        started = self.braid("seat", "start", "--project", str(ROOT), timeout=45)
        self.assertEqual(started.returncode, 0, started.stderr + started.stdout)
        self.wait_for_request("from the queue", timeout=10)
        self.assertTrue((self.home / "braid" / "seat.log").is_file())

        first = self.status()
        self.assertTrue(first["running"])
        self.assertTrue(first["chat"])
        self.assertGreater(first["childPid"], 0)
        self.assertTrue(first["childAlive"])
        self.assertGreater(first["supervisorPid"], 0)
        self.assertEqual(first["restarts"], 0)
        self.assertEqual(first["pendingTimers"], 0)
        chat, child, supervisor = first["chat"], first["childPid"], first["supervisorPid"]
        self.assertTrue((self.home / "sessions" / f"{chat}.sock").exists())
        # every folder the project chain asks about now has an answer in this home's trust.json
        trust = json.loads((self.home / "trust.json").read_text(encoding="utf-8"))
        for folder in seat.project_chain(ROOT, self.home):
            self.assertTrue(trust[str(folder)], folder)
        self.assertIn("started", [line["event"] for line in self.events()])

        again = self.braid("seat", "start", "--project", str(ROOT), timeout=45)
        self.assertEqual(again.returncode, 1)
        self.assertIn("already running", again.stderr)

        before = len(self.server.requests)
        said = self.braid("seat", "say", "ping")
        self.assertEqual(said.returncode, 0, said.stderr)
        self.wait_for_request("ping", start=before)

        transcript = self.braid("seat", "transcript")
        self.assertEqual(transcript.returncode, 0, transcript.stderr)
        self.assertIn("ping", ANSI.sub("", transcript.stdout))
        limited = self.braid("seat", "transcript", "--limit", "3")
        self.assertEqual(limited.returncode, 0, limited.stderr)
        self.assertLessEqual(len(limited.stdout.splitlines()), 3)

        timer_done = self.braid("timer", "set", "1", "ring", "--json")
        self.assertEqual(timer_done.returncode, 0, timer_done.stderr)
        timer_id = json.loads(timer_done.stdout)["id"]
        before = len(self.server.requests)
        self.wait_for_request(f"[braid timer {timer_id}] ring", start=before, timeout=12)
        self.wait_for(lambda: self.timer_entry(timer_id)["firedAt"], timeout=5)
        self.assertEqual(self.status()["pendingTimers"], 0)

        before = len(self.server.requests)
        os.kill(child, signal.SIGKILL)

        def restart_state():
            state = self.status()
            if state["childPid"] and state["childPid"] != child and state["childAlive"] and state["restarts"] >= 1 and state["chat"] == chat:
                return state
            return None

        restarted = self.wait_for(restart_state, timeout=15, interval=0.2, message="the supervisor did not restart the child")
        new_child = restarted["childPid"]
        self.assertEqual(restarted["chat"], chat)
        self.wait_for_request("[braid seat] restarted after exit", start=before, timeout=10)

        stopped = self.braid("seat", "stop")
        self.assertEqual(stopped.returncode, 0, stopped.stderr)
        self.wait_for(lambda: not alive(supervisor) and not alive(new_child), timeout=5, message="the supervisor or child survived stop")
        final = self.status()
        self.assertFalse(final["running"])
        self.assertFalse(final["childAlive"])
        self.assertFalse((self.home / "sessions" / f"{chat}.sock").exists())
        names = [line["event"] for line in self.events()]
        for expected in ("started", "exited", "restarted", "timer-fired", "message-sent", "stopped"):
            self.assertIn(expected, names)

    def events(self) -> list[dict]:
        path = self.home / "braid" / "seat-events.jsonl"
        if not path.is_file():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


if __name__ == "__main__":
    unittest.main()
