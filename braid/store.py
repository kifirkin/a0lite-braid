"""The one lock over braid's state, and the home that state lives under.

Every mutating verb takes `locked(home)` first: memory add and forget, journal add
and rm, scratchpad set and add. Reads take nothing: a write replaces a file in one
step, so a reader sees the old file or the new one, never half of either.

The lock is advisory `fcntl.flock` on `<home>/braid/.lock`, so it holds between
processes, not only threads: a session and the workers it starts share one
`A0LITE_HOME` and serialize on the same file. POSIX only (`fcntl`), which is what
a0lite's platforms are.
"""

import fcntl
import os
from contextlib import contextmanager
from pathlib import Path


def home(args) -> Path:
    """The a0lite home for one command: --home wins, then A0LITE_HOME, then ~/.a0lite.

    `~` is expanded here, once, so every group and every store agree on where the home is.
    """
    return Path(getattr(args, "home", None) or os.environ.get("A0LITE_HOME") or Path.home() / ".a0lite").expanduser()


@contextmanager
def locked(home: Path):
    """Hold braid's write lock for the block: exclusive, across processes.

    The lock file is created on first use and never removed; it holds no data, only
    the lock, and every writer of every braid store locks this one file.
    """
    path = Path(home) / "braid" / ".lock"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a+", encoding="utf-8") as lock:
        fcntl.flock(lock.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(lock.fileno(), fcntl.LOCK_UN)
