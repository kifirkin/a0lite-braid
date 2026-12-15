"""Workers: a0lite turns started for a brief, and the registry of them.

A worker is one a0lite process of its own, launched with its brief and detached, so it goes on
after the command that started it: `braid workers start w1 --brief brief.md --cwd dir`. With
`--worktree dir` it first gets a git worktree of its own (braid/worktrees.py) and works in that.
The registry, `A0LITE_HOME/braid/workers.json`, is an object by worker id: what was started,
where, and how it ended. `check` reads the process; `close` ends it, and with `--merge` merges
its branch back into the repository and removes its worktree.

Every command prints plain text, or one JSON object with `--json`.
"""

import argparse
import json
import os
import re
import signal
import subprocess
import time
from pathlib import Path

from braid import launch, store, worktrees

HELP = "Start, list, check and close the a0lite workers of briefs"
ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9._-]*")
TERM_GRACE = 5.0  # seconds a closed worker has to end before it is killed
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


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


def pid_started(pid) -> str | None:
    """When the process with this pid started, as ps prints it; None when no such process runs."""
    if not isinstance(pid, int) or pid <= 0:
        return None
    try:
        done = subprocess.run(["ps", "-p", str(pid), "-o", "lstart="], capture_output=True, text=True)
    except OSError:
        return None
    if done.returncode != 0:
        return None
    return done.stdout.strip() or None


def running(pid) -> bool:
    """Whether any process has this pid now, whoever it is."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def alive(pid, started: str | None = None) -> bool:
    """Whether the process with this pid is the one a row recorded: it runs, and it started at that time.

    A pid is not an identity: the system reuses them, so a row that recorded one is only
    alive while the process that carries it now started when the worker did. A row with no
    recorded start time has nothing to match, so it is not alive for signalling.
    """
    return running(pid) and started is not None and pid_started(pid) == started


def held(worker: dict) -> bool:
    """Whether a row still holds its id: its process is alive, or it is an old row whose running pid cannot be checked."""
    return alive(worker.get("pid"), worker.get("pidStarted")) or (
        not worker.get("pidStarted") and running(worker.get("pid"))
    )


def find(id: str, home: Path) -> dict:
    worker = read(home).get(id)
    if not worker:
        raise LookupError(f"No worker {id}")
    return worker


def start(
    id: str,
    brief: str,
    cwd: str | None,
    branch: str | None,
    home: Path,
    worktree: str | None = None,
    base: str | None = None,
    repo: str | None = None,
) -> dict:
    """Launch an a0lite turn for the brief, detached, and record it as running.

    With a worktree, the tree is created first and the worker works in it: the recorded cwd is
    the tree, and --cwd is not needed. If the launch fails, the tree is removed again.
    """
    if not ID.fullmatch(id):
        raise ValueError("A worker id is letters, digits, dot, dash or underscore, and starts with a letter or digit")
    if cwd and worktree:
        raise ValueError("Give --cwd or --worktree, not both")
    if not cwd and not worktree:
        raise ValueError("Give --cwd, or --worktree for a tree of the worker's own")
    if (base or repo) and not worktree:
        raise ValueError("--base and --repo belong with --worktree")
    brief_path = Path(brief).expanduser().resolve()
    if not brief_path.is_file():
        raise FileNotFoundError(f"No brief at {brief_path}")
    text = brief_path.read_text(encoding="utf-8")
    if not text.strip():
        raise ValueError(f"The brief {brief_path} is empty")
    directory = None
    if cwd:
        directory = Path(cwd).expanduser().resolve()
        if not directory.is_dir():
            raise NotADirectoryError(f"No directory at {directory}")
    with store.locked(home):  # the whole admission: the check, the row write, and the launch between them
        workers = read(home)
        if (old := workers.get(id)) and held(old):
            raise ValueError(f"Worker {id} runs already, pid {old['pid']}")
        tree = None
        if worktree:
            repository = Path(repo).expanduser() if repo else Path.cwd()
            branch = branch or f"worker/{id}/{worktrees.slug(Path(worktree).name)}"
            tree = worktrees.create(repository, worktree, branch, base or "HEAD")
            directory = Path(tree["path"])
        log = home / "braid" / "workers" / f"{id}.log"
        env = launch.environment(home, {"BRAID_WORKER": id, "BRAID_WORKER_BRIEF": str(brief_path)})
        try:
            process = launch.start(text, directory, log, env)
        except (OSError, ValueError):  # a NUL byte or an oversized brief is a ValueError: argv cannot carry it
            if tree:
                worktrees.remove(repository, tree["path"], force=True)
                worktrees.git("branch", "-D", tree["branch"], cwd=repository)  # the tree was the branch's only user
            raise
        workers[id] = {
            "id": id,
            "pid": process.pid,
            "pidStarted": pid_started(process.pid),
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
    return [{**worker, "alive": alive(worker.get("pid"), worker.get("pidStarted"))} for worker in read(home).values()]


def check(id: str, home: Path) -> dict:
    worker = find(id, home)
    return {**worker, "alive": alive(worker.get("pid"), worker.get("pidStarted"))}


def stop(pid: int, started: str | None = None) -> None:
    """End a worker and what it started: its process group, asked first, then killed.

    The wait matches the process by its start time too, so a pid reused while the
    worker ends is not killed in its place.
    """
    try:
        group = os.getpgid(pid) == pid  # it was started as a session, so its group holds its own work too
        os.killpg(pid, signal.SIGTERM) if group else os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    except PermissionError as error:
        raise PermissionError(f"Cannot end the worker process {pid}: {error}") from None
    deadline = time.monotonic() + TERM_GRACE
    while time.monotonic() < deadline:
        if not alive(pid, started):
            return
        time.sleep(0.05)
    try:
        os.killpg(pid, signal.SIGKILL) if group else os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass


def repository(tree: Path) -> Path:
    """The repository a worktree belongs to: git lists the main tree first."""
    for line in worktrees.git("worktree", "list", "--porcelain", cwd=tree).splitlines():
        if line.startswith("worktree "):
            return Path(line.removeprefix("worktree ")).resolve()
    raise RuntimeError(f"{tree} is not a git worktree")


def merge_worker(worker: dict) -> dict:
    """Merge a closed worker's branch back into its repository, and remove its worktree.

    Returns the fields to record on the row: mergeSha and mergedAt on success, mergeRefused
    with the reason on refusal. A refusal changes nothing: the worktree and branch stay.
    """
    branch, tree = worker.get("branch"), worker.get("cwd")
    if not branch or not tree:
        return {"mergeRefused": "the worker has no branch or worktree to merge"}
    tree = Path(tree)
    if not tree.is_dir():
        return {"mergeRefused": f"the worktree {tree} is gone"}
    try:
        repo = repository(tree)
        if repo == tree.resolve():
            return {"mergeRefused": f"{tree} is the repository itself, not a worker's worktree"}
        base = worktrees.git("symbolic-ref", "--short", "HEAD", cwd=repo).strip()
        if base == branch:
            return {"mergeRefused": f"the branch {branch} is the one the repository has checked out"}
        if worktrees.git("status", "--porcelain", cwd=tree).strip():
            return {"mergeRefused": f"the worktree {tree} has uncommitted changes"}
        try:
            worktrees.git("merge-tree", "--write-tree", base, branch, cwd=repo)  # a conflict fails here, before the merge
        except RuntimeError as error:
            return {"mergeRefused": f"the branch {branch} does not merge cleanly into {base}: {error}"}
        worktrees.git("merge", "--no-edit", branch, cwd=repo)
    except RuntimeError as error:
        return {"mergeRefused": str(error)}
    merged = {"mergeSha": worktrees.git("rev-parse", "HEAD", cwd=repo).strip(), "mergedAt": now()}
    try:
        worktrees.remove(repo, tree)
    except (RuntimeError, LookupError, ValueError) as error:
        merged["worktreeError"] = str(error)
    return merged


def close(id: str, outcome: str | None, home: Path, merge: bool = False) -> dict:
    """End the worker if it still runs, and record how it ended.

    The row is read under the lock, the process is ended outside it (the wait for a
    process to end must not block the registry), then the row is read and written again
    under the lock, so two closes cannot lose each other's update.

    With merge, an ended worker's branch is merged into its repository and its worktree is
    removed. A refused merge is recorded in the row, not raised: the close happened anyway.
    """
    with store.locked(home):
        worker = _open(home, id)
    pid, started = worker.get("pid"), worker.get("pidStarted")
    if alive(pid, started):
        stop(pid, started)
    with store.locked(home):
        workers = read(home)
        worker = workers.get(id)
        if not worker:
            raise LookupError(f"No worker {id}")
        if worker.get("closedAt"):
            raise ValueError(f"Worker {id} is already closed: {worker.get('status')}")
        if running(pid) and not alive(pid, started):
            worker["pidStale"] = pid  # the pid belongs to another process now: it was not signalled
        worker["status"] = outcome or "closed"
        worker["closedAt"] = now()
        if merge:
            if alive(worker.get("pid"), worker.get("pidStarted")):  # the merge waits for the process to be gone
                worker["mergeRefused"] = "the worker process is still running"
            else:
                worker.update(merge_worker(worker))
        write(home, workers)
    return worker


def _open(home: Path, id: str) -> dict:
    """A worker's row that has not closed yet, or a refusal."""
    worker = read(home).get(id)
    if not worker:
        raise LookupError(f"No worker {id}")
    if worker.get("closedAt"):
        raise ValueError(f"Worker {id} is already closed: {worker.get('status')}")
    return worker


def show(worker: dict, args) -> None:
    if args.json:
        print(json.dumps(worker, ensure_ascii=False))
    elif worker.get("closedAt"):
        line = f"{worker['id']} closed: {worker['status']} at {worker['closedAt']}, pid {worker.get('pid') or '-'}"
        if worker.get("mergeSha"):
            line += f", merged {worker['mergeSha'][:12]}"
        if worker.get("mergeRefused"):
            line += f", merge refused: {worker['mergeRefused']}"
        if worker.get("worktreeError"):
            line += f", worktree kept: {worker['worktreeError']}"
        if worker.get("pidStale"):
            line += f", stale pid {worker['pidStale']} not signalled"
        print(line)
    else:
        print(f"{worker['id']} {'running' if worker.get('alive') else 'not running'}, pid {worker.get('pid') or '-'}")


def add_arguments(parser) -> None:
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="verb")
    start = verbs.add_parser("start", help="Start an a0lite worker on a brief", parents=[JSON])
    start.add_argument("id", help="The worker's name in the registry")
    start.add_argument("--brief", required=True, help="The brief file the worker works from")
    start.add_argument("--cwd", help="The directory the worker works in")
    start.add_argument("--branch", help="The branch it works on, recorded")
    start.add_argument("--worktree", help="Create a git worktree there and work in it instead of --cwd")
    start.add_argument("--base", help="The commit the worktree's branch starts from (default HEAD)")
    start.add_argument("--repo", help="The repository the worktree is added to (default: this directory's)")
    verbs.add_parser("list", help="List the workers", parents=[JSON])
    check = verbs.add_parser("check", help="Say whether a worker's process runs", parents=[JSON])
    check.add_argument("id")
    close = verbs.add_parser("close", help="End a worker and record how it ended", parents=[JSON])
    close.add_argument("id")
    close.add_argument("--outcome", help="What to record, such as completed, failed or stalled")
    close.add_argument("--merge", action="store_true", help="Merge its branch into the repository and remove its worktree")


def run(args) -> int:
    home_dir = store.home(args)
    if args.verb == "start":
        worker = start(args.id, args.brief, args.cwd, args.branch, home_dir, worktree=args.worktree, base=args.base, repo=args.repo)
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
        show(close(args.id, args.outcome, home_dir, merge=args.merge), args)
    return 0
