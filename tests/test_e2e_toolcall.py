"""The tool-call turn end to end: the real a0lite, this repo as its project root, and a stub model.

The stub streams one call of a0lite's terminal tool, in deltas the way a chat-completions provider
sends them, running the braid CLI; the request that carries the tool result is answered in plain
text. The assertions are on what a0lite actually sent (both request bodies) and on what the turn
left behind: the entry in the temporary home's memory store, and nothing in the user's ~/.a0lite.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
A0LITE = Path(os.environ.get("A0LITE_CHECKOUT") or Path.home() / "projects" / "agents" / "a0lite")
COMMAND = 'python3 -m braid memory add "e2e note" --tags e2e --type heuristic --importance 0.9'
CALL_ID = "call_e2e_1"
FINAL = "The e2e note is kept."


def reply(*events) -> bytes:
    """An SSE chat-completions stream: the events, then the terminator."""
    lines = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    return (lines + "data: [DONE]\n\n").encode()


def tool_call(command: str) -> bytes:
    """One terminal call as it arrives: the id and name first, then the arguments in two pieces."""
    arguments = json.dumps({"command": command})
    half = len(arguments) // 2

    def delta(function: dict) -> dict:
        return {"choices": [{"index": 0, "delta": {"tool_calls": [{"index": 0, "function": function}]}}]}

    return reply(
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": None, "tool_calls": [
            {"index": 0, "id": CALL_ID, "type": "function", "function": {"name": "terminal", "arguments": ""}}]}}]},
        delta({"arguments": arguments[:half]}),
        delta({"arguments": arguments[half:]}),
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "tool_calls"}], "usage": {"prompt_tokens": 1200, "completion_tokens": 30, "total_tokens": 1230}},
    )


def text_reply(text: str) -> bytes:
    return reply(
        {"choices": [{"index": 0, "delta": {"role": "assistant", "content": text}}]},
        {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1300, "completion_tokens": 8, "total_tokens": 1308}},
    )


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # no chunking: the client reads the stream until the connection closes

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.server.requests.append(body)
        answered = any(message.get("role") == "tool" for message in body.get("messages", []))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(text_reply(FINAL) if answered else tool_call(COMMAND))

    def log_message(self, *args):
        pass  # the test's own failure message is the output


class StubModel(ThreadingHTTPServer):
    """A chat-completions server on a free local port that keeps every request it was sent."""

    daemon_threads = True

    def __init__(self):
        super().__init__(("127.0.0.1", 0), Handler)
        self.requests = []
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.server_address[1]}/v1"

    def stop(self) -> None:
        self.shutdown()
        self.server_close()


def write_home(home: Path, url: str, project: Path = ROOT) -> None:
    """The config a0lite needs here: the project trusted, and the stub as the only provider."""
    (home / "config" / ".a0lite").mkdir(parents=True, exist_ok=True)
    (home / "trust.json").write_text(json.dumps({str(project): True}), encoding="utf-8")
    settings = {
        "provider": "stub",
        "model": "stub-model",
        "providers": {"stub": {"title": "Stub", "description": "A local OpenAI-compatible stub", "url": url, "key": ""}},
    }
    (home / "config" / ".a0lite" / "config.json").write_text(json.dumps(settings), encoding="utf-8")


def environment(home: Path) -> dict:
    """This environment with A0LITE_HOME moved to the temp folder and no session to forward to."""
    env = {**os.environ, "A0LITE_HOME": str(home), "PYTHONPATH": str(A0LITE)}
    env.pop("A0LITE_SESSION", None)  # a session would take the message instead of running it
    return env


def boot(home: Path, text: str) -> subprocess.CompletedProcess:
    """One a0lite turn against the stub, the way a worker runs one."""
    return subprocess.run(
        [sys.executable, "-m", "a0lite", "--isolated", "message", text],
        cwd=ROOT,
        env=environment(home),
        capture_output=True,
        text=True,
        timeout=120,
    )


class ToolCallTest(unittest.TestCase):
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
        folder = tempfile.mkdtemp(prefix="a0lite-toolcall-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = Path(folder)
        write_home(self.home, self.server.url)
        self.server.requests.clear()
        self.real_home = Path.home() / ".a0lite"
        self.real_home_existed = self.real_home.exists()

    def test_terminal_runs_the_braid_cli_and_the_turn_goes_on(self):
        result = boot(self.home, "Keep a note with the braid CLI.")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.server.requests), 2, self.server.requests)
        first, second = self.server.requests

        # What the model saw first: the braid section, and a0lite's one tool.
        system = first["messages"][0]
        self.assertEqual(system["role"], "system")
        self.assertIn("<braid>", system["content"])
        self.assertIn("You are braid", system["content"])
        self.assertEqual([tool["function"]["name"] for tool in first["tools"]], ["terminal"])

        # What it saw after the call: the call it made, whole from the deltas, and the tool's result.
        assistant = [message for message in second["messages"] if message["role"] == "assistant"][-1]
        self.assertIn("tool_calls", assistant, assistant)
        self.assertEqual(len(assistant["tool_calls"]), 1, assistant)
        call = assistant["tool_calls"][0]
        self.assertEqual(call["id"], CALL_ID)
        self.assertEqual(call["function"]["name"], "terminal")
        self.assertEqual(json.loads(call["function"]["arguments"]), {"command": COMMAND})

        results = [message for message in second["messages"] if message["role"] == "tool"]
        self.assertEqual(len(results), 1, second["messages"])
        self.assertEqual(results[0]["tool_call_id"], CALL_ID)

        # What the command left: one entry, in the temporary home's store.
        store = self.home / "braid" / "memory" / "entries.jsonl"
        self.assertTrue(store.is_file(), f"no memory store at {store}")
        entries = [json.loads(line) for line in store.read_text(encoding="utf-8").splitlines() if line.strip()]
        self.assertEqual(len(entries), 1, entries)
        entry = entries[0]
        self.assertEqual(entry["text"], "e2e note")
        self.assertEqual(entry["type"], "heuristic")
        self.assertEqual(entry["tags"], ["e2e"])
        self.assertEqual(entry["importance"], 0.9)

        # The tool result is the CLI's own output, and the turn went on to the stub's final answer.
        content = results[0]["content"]
        self.assertIn(entry["id"], content, content)
        self.assertIn("heuristic", content)
        self.assertIn("e2e note", content)
        self.assertIn(FINAL, result.stdout)

        # And none of it reached the user's own home.
        if self.real_home_existed:
            real_store = self.real_home / "braid" / "memory" / "entries.jsonl"
            leaked = real_store.read_text(encoding="utf-8") if real_store.is_file() else ""
            self.assertNotIn("e2e note", leaked, f"the run wrote into {real_store}")
        else:
            self.assertFalse(self.real_home.exists(), f"the run created {self.real_home}")


if __name__ == "__main__":
    unittest.main()
