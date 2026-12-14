"""Memory: the heuristics worth carrying into the next turn, as a system-prompt section.

The store is `braid/memory.py`'s: `$A0LITE_HOME/braid/memory/entries.jsonl`, one typed entry per
line. The prompt cannot hold all of it, so the section keeps what changes behavior: heuristics,
highest importance first, at most KEEP of them, in at most LIMIT characters.

The extension reads the file itself instead of importing the braid package: a0lite loads the
plugin from a project's `.a0lite`, where the package is not on the path.
"""

import json

from core import paths
from core.extensions import Call, after

STORE = "braid/memory/entries.jsonl"  # under A0LITE_HOME, where the braid CLI writes it
LIMIT = 1200  # characters injected at most
KEEP = 5  # heuristics at most


@after("extensions.agent.sections")
def prompt(call: Call) -> None:
    text = _text()
    if text:
        call.result["memory"] = text


def _text() -> str:
    """The section: the heuristics, ranked, bounded by KEEP and LIMIT.

    A missing, unreadable or torn store is no section, not an error: the prompt is
    not the place to report a broken file.
    """
    lines = [f"- {folded}" for entry in _ranked(_heuristics(_load())) if (folded := _line(entry))]
    if not lines:
        return ""
    text = ""
    for line in lines[:KEEP]:
        room = LIMIT - len(text) - (1 if text else 0)
        if room <= 0:
            break
        if len(line) > room:
            if not text:  # one entry longer than the whole section: keep its start
                text = line[:room]
            break
        text = f"{text}\n{line}" if text else line
    return text


def _load() -> list[dict]:
    """Every entry in the store, in file order; a line that is not one is skipped."""
    try:
        lines = (paths.HOME / STORE).read_text(encoding="utf-8").splitlines()
    except (OSError, ValueError):
        return []
    entries = []
    for line in lines:
        try:
            raw = json.loads(line) if line.strip() else None
        except ValueError:
            continue
        if (entry := _entry(raw)) is not None:
            entries.append(entry)
    return entries


def _entry(raw: object) -> dict | None:
    """One stored line as an entry, or None when it is not one: a torn or hand-edited line is skipped."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not raw["id"]:
        return None
    if not isinstance(raw.get("text"), str) or not raw["text"].strip():
        return None
    importance = raw.get("importance", 0.5)
    if not isinstance(importance, (int, float)) or isinstance(importance, bool) or not 0 <= importance <= 1:
        return None
    return {"text": raw["text"], "type": raw.get("type"), "importance": importance, "created": str(raw.get("created") or "")}


def _heuristics(entries: list[dict]) -> list[dict]:
    """Only the rules: a fact or a case is not something the next turn must act on."""
    return [entry for entry in entries if entry["type"] == "heuristic"]


def _ranked(entries: list[dict]) -> list[dict]:
    """Highest importance first, newest first on ties; equal entries keep the store's order."""
    return sorted(entries, key=lambda entry: (entry["importance"], entry["created"]), reverse=True)


def _line(entry: dict) -> str:
    """The entry's text on one line: whitespace, newlines included, is folded."""
    return " ".join(entry["text"].split())
