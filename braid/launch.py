"""Starting an a0lite worker: which a0lite, in which environment, as which process.

A worker is one non-interactive a0lite turn for a brief, run as `a0lite --isolated message <brief>`:
--isolated gives the turn a chat of its own under A0LITE_HOME, the whole brief arrives as one
message, and the process exits when the turn is answered. Piping the brief on stdin instead would
send each line of it as a separate message.
"""

import os
import shlex
import subprocess
import sys
from pathlib import Path


def binary() -> list[str]:
    """The a0lite to run, as its command line: `A0LITE_BIN`, else this Python with `-m a0lite`.

    Without an installed a0lite, a checkout is reached by putting its folder on PYTHONPATH.
    """
    if value := os.environ.get("A0LITE_BIN"):
        return shlex.split(value)
    return [sys.executable, "-m", "a0lite"]


def environment(home: Path, extra: dict[str, str] | None = None) -> dict[str, str]:
    """The environment a worker runs in: this one, with its home, and without the session it may come from.

    A worker inheriting A0LITE_SESSION would be sent into the session that started it instead of
    running on its own.
    """
    env = dict(os.environ)
    env["A0LITE_HOME"] = str(home)
    env.pop("A0LITE_SESSION", None)
    env.update(extra or {})
    return env


def command(brief: str) -> list[str]:
    """The a0lite invocation that answers one turn on this brief."""
    return [*binary(), "--isolated", "message", brief]


def start(brief: str, cwd: Path, log: Path, env: dict[str, str]) -> subprocess.Popen:
    """Run the turn in the background, in its own process group, with its output in the log.

    It is not waited for: the command that started it may end while the worker goes on.
    """
    log.parent.mkdir(parents=True, exist_ok=True)
    with log.open("wb") as output:
        return subprocess.Popen(
            command(brief),
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=output,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
