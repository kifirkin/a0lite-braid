"""Memory: what survives the session, as one JSONL store of typed entries.

An entry is one line of `$A0LITE_HOME/braid/memory/entries.jsonl`: id, text, type
(semantic, episodic or heuristic), tags, importance, source and created. `add`
appends, `forget` rewrites the file without the entry, and a line that is not an
entry is skipped, so a torn write costs one entry, not the store.
"""

import argparse
import json
import os
import secrets
import tempfile
import time
from pathlib import Path

from braid import store

TYPES = ("semantic", "episodic", "heuristic")
HELP = "what the agent keeps across sessions: add, search, list, forget"
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")


def add_arguments(sub) -> None:
    """The memory verbs and their options."""
    verbs = sub.add_subparsers(dest="verb", required=True)
    parser = verbs.add_parser("add", help="keep one memory", parents=[JSON])
    parser.add_argument("text")
    parser.add_argument("--type", default="semantic", help=f"{', '.join(TYPES)} (default semantic)")
    parser.add_argument("--tags", default="", help="comma separated, kept lowercase")
    parser.add_argument("--importance", type=float, default=0.5, help="0 to 1 (default 0.5)")
    parser.add_argument("--source", default="", help="where it came from")
    parser = verbs.add_parser("search", help="entries matching words, best first", parents=[JSON])
    parser.add_argument("query")
    parser.add_argument("--type")
    parser.add_argument("--tag")
    parser.add_argument("--limit", type=int, default=10, help="at most this many (default 10)")
    parser = verbs.add_parser("list", help="entries, newest first", parents=[JSON])
    parser.add_argument("--type")
    parser.add_argument("--limit", type=int, help="at most this many (all by default)")
    parser = verbs.add_parser("forget", help="remove one entry by id", parents=[JSON])
    parser.add_argument("id")


def run(args) -> int:
    """Run one verb; a refusal is raised and cli.py turns it into exit 1."""
    VERBS[args.verb](args, getattr(args, "json", False))
    return 0


def add(args, as_json: bool) -> None:
    """Keep one entry, appended to the store; its id is drawn so no entry has it."""
    text = args.text.strip()
    if not text:
        raise ValueError("the memory text is empty")
    _check_type(args.type)
    if not 0 <= args.importance <= 1:
        raise ValueError("importance must be from 0 to 1")
    path = _store(args)
    with store.locked(store.home(args)):
        path.parent.mkdir(parents=True, exist_ok=True)
        entry = {
            "id": _new_id(_load(path)),
            "text": text,
            "type": args.type,
            "tags": _tags(args.tags),
            "importance": args.importance,
            "source": args.source,
            "created": _stamp(),
        }
        with path.open("a", encoding="utf-8") as file:
            file.write(_record(entry) + "\n")
    print(_record(entry) if as_json else _show(entry))


def search(args, as_json: bool) -> None:
    """Entries matching the words of the query, best first: more words hit, then importance."""
    _check_type(args.type)
    words = args.query.lower().split()
    if not words:
        raise ValueError("the search query is empty")
    found = []
    for entry in _selected(_load(_store(args)), args.type, args.tag):
        score = sum(1 for word in words if word in entry["text"].lower())
        if score:
            found.append((score, entry))
    found.sort(key=lambda pair: (-pair[0], -pair[1]["importance"], pair[1]["id"]))
    _entries(_limited([entry for _, entry in found], args.limit), as_json)


def listing(args, as_json: bool) -> None:
    """Entries, newest first, as they were written."""
    _check_type(args.type)
    found = _selected(_load(_store(args)), args.type, None)
    _entries(_limited(found[::-1], args.limit), as_json)


def forget(args, as_json: bool) -> None:
    """Remove one entry: the first whose id is args.id or starts with it.

    One row goes, never every row that shares an id: a duplicated id is reported on
    the line, and a prefix matching different ids is refused as ambiguous.
    """
    if not args.id:
        raise ValueError("the memory id is empty")
    path = _store(args)
    with store.locked(store.home(args)):
        found = _load(path)
        matches = [index for index, entry in enumerate(found) if entry["id"].startswith(args.id)]
        if not matches:
            raise ValueError(f"no memory with id {args.id!r}")
        ids = {found[index]["id"] for index in matches}
        if len(ids) > 1:
            raise ValueError(f"{args.id} is ambiguous: {', '.join(sorted(ids))}")
        index = matches[0]
        _save(path, found[:index] + found[index + 1 :])
        left = len(matches) - 1
    removed = found[index]["id"]
    data = {"id": removed, "forgotten": True}
    if left:
        data["remaining"] = left
    note = f" (one of {len(matches)}, {left} left with that id)" if left else ""
    print(_record(data) if as_json else f"forgot {removed}{note}")


VERBS = {"add": add, "search": search, "list": listing, "forget": forget}


def _store(args) -> Path:
    """The one memory file: <home>/braid/memory/entries.jsonl, the home as store.home resolves it."""
    return store.home(args) / "braid" / "memory" / "entries.jsonl"


def _load(path: Path) -> list[dict]:
    """Every entry in the store, in file order; a line that is not one is skipped."""
    if not path.is_file():
        return []
    found = []
    for line in path.read_text(encoding="utf-8").splitlines():
        try:
            raw = json.loads(line) if line.strip() else None
        except ValueError:
            continue
        if (row := _entry(raw)) is not None:
            found.append(row)
    return found


def _save(path: Path, entries: list[dict]) -> None:
    """Replace the store in one step, so a failure never leaves it half written."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as file:
        for entry in entries:
            file.write(_record(entry) + "\n")
        name = file.name
    os.replace(name, path)


def _entry(raw: object) -> dict | None:
    """One stored line as an entry, or None when it is not one: a torn or hand-edited line is skipped."""
    if not isinstance(raw, dict) or not isinstance(raw.get("id"), str) or not isinstance(raw.get("text"), str):
        return None
    if not raw["id"] or not raw["text"] or raw.get("type") not in TYPES:
        return None
    tags, importance = raw.get("tags", []), raw.get("importance", 0.5)
    if not isinstance(tags, list) or not all(isinstance(tag, str) for tag in tags):
        return None
    if not isinstance(importance, (int, float)) or isinstance(importance, bool) or not 0 <= importance <= 1:
        return None
    return {**raw, "tags": tags, "importance": importance, "source": str(raw.get("source") or ""), "created": str(raw.get("created") or "")}


def _selected(entries: list[dict], kind: str | None, tag: str | None) -> list[dict]:
    """Entries of a type and carrying a tag; None takes all."""
    return [
        entry for entry in entries
        if (kind is None or entry["type"] == kind) and (tag is None or tag.lower() in entry["tags"])
    ]


def _limited(entries: list[dict], limit: int | None) -> list[dict]:
    """The first `limit` entries; a limit below one is refused rather than slicing from the end."""
    if limit is None:
        return entries
    if limit < 1:
        raise ValueError("limit must be 1 or more")
    return entries[:limit]


def _new_id(entries: list[dict]) -> str:
    """An id no entry in the store has: 12 hex characters, drawn again on the unlikely collision."""
    taken = {entry["id"] for entry in entries}
    for _ in range(10):
        candidate = secrets.token_hex(6)
        if candidate not in taken:
            return candidate
    raise ValueError("could not draw a memory id that the store does not have")


def _check_type(kind: str | None) -> None:
    """Refuse a type that is not one of the three."""
    if kind is not None and kind not in TYPES:
        raise ValueError(f"unknown type {kind!r}: use one of {', '.join(TYPES)}")


def _tags(text: str) -> list[str]:
    """Tags from a comma separated list: lowercase, no blanks, no repeats."""
    tags = []
    for tag in text.split(","):
        tag = tag.strip().lower()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def _stamp() -> str:
    """Now in UTC, in a form that sorts as text."""
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _record(value) -> str:
    """One value as a JSON line."""
    return json.dumps(value, ensure_ascii=False)


def _show(entry: dict) -> str:
    """One entry as a line: id, type, text, and its tags."""
    tags = f"  [{','.join(entry['tags'])}]" if entry["tags"] else ""
    return f"{entry['id']}  {entry['type']}  {' '.join(entry['text'].split())}{tags}"


def _entries(entries: list[dict], as_json: bool) -> None:
    """Write entries: one JSON object, or one line each."""
    if as_json:
        print(_record({"entries": entries}))
    else:
        for entry in entries:
            print(_show(entry))
