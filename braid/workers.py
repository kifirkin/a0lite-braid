"""Workers: a0lite turns started for a brief, and the registry of them.

A worker is one a0lite process of its own, launched with its brief and detached, so it goes on
after the command that started it: `braid workers start w1 --brief brief.md --cwd dir`.
The registry, `A0LITE_HOME/braid/workers.json`, is an object by worker id: what was started,
where, and how it ended. `check` reads the process, `close` ends it.

Every command prints plain text, or one JSON object with `--json`.
"""

import json
import os
import re
import signal
import time
from pathlib import Path

from braid import launch

HELP = "Start, list, check and close the a0lite workers of briefs"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
TERM_GRACE = 5.0  # seconds a closed worker has to end before it is killed


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def home(args) -> Path:
    """The braid state: `--home`, else A0LITE_HOME, else ~/.a0lite."""
    return Path(args.home or os.environ.get("A0LITE_HOME") or Path.home() / ".a0lite").expanduser().absolute()


def file(home: Path) -> Path:
    return home / "braid" / "workers.json"


def read(home: Path) -> dict:
    """The registry by worker id, empty when nothing was started yet."""
    path = file(home)
    if not path.is_file():
        return {}
    workers = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(workers, dict) or not all(isinstance(worker, dict) for worker in workers.values()):
        raise ValueError(f"Invalid worker registry: {path}")
    return workers


def write(home: Path, workers: dict) -> None:
    """Save the registry whole: a reader sees the old file or the new one, never half of it."""
    path = file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(workers, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def alive(pid) -> bool:
    """Whether a process with this pid runs. One of another user counts: it cannot be signalled, and it is not gone."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def find(id: str, home: Path) -> dict:
    worker = read(home).get(id)
    if not worker:
        raise LookupError(f"No worker {id}")
    return worker


def start(id: str, brief: str, cwd: str, branch: str | None, home: Path) -> dict:
    """Launch an a0lite turn for the brief, detached, and record it as running."""
    if not ID.fullmatch(id):
        raise ValueError("A worker id is letters, digits, dot, dash or underscore, and starts with a letter or digit")
    brief_path = Path(brief).expanduser().resolve()
    if not brief_path.is_file():
        raise FileNotFoundError(f"No brief at {brief_path}")
    text = brief_path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"The brief {brief_path} is empty")
    directory = Path(cwd).expanduser().resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"No directory at {directory}")
    workers = read(home)
    if (old := workers.get(id)) and alive(old.get("pid")):
        raise ValueError(f"Worker {id} runs already, pid {old['pid']}")
    log = home / "braid" / "workers" / f"{id}.log"
    env = launch.environment(home, {"BRAID_WORKER": id, "BRAID_WORKER_BRIEF": str(brief_path)})
    process = launch.start(text, directory, log, env)
    workers[id] = {
        "id": id,
        "pid": process.pid,
        "cwd": str(directory),
        "branch": branch,
        "brief": str(brief_path),
        "output": str(log),
        "startedAt": now(),
        "status": "running",
        "closedAt": None,
    }
    write(home, workers)
    return workers[id]


def listing(home: Path) -> list[dict]:
    """Every worker in the registry, with whether its process still runs."""
    return [{**worker, "alive": alive(worker.get("pid"))} for worker in read(home).values()]


def check(id: str, home: Path) -> dict:
    worker = find(id, home)
    return {**worker, "alive": alive(worker.get("pid"))}


def stop(pid: int) -> None:
    """End a worker and what it started: its process group, asked first, then killed."""
    try:
        group = os.getpgid(pid) == pid  # it was started as a session, so its group holds its own work too
        os.killpg(pid, signal.SIGTERM) if group else os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError as error:
        raise PermissionError(f"Cannot end the worker process {pid}: {error}") from None
    deadline = time.monotonic() + TERM_GRACE
    while time.monotonic() < deadline:
        if not alive(pid):
            return
        time.sleep(0.05)
    try:
        os.killpg(pid, signal.SIGKILL) if group else os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def close(id: str, outcome: str | None, home: Path) -> dict:
    """End the worker if it still runs, and record how it ended."""
    workers = read(home)
    worker = workers.get(id)
    if not worker:
        raise LookupError(f"No worker {id}")
    if worker.get("closedAt"):
        raise ValueError(f"Worker {id} is already closed: {worker.get('status')}")
    if alive(worker.get("pid")):
        stop(worker["pid"])
    worker["status"] = outcome or "closed"
    worker["closedAt"] = now()
    write(home, workers)
    return worker


def show(worker: dict, args) -> None:
    if args.json:
        print(json.dumps(worker, ensure_ascii=False))
    elif worker.get("closedAt"):
        print(f"{worker['id']} closed: {worker['status']} at {worker['closedAt']}, pid {worker.get('pid') or '-'}")
    else:
        print(f"{worker['id']} {'running' if worker.get('alive') else 'not running'}, pid {worker.get('pid') or '-'}")


def add_arguments(parser) -> None:
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="verb")
    start = verbs.add_parser("start", help="Start an a0lite worker on a brief")
    start.add_argument("id", help="The worker's name in the registry")
    start.add_argument("--brief", required=True, help="The brief file the worker works from")
    start.add_argument("--cwd", required=True, help="The directory the worker works in")
    start.add_argument("--branch", help="The branch it works on, recorded")
    verbs.add_parser("list", help="List the workers")
    check = verbs.add_parser("check", help="Say whether a worker's process runs")
    check.add_argument("id")
    close = verbs.add_parser("close", help="End a worker and record how it ended")
    close.add_argument("id")
    close.add_argument("--outcome", help="What to record, such as completed, failed or stalled")


def run(args) -> int:
    home_dir = home(args)
    if args.verb == "start":
        worker = start(args.id, args.brief, args.cwd, args.branch, home_dir)
        if args.json:
            print(json.dumps(worker, ensure_ascii=False))
        else:
            print(f"{worker['id']} started, pid {worker['pid']}, log {worker['output']}")
    elif args.verb == "list":
        workers = listing(home_dir)
        if args.json:
            print(json.dumps({worker["id"]: worker for worker in workers}, ensure_ascii=False))
        elif not workers:
            print("No workers")
        else:
            for worker in workers:
                show(worker, args)
    elif args.verb == "check":
        show(check(args.id, home_dir), args)
    elif args.verb == "close":
        show(close(args.id, args.outcome, home_dir), args)
    return 0
