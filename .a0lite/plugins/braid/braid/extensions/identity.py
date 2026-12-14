"""The braid identity: `prompts/braid.md` as a section of the system prompt."""

from core import config
from core.extensions import Call, after


@after("extensions.agent.sections")
def prompt(call: Call) -> None:
    call.result["braid"] = config.prompt("braid")
