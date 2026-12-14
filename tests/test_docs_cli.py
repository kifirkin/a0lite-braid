"""docs/DESIGN.md's CLI block against the CLI itself: every documented group and verb exists."""

import importlib
import re
import subprocess
import sys
import unittest
from pathlib import Path

from braid import cli

ROOT = Path(__file__).resolve().parent.parent
DESIGN = ROOT / "docs" / "DESIGN.md"
SPAN = re.compile(r"`(braid [^`]+)`")
ROW = re.compile(r"^ {4}(\w+)(?:\s{2,}|$)", re.M)  # a verb's row in a help's positional arguments


def run(*args):
    return subprocess.run([sys.executable, "-m", "braid", *args], cwd=ROOT, capture_output=True, text=True)


def help_text(group=None):
    result = run("--help") if group is None else run(group, "--help")
    assert result.returncode == 0, result.stderr
    return result.stdout


def help_verbs(group):
    """The verbs a group's help declares: the `{a,b}` choices and the rows of the positional arguments."""
    text = help_text(group)
    found = {match.group(1) for match in ROW.finditer(text)}
    for choices in re.findall(r"\{([^}]*)\}", text):
        found |= {part.strip() for part in choices.split(",")}
    return found


def verbs(span):
    """The verbs one documented line names, up to its first argument or option."""
    found = []
    for token in span.split()[2:]:
        if token.startswith("<") or token.startswith("--"):
            break
        inner = token[1:-1] if token.startswith("[") else token
        if inner.startswith("--"):
            break
        found += inner.split("|")
    return found


class DocsCliTest(unittest.TestCase):
    def spans(self):
        """The CLI block's documented command lines; the prose `braid <group> <verb>` shape is not one."""
        found = SPAN.findall(DESIGN.read_text(encoding="utf-8").split("## CLI", 1)[1])
        return [span for span in found if not span.split()[1].startswith("<")]

    def test_every_group_in_the_code_is_in_the_help(self):
        text = help_text()
        for group in cli.GROUPS:
            with self.subTest(group=group):
                self.assertIn(group, text)

    def test_every_documented_group_exists(self):
        for span in self.spans():
            with self.subTest(span=span):
                self.assertIn(span.split()[1], cli.GROUPS)

    def test_every_documented_verb_exists(self):
        for span in self.spans():
            group = span.split()[1]
            declared = help_verbs(group) | set(getattr(importlib.import_module(f"braid.{group}"), "VERBS", ()))
            # journal parses free words, so its parser lists no verbs; its module's table is the surface.
            for verb in verbs(span):
                with self.subTest(span=span, verb=verb):
                    self.assertIn(verb, declared, f"neither `{group} --help` nor braid.{group}.VERBS declares it")


if __name__ == "__main__":
    unittest.main()
