"""The journal: entries with a local timestamp and an id, one JSONL file per day.

An entry is one line of `$A0LITE_HOME/braid/journal/YYYY-MM-DD.jsonl`: id, ts,
text, tags, cwd and project. `add` appends, `list` and `search` read back,
`show` and `rm` find one by id or a unique prefix of it. The root is the
a0lite home: `--home` or `A0LITE_HOME`, else `core.paths.HOME` when a0lite's
core is importable, else `~/.a0lite`.
"""

import json
import os
import sys
import uuid
from datetime import datetime
from pathlib import Path

from braid import store

HELP = "entries with a timestamp and an id: add (default), list, search, show, rm"
VERBS = ("add", "list", "search", "show", "rm")


def add_arguments(sub) -> None:
    """The journal verbs, their arguments and options."""
    sub.add_argument("words", nargs="*", metavar="VERB ARGS", help="a verb and its arguments; without a verb the words are the text to add")
    sub.add_argument("--tag", action="append", default=[], metavar="TAG", help="tag the entry (repeatable)")
    sub.add_argument("--date", metavar="DAY", help="the day to list, YYYY-MM-DD (default today)")
    sub.add_argument("--limit", type=int, metavar="N", help="keep the newest N")


def run(args) -> int:
    words = list(args.words)
    verb, rest = (words[0], words[1:]) if words and words[0] in VERBS else ("add", words)
    home = _home(args)
    root = _root(home)
    if verb == "add":
        with store.locked(home):
            entry = _add(root, _text(rest, "text"), args.tag)
        data, lines = {"ok": True, "entry": entry}, [_line(entry)]
    elif verb == "list":
        if rest:
            raise ValueError(f"list takes no arguments: {' '.join(rest)}")
        day = args.date or _today()
        if args.date:
            _check_day(day)
        entries = _limited(_newest(_entries(root, day)), args.limit)
        data, lines = {"ok": True, "date": day, "entries": entries}, [_line(entry) for entry in entries]
    elif verb == "search":
        query = _text(rest, "query")
        entries = _limited([entry for entry in _newest(_entries(root)) if query.lower() in entry["text"].lower()], args.limit)
        data, lines = {"ok": True, "query": query, "entries": entries}, [_line(entry) for entry in entries]
    elif verb == "show":
        entry = _find(root, _one(rest))[2]
        data, lines = {"ok": True, "entry": entry}, [_line(entry)]
    else:  # rm
        with store.locked(home):  # find and remove under one lock: the line index must not shift between them
            file, index, entry = _find(root, _one(rest))
            _remove(file, index)
        data, lines = {"ok": True, "removed": entry}, [_line(entry)]
    _print(args, data, lines)
    return 0


def _add(root: Path, text: str, tags) -> dict:
    """Append one entry to today's file and return it."""
    now = datetime.now().astimezone()
    entry = {
        "id": uuid.uuid4().hex[:12],
        "ts": now.isoformat(timespec="milliseconds"),
        "text": text,
        "tags": [tag for tag in tags if tag],
        "cwd": os.getcwd(),
    }
    if project := _project(Path(entry["cwd"])):
        entry["project"] = project
    file = root / f"{now:%Y-%m-%d}.jsonl"
    file.parent.mkdir(parents=True, exist_ok=True)
    with file.open("a", encoding="utf-8") as out:
        out.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def _rows(root: Path, day: str | None = None):
    """(file, line index, entry) of every entry, or of one day's, in file order; a line that is not an entry is skipped."""
    files = [root / f"{day}.jsonl"] if day else sorted(root.glob("*.jsonl"))
    for file in files:
        if not file.is_file():
            continue
        for index, line in enumerate(file.read_text(encoding="utf-8").splitlines()):
            try:
                entry = json.loads(line) if line.strip() else None
            except ValueError:
                continue
            if (
                isinstance(entry, dict)
                and isinstance(entry.get("id"), str)
                and isinstance(entry.get("text"), str)
                and isinstance(entry.get("ts"), str)
            ):
                yield file, index, entry


def _entries(root: Path, day: str | None = None) -> list[dict]:
    return [entry for _, _, entry in _rows(root, day)]


def _newest(entries: list[dict]) -> list[dict]:
    """Newest first: the store is append-only, so the last line written is the newest."""
    return list(reversed(entries))


def _limited(entries: list[dict], limit: int | None) -> list[dict]:
    if limit is None:
        return entries
    if limit < 1:
        raise ValueError("--limit must be 1 or more")
    return entries[:limit]


def _find(root: Path, prefix: str):
    """The one (file, index, entry) whose id starts with prefix; none or several is a refusal naming them."""
    matches = [row for row in _rows(root) if row[2]["id"].startswith(prefix)]
    if not matches:
        raise ValueError(f"no entry starts with {prefix}")
    if len({entry["id"] for _, _, entry in matches}) > 1:
        raise ValueError(f"{prefix} is ambiguous: {', '.join(sorted(entry['id'] for _, _, entry in matches))}")
    return matches[0]


def _remove(file: Path, index: int) -> None:
    """Rewrite the day's file without one line, through a temporary file."""
    lines = file.read_text(encoding="utf-8").splitlines()
    kept = lines[:index] + lines[index + 1 :]
    temporary = file.with_suffix(".tmp")
    temporary.write_text("".join(line + "\n" for line in kept), encoding="utf-8")
    os.replace(temporary, file)


def _home(args) -> Path:
    """The a0lite home: --home or A0LITE_HOME as store.home resolves it, else a0lite's own when core imports."""
    if getattr(args, "home", None) or os.environ.get("A0LITE_HOME"):
        return store.home(args)
    return _paths_home() or store.home(args)


def _root(home: Path) -> Path:
    """The journal directory under one a0lite home."""
    return home / "braid" / "journal"


def _paths_home() -> Path | None:
    """a0lite's own home when its core imports, else None."""
    _beside_a0lite()
    try:
        from core import paths
    except ModuleNotFoundError:
        return None
    return paths.HOME


def _beside_a0lite() -> None:
    """Put the a0lite source that lives beside this checkout on the path, so `core` imports."""
    try:
        import core  # noqa: F401  already inside a0lite: its launcher put itself on the path
    except ModuleNotFoundError:
        for parent in Path(__file__).resolve().parents:
            for source in (parent, parent / "a0lite", parent / "a0lite" / "a0lite"):
                if (source / "core" / "paths.py").is_file():
                    sys.path.insert(0, str(source))
                    return


def _project(folder: Path) -> str | None:
    for parent in (folder, *folder.parents):
        if (parent / ".git").exists():
            return parent.name
    return None


def _today() -> str:
    return datetime.now().astimezone().strftime("%Y-%m-%d")


def _check_day(day: str) -> None:
    try:
        if len(day) != 10:
            raise ValueError
        datetime.strptime(day, "%Y-%m-%d")
    except ValueError:
        raise ValueError(f"--date must be YYYY-MM-DD: {day}") from None


def _text(words, what: str) -> str:
    text = " ".join(words).strip()
    if not text:
        raise ValueError(f"the {what} is empty")
    return text


def _one(words) -> str:
    if len(words) != 1:
        raise ValueError(f"expected one id: {' '.join(words) or 'none given'}")
    return words[0]


def _line(entry: dict) -> str:
    """One entry as one line: local time, short id, text; a ts that is not a time is shown as it is."""
    try:
        stamp = datetime.fromisoformat(entry["ts"]).strftime("%Y-%m-%d %H:%M:%S")
    except ValueError:
        stamp = entry["ts"]
    return f"{stamp}  {entry['id'][:8]}  {' '.join(entry['text'].splitlines())}"


def _print(args, data: dict, lines: list[str]) -> None:
    if getattr(args, "json", False):
        print(json.dumps(data, ensure_ascii=False))
    else:
        for line in lines:
            print(line)
