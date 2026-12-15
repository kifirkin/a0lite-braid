"""The scratchpad: the state of the task, as one JSON file the agent rewrites.

The pad is `$A0LITE_HOME/braid/scratchpad.json`: `text`, what the agent keeps
in mind while it works, and `updated`, when it last changed. `set` replaces
the text, `add` appends a line, `get` reads it back. The plugin's
`extensions/scratchpad.py` injects the same text into the system prompt, so
what is written here is what the agent is told on its next turn.
"""

import argparse
import json
import os
import tempfile
from datetime import datetime
from pathlib import Path

from braid import store

HELP = "the state of the task: get, set, add"
VERBS = ("get", "set", "add")
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")


def add_arguments(sub) -> None:
    """The scratchpad verbs and their arguments."""
    verbs = sub.add_subparsers(dest="verb", required=True)
    verbs.add_parser("get", help="print the pad", parents=[JSON])
    for verb, text in (("set", "replace the pad (no words clears it)"), ("add", "append a line")):
        parser = verbs.add_parser(verb, help=text, parents=[JSON])
        parser.add_argument("words", nargs="*", metavar="TEXT")


def run(args) -> int:
    """Run one verb; a refusal is raised and cli.py turns it into exit 1."""
    VERBS[args.verb](args, getattr(args, "json", False))
    return 0


def get(args, as_json: bool) -> None:
    """Print the pad."""
    _print(_load(_store(args)), as_json)


def set_text(args, as_json: bool) -> None:
    """Replace the pad's text; no words clears it."""
    with store.locked(store.home(args)):
        pad = _save(_store(args), _joined(args.words))
    _print(pad, as_json)


def add_text(args, as_json: bool) -> None:
    """Append a line to the pad."""
    text = _joined(args.words)
    if not text:
        raise ValueError("the text to add is empty")
    path = _store(args)
    with store.locked(store.home(args)):
        old = _load(path)["text"]
        pad = _save(path, f"{old}\n{text}" if old else text)
    _print(pad, as_json)


VERBS = {"get": get, "set": set_text, "add": add_text}


def _store(args) -> Path:
    """The one pad file: <home>/braid/scratchpad.json, with --home naming another home."""
    return store.home(args) / "braid" / "scratchpad.json"


def _load(path: Path) -> dict:
    """The pad, or an empty one when it does not exist.

    A path that exists and is not a readable pad is a refusal, not an empty pad: a
    silent loss now would be written over the next `add`.
    """
    if not path.exists():
        return {"text": "", "updated": ""}
    if not path.is_file():
        raise ValueError(f"not a scratchpad: {path}")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except OSError:
        raise ValueError(f"not a readable scratchpad: {path}") from None
    except ValueError:
        raise ValueError(f"not a scratchpad: {path}") from None
    text = raw.get("text") if isinstance(raw, dict) else None
    if not isinstance(text, str):
        raise ValueError(f"not a scratchpad: {path}")
    return {"text": text, "updated": str(raw.get("updated") or "")}


def _save(path: Path, text: str) -> dict:
    """Write the pad in one step, so a failure never leaves it half written."""
    pad = {"text": text, "updated": datetime.now().astimezone().isoformat(timespec="seconds")}
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        file.write(json.dumps(pad, ensure_ascii=False) + "\n")
        name = file.name
    os.replace(name, path)
    return pad


def _joined(words) -> str:
    """The words as one text; a quoted argument keeps its lines and inner spacing."""
    return " ".join(words).strip()


def _print(pad: dict, as_json: bool) -> None:
    """The pad as one JSON object, or as its text: an empty pad prints nothing."""
    if as_json:
        print(json.dumps({"ok": True, **pad}, ensure_ascii=False))
    elif pad["text"]:
        print(pad["text"])
