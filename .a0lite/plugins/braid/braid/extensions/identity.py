"""The braid identity: `prompts/braid.md` as a section of the system prompt, naming the CLI's real invocation."""

import shlex
import sys
from pathlib import Path

from core import config
from core.extensions import Call, after

TOKEN = "{braid}"  # in prompts/braid.md, where the CLI is named


def root() -> Path | None:
    """The repository that carries the CLI, from this file: the nearest parent with braid/cli.py."""
    for parent in Path(__file__).resolve().parents:
        if (parent / "braid" / "cli.py").is_file():
            return parent
    return None


def command() -> str:
    """The CLI as a shell command from any directory: the repository's launcher, else an installed `braid`."""
    repository = root()
    launcher = repository / "bin" / "braid.py" if repository else None
    if launcher is not None and launcher.is_file():
        return f"{shlex.quote(sys.executable)} {shlex.quote(str(launcher))}"
    return "braid"


@after("extensions.agent.sections")
def prompt(call: Call) -> None:
    call.result["braid"] = config.prompt("braid").replace(TOKEN, command())
