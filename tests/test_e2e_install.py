"""The plugin installed once, loading in a project that is not this repository.

The installer's link goes into a0lite's global config root, so a0lite booted from an unrelated
folder carries the braid section and skills that only this repository brings. The stub model and
the a0lite environment are the boot smoke's; the home is temporary, so nothing touches ~/.a0lite.
"""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from tests.test_e2e_boot import A0LITE, StubModel, environment

ROOT = Path(__file__).resolve().parent.parent
PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"
SCRIPT = ROOT / "scripts" / "install.py"


def write_home(home: Path, url: str) -> None:
    """The stub provider only: the global config root needs no trust answer, which is the point."""
    config = home / "config" / ".a0lite"
    config.mkdir(parents=True)
    settings = {
        "provider": "stub",
        "model": "stub-model",
        "providers": {"stub": {"title": "Stub", "description": "A local OpenAI-compatible stub", "url": url, "key": ""}},
    }
    (config / "config.json").write_text(json.dumps(settings), encoding="utf-8")


def boot(home: Path, cwd: Path, text: str = "Say hi in one word.") -> subprocess.CompletedProcess:
    """One a0lite turn against the stub, in a folder that is not this repository."""
    return subprocess.run(
        [sys.executable, "-m", "a0lite", "--isolated", "message", text],
        cwd=cwd,
        env=environment(home),
        capture_output=True,
        text=True,
        timeout=120,
    )


def install(home: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, str(SCRIPT)],
        env={**os.environ, "A0LITE_HOME": str(home)},
        capture_output=True,
        text=True,
    )


class InstalledBootTest(unittest.TestCase):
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
        folder = tempfile.mkdtemp(dir="/tmp", prefix="a0lite-installed-")  # a short home: a0lite's socket path is bounded
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = Path(folder) / "home"
        self.project = Path(folder) / "project"
        self.project.mkdir()
        write_home(self.home, self.server.url)
        self.server.requests.clear()

    def test_the_plugin_loads_in_a_project_that_is_not_this_repository(self):
        # Without the install the same boot carries no braid: the section below is its doing.
        control = boot(self.home, self.project)
        self.assertEqual(control.returncode, 0, control.stdout + control.stderr)
        self.assertEqual(len(self.server.requests), 1, self.server.requests)
        self.assertNotIn("<braid>", self.server.requests[0]["body"]["messages"][0]["content"])

        result = install(self.home)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.server.requests.clear()

        booted = boot(self.home, self.project)
        self.assertEqual(booted.returncode, 0, booted.stdout + booted.stderr)
        self.assertEqual(len(self.server.requests), 1, self.server.requests)
        body = self.server.requests[0]["body"]

        prompt = body["messages"][0]["content"]
        self.assertIn("<braid>", prompt)
        self.assertIn("You are braid", prompt)
        section = prompt.split("<braid>", 1)[1].split("</braid>", 1)[0]
        self.assertIn(str(ROOT / "bin" / "braid.py"), section)
        self.assertNotIn("{braid}", section)

        brought = {path.parent.name for path in (PLUGIN / "skills").glob("*/SKILL.md")}
        self.assertTrue(brought)
        for name in sorted(brought):
            self.assertIn(name, prompt)

        self.assertEqual([tool["function"]["name"] for tool in body["tools"]], ["terminal"])


if __name__ == "__main__":
    unittest.main()
