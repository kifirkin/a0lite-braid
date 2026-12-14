"""The boot end to end: the real a0lite, this repo as its project root, and a stub model.

The stub is a local OpenAI-compatible server that keeps every request body, so the assertions are
on what a0lite actually sent: the braid system-prompt section, the skills catalog, and the tools
list. a0lite runs as a subprocess with A0LITE_HOME in a temporary folder, so nothing here reads or
writes the user's ~/.a0lite.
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
PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"
A0LITE = Path(os.environ.get("A0LITE_CHECKOUT") or Path.home() / "projects" / "agents" / "a0lite")


def reply(*events) -> bytes:
    """An SSE chat-completions stream: the events, then the terminator."""
    lines = "".join(f"data: {json.dumps(event)}\n\n" for event in events)
    return (lines + "data: [DONE]\n\n").encode()


STREAM = reply(
    {"choices": [{"index": 0, "delta": {"role": "assistant", "content": "Understood."}}]},
    {"choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}], "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}},
)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.0"  # no chunking: the client reads the stream until the connection closes

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers.get("Content-Length") or 0)) or b"{}")
        self.server.requests.append({"path": self.path, "body": body})
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.end_headers()
        self.wfile.write(STREAM)

    def log_message(self, *args):
        pass  # the test's own failure message is the output


class StubModel(ThreadingHTTPServer):
    """A chat-completions server on a free local port that keeps what it was sent."""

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


def environment(home: Path, user_home: Path | None = None) -> dict:
    """This environment with A0LITE_HOME moved to the temp folder and no session to forward to.

    A0LITE_HOME is where a0lite keeps its state, so the real ~/.a0lite is never written. HOME stays
    as it is: a0lite reads the user's ~/.agents/skills through it, as it does for any user. A
    measurement that must not depend on those passes an empty `user_home` instead.
    """
    env = {**os.environ, "A0LITE_HOME": str(home), "PYTHONPATH": str(A0LITE)}
    if user_home is not None:
        env["HOME"] = str(user_home)
    env.pop("A0LITE_SESSION", None)  # a session would take the message instead of running it
    return env


def boot(home: Path, url: str, text: str = "Say hi in one word.", *, user_home: Path | None = None) -> subprocess.CompletedProcess:
    """One a0lite turn against the stub, the way a worker runs one."""
    return subprocess.run(
        [sys.executable, "-m", "a0lite", "--isolated", "message", text],
        cwd=ROOT,
        env=environment(home, user_home),
        capture_output=True,
        text=True,
        timeout=120,
    )


class BootSmokeTest(unittest.TestCase):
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
        folder = tempfile.mkdtemp(prefix="a0lite-boot-")
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = Path(folder)
        write_home(self.home, self.server.url)

    def test_boot_sends_the_braid_prompt_its_skills_and_a0lite_tools(self):
        result = boot(self.home, self.server.url)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.server.requests), 1, self.server.requests)
        body = self.server.requests[0]["body"]

        system = body["messages"][0]
        self.assertEqual(system["role"], "system")
        prompt = system["content"]
        self.assertIn("<braid>", prompt)
        self.assertIn("You are braid", prompt)
        # The identity section names the launcher, not its placeholder; AGENTS.md may still quote the token.
        section = prompt.split("<braid>", 1)[1].split("</braid>", 1)[0]
        self.assertIn(str(ROOT / "bin" / "braid.py"), section)
        self.assertNotIn("{braid}", section)

        # The catalog lists every skill the plugin brings, by its folder's path.
        brought = {path.parent.name for path in (PLUGIN / "skills").glob("*/SKILL.md")}
        self.assertTrue(brought)
        for name in sorted(brought):
            self.assertIn(name, prompt)
        self.assertGreaterEqual(prompt.count("SKILL.md | "), len(brought))

        # braid brings no tool of its own: the request carries a0lite's terminal and nothing else.
        self.assertEqual([tool["function"]["name"] for tool in body["tools"]], ["terminal"])

        message = body["messages"][-1]
        self.assertEqual(message["role"], "user")
        self.assertIn("Say hi in one word.", message["content"])


if __name__ == "__main__":
    unittest.main()
