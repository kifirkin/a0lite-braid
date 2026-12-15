"""Timers: durable wake-ups, stored as one JSON file and delivered by the seat.

A timer is `{id, createdAt, dueAt, seconds, reason, tag, firedAt}` in
`$A0LITE_HOME/braid/timers.json`, with ISO UTC stamps. `set` adds one, `list`
and `due` read without the lock, and `cancel` and `fire` rewrite the file under
braid's one lock, so two writers never lose each other's timer. `due` is
non-mutating: the seat fires a timer after its message reaches the session.
"""

import argparse
import json
import os
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from braid import store

HELP = "durable timers that wake the seat: set, list, cancel, due, fire"
VERBS = ("set", "list", "cancel", "due", "fire")
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object or array")


def add_arguments(sub) -> None:
    """The timer verbs, their arguments and options."""
    verbs = sub.add_subparsers(dest="verb", required=True)
    set_parser = verbs.add_parser("set", help="add a timer that is due in this many seconds", parents=[JSON])
    set_parser.add_argument("seconds", type=int, help="seconds from now, 1 or more")
    set_parser.add_argument("reason", nargs="+", metavar="REASON", help="what to wake for")
    set_parser.add_argument("--tag", help="an optional label")
    list_parser = verbs.add_parser("list", help="pending timers, newest due first", parents=[JSON])
    list_parser.add_argument("--all", action="store_true", help="include fired timers")
    cancel_parser = verbs.add_parser("cancel", help="remove a pending timer", parents=[JSON])
    cancel_parser.add_argument("id")
    verbs.add_parser("due", help="the due, unfired timers as JSON lines", parents=[JSON])
    fire_parser = verbs.add_parser("fire", help="stamp a timer as fired", parents=[JSON])
    fire_parser.add_argument("id")


def run(args) -> int:
    """Run one verb; a refusal is raised and cli.py turns it into exit 1."""
    VERBS_HANDLERS[args.verb](args, getattr(args, "json", False))
    return 0


def file(home: Path) -> Path:
    """The timer store: one JSON file under the braid state."""
    return home / "braid" / "timers.json"


def now() -> str:
    """Now in UTC, in a form that sorts as text."""
    return stamp(datetime.now(timezone.utc))


def stamp(moment: datetime) -> str:
    """One UTC moment as an ISO stamp with milliseconds, so close timers keep their order."""
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def moment(text: str) -> datetime:
    """An ISO stamp as a UTC datetime; a malformed stamp is a refusal."""
    try:
        parsed = datetime.fromisoformat(text)
    except (TypeError, ValueError):
        raise ValueError(f"not an ISO time: {text!r}") from None
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=timezone.utc)
    return parsed.astimezone(timezone.utc)


def read(home: Path) -> list[dict]:
    """Every timer in the store, in file order; a store that is not one is refused."""
    path = file(home)
    if not path.is_file():
        return []
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"Invalid timer store: {path}") from None
    if not isinstance(raw, dict) or not isinstance(raw.get("timers"), list):
        raise ValueError(f"Invalid timer store: {path}")
    for entry in raw["timers"]:
        if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not isinstance(entry.get("reason"), str):
            raise ValueError(f"Invalid timer store: {path}")
        if not isinstance(entry.get("dueAt"), str):
            raise ValueError(f"Invalid timer store: {path}")
    return raw["timers"]


def write(home: Path, timers: list[dict]) -> None:
    """Save the store whole: a reader sees the old file or the new one, never half of it."""
    path = file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"timers": timers}, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def set_timer(home: Path, seconds: int, reason: str, tag: str | None = None) -> dict:
    """Add one timer due in `seconds`, and return it."""
    if isinstance(seconds, bool) or not isinstance(seconds, int) or seconds < 1:
        raise ValueError("seconds must be 1 or more")
    reason = reason.strip()
    if not reason:
        raise ValueError("the timer reason is empty")
    label = tag.strip() if isinstance(tag, str) and tag.strip() else None
    with store.locked(home):
        timers = read(home)
        created = datetime.now(timezone.utc)
        entry = {
            "id": new_id(timers),
            "createdAt": stamp(created),
            "dueAt": stamp(created + timedelta(seconds=seconds)),
            "seconds": seconds,
            "reason": reason,
            "tag": label,
            "firedAt": None,
        }
        timers.append(entry)
        write(home, timers)
    return entry


def pending(home: Path) -> list[dict]:
    """The unfired timers, newest due first, as `list` shows them."""
    found = [entry for entry in read(home) if not entry.get("firedAt")]
    return sorted(found, key=lambda entry: (moment(entry["dueAt"]), entry["id"]), reverse=True)


def listing(home: Path, include_fired: bool = False) -> list[dict]:
    """The timers, newest due first; with include_fired, fired ones stay in."""
    found = [entry for entry in read(home) if include_fired or not entry.get("firedAt")]
    return sorted(found, key=lambda entry: (moment(entry["dueAt"]), entry["id"]), reverse=True)


def due(home: Path) -> list[dict]:
    """The unfired timers whose due time has passed, earliest due first; reads only."""
    current = datetime.now(timezone.utc)
    found = []
    for entry in read(home):
        if entry.get("firedAt"):
            continue
        try:
            if moment(entry["dueAt"]) <= current:
                found.append(entry)
        except ValueError:
            raise ValueError(f"Invalid timer store: {file(home)}") from None
    return sorted(found, key=lambda entry: (moment(entry["dueAt"]), entry["id"]))


def cancel(home: Path, id: str) -> dict:
    """Remove one pending timer; a fired or unknown id is refused, and the timer comes back."""
    with store.locked(home):
        timers = read(home)
        index, entry = find(timers, id)
        if entry.get("firedAt"):
            raise ValueError(f"timer {entry['id']} is already fired at {entry['firedAt']}")
        removed = timers.pop(index)
        write(home, timers)
    return removed


def fire(home: Path, id: str) -> dict:
    """Stamp one timer as fired; firing it again is refused and leaves the stamp alone."""
    with store.locked(home):
        timers = read(home)
        index, entry = find(timers, id)
        if entry.get("firedAt"):
            raise ValueError(f"timer {entry['id']} is already fired at {entry['firedAt']}")
        stamped = {**entry, "firedAt": now()}
        timers[index] = stamped
        write(home, timers)
    return stamped


def find(timers: list[dict], id: str) -> tuple[int, dict]:
    """The one (index, timer) whose id is `id` or a unique prefix of it."""
    if not id:
        raise ValueError("the timer id is empty")
    exact = [(index, entry) for index, entry in enumerate(timers) if entry["id"] == id]
    matches = exact or [(index, entry) for index, entry in enumerate(timers) if entry["id"].startswith(id)]
    if not matches:
        raise ValueError(f"no timer with id {id!r}")
    ids = {entry["id"] for _, entry in matches}
    if len(ids) > 1:
        raise ValueError(f"{id} is ambiguous: {', '.join(sorted(ids))}")
    return matches[0]


def new_id(timers: list[dict]) -> str:
    """An id no timer in the store has: 12 hex characters, drawn again on the unlikely collision."""
    taken = {entry["id"] for entry in timers}
    for _ in range(10):
        candidate = secrets.token_hex(6)
        if candidate not in taken:
            return candidate
    raise ValueError("could not draw a timer id that the store does not have")


def set_verb(args, as_json: bool) -> None:
    entry = set_timer(store.home(args), args.seconds, " ".join(args.reason), args.tag)
    print(json.dumps(entry, ensure_ascii=False) if as_json else line(entry))


def list_verb(args, as_json: bool) -> None:
    found = listing(store.home(args), include_fired=args.all)
    if as_json:
        print(json.dumps({"timers": found}, ensure_ascii=False))
    else:
        for entry in found:
            print(line(entry))


def cancel_verb(args, as_json: bool) -> None:
    removed = cancel(store.home(args), args.id)
    print(json.dumps(removed, ensure_ascii=False) if as_json else f"cancelled {removed['id']}")


def due_verb(args, as_json: bool) -> None:
    found = due(store.home(args))
    if as_json:
        print(json.dumps(found, ensure_ascii=False))
    else:
        for entry in found:
            print(json.dumps(entry, ensure_ascii=False))


def fire_verb(args, as_json: bool) -> None:
    stamped = fire(store.home(args), args.id)
    print(json.dumps(stamped, ensure_ascii=False) if as_json else f"fired {stamped['id']} at {stamped['firedAt']}")


VERBS_HANDLERS = {"set": set_verb, "list": list_verb, "cancel": cancel_verb, "due": due_verb, "fire": fire_verb}


def line(entry: dict) -> str:
    """One timer as one line: id, due time, duration, tag and reason."""
    parts = [entry["id"], f"due {entry['dueAt']}", f"{entry.get('seconds', 0)}s"]
    if entry.get("tag"):
        parts.append(f"#{entry['tag']}")
    text = "  ".join(parts) + f"  {entry['reason']}"
    if entry.get("firedAt"):
        text += f"  [fired {entry['firedAt']}]"
    return text
