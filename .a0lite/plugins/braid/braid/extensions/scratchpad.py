"""The scratchpad: the state of the task, as a section of the system prompt."""

import json

from core import paths
from core.extensions import Call, after

PAD = "braid/scratchpad.json"  # under A0LITE_HOME, where the braid CLI writes it
LIMIT = 4000  # characters injected at most: the newest are kept


@after("extensions.agent.sections")
def prompt(call: Call) -> None:
    text = _text()
    if text:
        call.result["scratchpad"] = text


def _text() -> str:
    """The pad as the agent reads it, bounded by LIMIT.

    A missing or unreadable pad is no section, not an error: the prompt is not
    the place to report a broken file.
    """
    try:
        pad = json.loads((paths.HOME / PAD).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    text = pad.get("text") if isinstance(pad, dict) else None
    if not isinstance(text, str) or not text.strip():
        return ""
    if len(text) > LIMIT:
        kept = text[-LIMIT:]
        newline = kept.find("\n")
        if newline != -1:
            kept = kept[newline + 1 :]  # do not start with half a line
        text = f"[{len(text) - len(kept)} characters dropped]\n{kept}"
    return text
