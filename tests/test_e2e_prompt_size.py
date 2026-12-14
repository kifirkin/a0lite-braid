"""The prompt size end to end: the real a0lite, this repo as its project root, and a stub model.

The boot smoke asserts what the request carries; this test measures what it costs: the system
prompt by region, the tools schema and the messages, in characters and in tokens estimated at
four characters each, against the ceiling in BUDGET. The numbers are the record in
docs/PROMPT-SIZE.md. HOME is temporary too, so the catalog carries only the skills this
repository and the a0lite installation bring, not the user's own: the numbers are comparable
between machines.
"""

import json
import math
import re
import shutil
import tempfile
import unittest
from pathlib import Path

from tests.test_e2e_boot import A0LITE, ROOT, StubModel, boot, write_home

PLUGIN = ROOT / ".a0lite" / "plugins" / "braid" / "braid"
BUDGET = 5_000  # estimated tokens of the whole request: a ceiling, not a target; docs/PROMPT-SIZE.md says how it is spent
TEXT = "Say hi in one word."

TAG = re.compile(r"\n\n<([a-z][a-z0-9_-]*)>\n")


def tokens(chars: int) -> int:
    """Tokens estimated at four characters each: comparable between revisions, not a provider's count."""
    return math.ceil(chars / 4)


def regions(prompt: str) -> tuple[str, dict[str, str]]:
    """The base prompt and each `<name>` section of it, by name, in order.

    A tag without its closing line is no section: an AGENTS.md may quote one.
    """
    base, found, after = prompt, {}, 0
    for tag in TAG.finditer(prompt):
        name = tag.group(1)
        end = prompt.find(f"\n</{name}>", tag.end())
        if tag.start() < after or end == -1:
            continue
        if not found:
            base = prompt[: tag.start()]
        found[name] = prompt[tag.end() : end]
        after = end + len(f"\n</{name}>")
    return base, found


def measure(body: dict) -> list[tuple[str, int]]:
    """The request by region in characters: the base prompt, each section, the tools, the messages, the body."""
    system = body["messages"][0]["content"]
    base, found = regions(system)
    rows = [("base prompt", len(base)), *((f"<{name}>", len(text)) for name, text in found.items())]
    rows += [
        ("system prompt", len(system)),
        ("tools schema", len(json.dumps(body.get("tools", [])))),
        ("messages", len(json.dumps(body["messages"]))),
        ("request body", len(json.dumps(body))),
    ]
    return rows


class PromptSizeTest(unittest.TestCase):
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
        folder = Path(tempfile.mkdtemp(prefix="a0lite-size-"))
        self.addCleanup(shutil.rmtree, folder, True)
        self.home = folder / "home"  # A0LITE_HOME: a0lite's state and config
        self.user = folder / "user"  # HOME: empty, so no ~/.agents/skills joins the catalog
        self.user.mkdir()
        write_home(self.home, self.server.url)
        self.server.requests.clear()

    def test_the_boot_request_fits_the_prompt_budget(self):
        result = boot(self.home, self.server.url, TEXT, user_home=self.user)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
        self.assertEqual(len(self.server.requests), 1, self.server.requests)
        body = self.server.requests[0]["body"]

        system = body["messages"][0]
        self.assertEqual(system["role"], "system")
        base, found = regions(system["content"])
        self.assertTrue(base.strip())
        for name in ("braid", "context", "cwd", "date", "skills"):
            self.assertIn(name, found)
            self.assertTrue(found[name].strip(), f"empty <{name}> section")
        # The parse accounts for the whole prompt: a section it missed would be a row missing from the record.
        rebuilt = base + "".join(f"\n\n<{name}>\n{text}\n</{name}>" for name, text in found.items())
        self.assertEqual(rebuilt, system["content"])

        # The braid section is the plugin's own, with the CLI named and no token left in it.
        self.assertIn("You are braid", found["braid"])
        self.assertNotIn("{braid}", found["braid"])

        # The catalog lists every skill the plugin brings, by folder name.
        brought = {path.parent.name for path in (PLUGIN / "skills").glob("*/SKILL.md")}
        self.assertTrue(brought)
        for name in sorted(brought):
            self.assertIn(name, found["skills"])

        # HOME is empty in this boot, so every catalog line comes from this repository or the installation:
        # the numbers do not depend on what the user keeps in ~/.agents/skills.
        for line in found["skills"].splitlines():
            if "SKILL.md | " in line:
                path = Path(line.split(" | ", 1)[0])
                self.assertTrue(path.is_relative_to(ROOT) or path.is_relative_to(A0LITE), path)

        # braid brings no tool of its own: the request carries a0lite's terminal and nothing else.
        self.assertEqual([tool["function"]["name"] for tool in body["tools"]], ["terminal"])

        # The user's message is what was asked, and the last thing sent.
        self.assertEqual(body["messages"][-1], {"role": "user", "content": TEXT})

        rows = measure(body)
        print(f"\n  the boot request, {TEXT!r}")
        print(f"  {'region':<16}{'chars':>8}{'tokens':>8}")
        for label, chars in rows:
            print(f"  {label:<16}{chars:>8}{tokens(chars):>8}")

        size = len(json.dumps(body))
        self.assertLessEqual(
            tokens(size),
            BUDGET,
            f"the boot request is {tokens(size)} estimated tokens, over the {BUDGET} budget: "
            "docs/PROMPT-SIZE.md records where it goes, and the budget moves only with that record",
        )


if __name__ == "__main__":
    unittest.main()
