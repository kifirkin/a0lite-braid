"""Worker context: a session that `braid workers start` launched is told which worker it is.

The worker's id and brief come in the environment (`BRAID_WORKER`, `BRAID_WORKER_BRIEF`), so a
turn knows where it is even before it reads anything.
"""

import os

from core.extensions import after


@after("extensions.agent.sections")
def section(call) -> None:
    """Add the worker's own part to the system prompt, when this session is one."""
    name = os.environ.get("BRAID_WORKER")
    if not name:
        return
    brief = os.environ.get("BRAID_WORKER_BRIEF")
    call.result["worker"] = f"You are worker {name} of a braid orchestrator." + (f" Your brief is at {brief}." if brief else "")
