"""The seat: one resident a0lite session, kept alive and woken on timers.

A supervisor process runs `a0lite` under a pty, discovers its session socket at
`$A0LITE_HOME/sessions/<chat>.sock`, resumes the same chat when the child exits, and
delivers due timers and queued messages as `a0lite --session=<chat> message` calls.
State is `$A0LITE_HOME/braid/seat.json`, events `seat-events.jsonl`, and the child's
terminal output `seat.log`, drained by a thread so a full pty never blocks the child.
"""

import argparse
import contextlib
import fcntl
import json
import os
import pty
import signal
import socket
import struct
import subprocess
import sys
import termios
import threading
import time
from pathlib import Path

from braid import launch, store, timer

HELP = "Keep one resident a0lite session alive and wake it on timers: start, run, status, stop, say, transcript"
VERBS = ("start", "run", "status", "stop", "say", "transcript")
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")

POLL = 1.0  # seconds between supervisor loop passes
TERM_GRACE = 5.0  # seconds a child or supervisor has to end after SIGTERM
START_TIMEOUT = 30.0  # seconds `seat start` waits for the session socket
SOCKET_TIMEOUT = 30.0  # seconds a live child may take to listen before it is replaced
MESSAGE_TIMEOUT = 30  # seconds `a0lite --session=<chat> message` may take
STOP_WAIT = 35.0  # seconds `seat stop` waits for the supervisor
BACKOFF_CAP = 60.0  # seconds between restarts after repeated fast exits
STABLE_ALIVE = 300.0  # seconds alive after which the restart backoff starts over
ROWS, COLUMNS = 40, 120


def add_arguments(parser) -> None:
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="verb")
    for verb, help_text in (
        ("start", "start the supervisor in the background and wait for the session"),
        ("run", "run the supervisor loop in the foreground"),
    ):
        sub = verbs.add_parser(verb, help=help_text, parents=[JSON])
        sub.add_argument("--project", help="the project directory the seat runs in (default: this directory)")
    verbs.add_parser("status", help="report the supervisor, child, chat, timers and last event", parents=[JSON])
    verbs.add_parser("stop", help="SIGTERM the supervisor and its session, and report", parents=[JSON])
    say = verbs.add_parser("say", help="send a message into the session, or queue it in seat.json", parents=[JSON])
    say.add_argument("text", nargs="+", metavar="TEXT")
    transcript = verbs.add_parser("transcript", help="print the conversation of the live session", parents=[JSON])
    transcript.add_argument("--limit", type=int, metavar="N", help="print only the newest N lines")


def run(args) -> int:
    as_json = getattr(args, "json", False)
    home = store.home(args)
    if args.verb == "start":
        data = start(home, project(args))
        print(json.dumps(data, ensure_ascii=False) if as_json else status_text(data))
    elif args.verb == "run":
        return supervise(home, project(args))
    elif args.verb == "status":
        data = status_dict(home)
        print(json.dumps(data, ensure_ascii=False) if as_json else status_text(data))
    elif args.verb == "stop":
        data = stop(home)
        if as_json:
            print(json.dumps(data, ensure_ascii=False))
        else:
            print(f"seat stopped, supervisor pid {data['stopped']}, chat {data['chat'] or '-'}")
    elif args.verb == "say":
        data = say(home, " ".join(args.text))
        if as_json:
            print(json.dumps(data, ensure_ascii=False))
        elif data["sent"]:
            print(f"sent to chat {data['chat']}")
        else:
            print(f"queued ({data['pending']} pending)")
    elif args.verb == "transcript":
        text = transcript(home, args.limit)
        if as_json:
            print(json.dumps({"transcript": text}, ensure_ascii=False))
        else:
            print(text, end="" if text.endswith("\n") or not text else "\n")
    return 0


def project(args) -> Path:
    """The project directory from --project, else this directory."""
    folder = Path(args.project).expanduser() if getattr(args, "project", None) else Path.cwd()
    folder = folder.resolve()
    if not folder.is_dir():
        raise NotADirectoryError(f"No directory at {folder}")
    return folder


def state_file(home: Path) -> Path:
    return Path(home) / "braid" / "seat.json"


def events_file(home: Path) -> Path:
    return Path(home) / "braid" / "seat-events.jsonl"


def log_file(home: Path) -> Path:
    return Path(home) / "braid" / "seat.log"


def socket_file(home: Path, chat: str) -> Path:
    return Path(home) / "sessions" / f"{chat}.sock"


def read_state(home: Path) -> dict:
    """The seat state, empty when the seat was never started; a broken file is refused."""
    path = state_file(home)
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raise ValueError(f"Invalid seat state: {path}") from None
    if not isinstance(data, dict):
        raise ValueError(f"Invalid seat state: {path}")
    return data


def write_state(home: Path, state: dict) -> None:
    """Save the seat state whole: a reader sees the old file or the new one, never half of it."""
    path = state_file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(state, indent=2) + "\n", encoding="utf-8")
    os.replace(temporary, path)


def update_state(home: Path, **changes) -> dict:
    """Apply fields to the latest state under the lock, so a concurrent queue is not lost."""
    with store.locked(home):
        state = read_state(home)
        state.update(changes)
        write_state(home, state)
    return state


def event(home: Path, name: str, **fields) -> dict:
    """Append one event line to seat-events.jsonl."""
    record = {"ts": timer.now(), "event": name, **fields}
    path = events_file(home)
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8") as out:
        out.write(json.dumps(record, ensure_ascii=False) + "\n")
    return record


def last_event(home: Path) -> dict | None:
    """The newest readable event line, or None."""
    path = events_file(home)
    if not path.is_file():
        return None
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except OSError:
        return None
    for line in reversed(lines):
        try:
            record = json.loads(line) if line.strip() else None
        except ValueError:
            continue
        if isinstance(record, dict):
            return record
    return None


def alive(pid) -> bool:
    """Whether a process has this pid now."""
    if isinstance(pid, bool) or not isinstance(pid, int) or pid <= 0:
        return False
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def terminate_pid(pid, grace: float = TERM_GRACE) -> None:
    """Ask a process to end, then kill it if it outlives the grace."""
    if not alive(pid):
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and alive(pid):
        time.sleep(0.05)
    if not alive(pid):
        return
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + grace
    while time.monotonic() < deadline and alive(pid):
        time.sleep(0.05)


def socket_live(home: Path, chat: str | None) -> bool:
    """Whether a session answers under this chat id now."""
    if not isinstance(chat, str) or not chat:
        return False
    path = socket_file(home, chat)
    if not path.exists():
        return False
    with socket.socket(socket.AF_UNIX) as probe:
        try:
            probe.connect(str(path))
            return True
        except OSError:
            return False


def chat_saved(home: Path, chat: str | None) -> bool:
    """Whether a chat has a saved conversation that `a0lite resume <chat>` can load."""
    return isinstance(chat, str) and bool(chat) and (Path(home) / "chats" / chat / "meta.json").is_file()


def deliver(home: Path, project: Path, chat: str, text: str) -> bool:
    """Send one message into the session the way a shell does; True when a0lite exits 0."""
    argv = [*launch.binary(), f"--session={chat}", "message", text]
    try:
        done = subprocess.run(
            argv,
            cwd=str(project),
            env=launch.environment(home),
            capture_output=True,
            text=True,
            timeout=MESSAGE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError):
        return False
    return done.returncode == 0


def queue(home: Path, text: str) -> int:
    """Append a message to the pending list in seat.json; the number pending after it."""
    message = text.strip()
    if not message:
        raise ValueError("the message is empty")
    with store.locked(home):
        state = read_state(home)
        pending = state.get("pending")
        if not isinstance(pending, list):
            pending = []
        pending.append(message)
        state["pending"] = pending
        write_state(home, state)
    return len(pending)


def pending_count(home: Path) -> int:
    pending = read_state(home).get("pending")
    return len(pending) if isinstance(pending, list) else 0


def say(home: Path, text: str) -> dict:
    """Send into the live socket, else queue in seat.json for the supervisor to deliver."""
    message = text.strip()
    if not message:
        raise ValueError("the message is empty")
    state = read_state(home)
    chat, project_dir = state.get("chat"), state.get("project")
    if chat and project_dir and socket_live(home, chat) and deliver(home, Path(project_dir), chat, message):
        event(home, "message-sent", chat=chat, text=message)
        return {"sent": True, "queued": False, "chat": chat, "pending": pending_count(home)}
    count = queue(home, message)
    return {"sent": False, "queued": True, "chat": chat, "pending": count}


@contextlib.contextmanager
def home_lock(home: Path):
    """The lock a0lite takes on its home directory while it edits trust.json."""
    home = Path(home)
    home.mkdir(parents=True, exist_ok=True)
    handle = os.open(home, os.O_RDONLY)
    try:
        fcntl.flock(handle, fcntl.LOCK_EX)
        yield
    finally:
        os.close(handle)


def project_chain(project: Path, home: Path) -> list[Path]:
    """The project folders a0lite asks about: the same rule as core.paths.projects."""
    user_home = Path.home()
    home = Path(home).absolute()
    project = Path(project).resolve()
    return [
        directory
        for directory in (project, *project.parents)
        if (directory / "AGENTS.md").is_file()
        or ((directory / ".a0lite") != home and (directory / ".a0lite").is_dir())
        or (directory != user_home and (directory / ".agents" / "skills").is_dir())
    ]


def trust_chain(home: Path, project: Path) -> list[Path]:
    """Write true in trust.json for every project folder a0lite would ask about and has no answer for."""
    folders = project_chain(project, home)
    if not folders:
        return []
    path = Path(home) / "trust.json"
    with home_lock(home):
        try:
            known = json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}
        except (OSError, ValueError):
            known = {}
        if not isinstance(known, dict):
            known = {}
        added = []
        for folder in folders:
            key = str(folder)
            if known.get(key) is None:
                known[key] = True
                added.append(folder)
        if added:
            temporary = path.with_name(path.name + ".tmp")
            temporary.write_text(json.dumps(known, indent=2) + "\n", encoding="utf-8")
            os.replace(temporary, path)
    return added


def sockets(home: Path) -> set[str]:
    folder = Path(home) / "sessions"
    if not folder.is_dir():
        return set()
    return {path.stem for path in folder.glob("*.sock")}


def new_socket(home: Path, before: set[str]) -> str | None:
    """A session socket that did not exist before the child was spawned and answers now."""
    folder = Path(home) / "sessions"
    if not folder.is_dir():
        return None
    for path in sorted(folder.glob("*.sock")):
        chat = path.stem
        if chat.isalnum() and chat not in before and socket_live(home, chat):
            return chat
    return None


def _drain(master: int, log: Path) -> threading.Thread:
    """Copy the child's pty output into seat.log, binary as it comes, so the pty never blocks it."""

    def pump() -> None:
        try:
            output = log.open("ab", buffering=0)
        except OSError:
            output = None
        try:
            while True:
                try:
                    chunk = os.read(master, 65536)
                except OSError:
                    break
                if not chunk:
                    break
                if output is not None:
                    try:
                        output.write(chunk)
                    except OSError:
                        break
        finally:
            if output is not None:
                try:
                    output.close()
                except OSError:
                    pass

    thread = threading.Thread(target=pump, name="seat-pty", daemon=True)
    thread.start()
    return thread


def spawn(home: Path, project: Path, chat: str | None, resume: bool) -> tuple[subprocess.Popen, int, threading.Thread, set[str]]:
    """Start one a0lite child under a pty and a thread draining its output to seat.log."""
    argv = [*launch.binary(), "resume", chat] if resume else list(launch.binary())
    before = set() if resume else sockets(home)
    master, slave = pty.openpty()
    try:
        fcntl.ioctl(master, termios.TIOCSWINSZ, struct.pack("HHHH", ROWS, COLUMNS, 0, 0))
        proc = subprocess.Popen(
            argv,
            cwd=str(project),
            env=launch.environment(home),
            stdin=slave,
            stdout=slave,
            stderr=slave,
            start_new_session=True,
            close_fds=True,
        )
    except BaseException:
        os.close(master)
        os.close(slave)
        raise
    os.close(slave)
    log = log_file(home)
    log.parent.mkdir(parents=True, exist_ok=True)
    return proc, master, _drain(master, log), before


def stop_child(proc: subprocess.Popen | None, master: int | None, reader: threading.Thread | None) -> None:
    """End the child (SIGTERM then kill), finish its pty drain, and close the master."""
    if proc is not None and proc.poll() is None:
        try:
            proc.terminate()
        except ProcessLookupError:
            pass
        try:
            proc.wait(timeout=TERM_GRACE)
        except subprocess.TimeoutExpired:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
            try:
                proc.wait(timeout=TERM_GRACE)
            except subprocess.TimeoutExpired:
                pass
    if reader is not None:
        reader.join(timeout=1.0)
    if master is not None:
        try:
            os.close(master)
        except OSError:
            pass


def drain_pending(home: Path, project: Path, chat: str, stopping: threading.Event) -> None:
    """Deliver queued `seat say` messages in order while the socket answers."""
    while not stopping.is_set():
        state = read_state(home)
        pending = state.get("pending") if isinstance(state.get("pending"), list) else []
        if not pending:
            return
        text = pending[0]
        if not isinstance(text, str):
            with store.locked(home):
                current = read_state(home)
                items = current.get("pending")
                current["pending"] = [item for item in items if isinstance(item, str)] if isinstance(items, list) else []
                write_state(home, current)
            continue
        if not deliver(home, project, chat, text):
            return
        with store.locked(home):
            current = read_state(home)
            items = current.get("pending") if isinstance(current.get("pending"), list) else []
            if items and items[0] == text:
                items = items[1:]
            current["pending"] = items
            write_state(home, current)
        event(home, "message-sent", chat=chat, text=text)


def supervise(home: Path, project_dir: Path) -> int:
    """The supervisor loop: keep one a0lite child alive, resume it, and deliver timers and messages."""
    home = Path(home)
    project_dir = Path(project_dir).resolve()
    stopping = threading.Event()

    def request_stop(signum, frame):
        stopping.set()

    signal.signal(signal.SIGTERM, request_stop)
    signal.signal(signal.SIGINT, request_stop)

    added = trust_chain(home, project_dir)
    if added:
        print(f"trusted: {', '.join(str(folder) for folder in added)}", flush=True)

    with store.locked(home):
        existing = read_state(home)
        supervisor = existing.get("supervisorPid")
        if alive(supervisor) and supervisor != os.getpid():
            raise ValueError(f"the seat supervisor is already running, pid {supervisor}")
        pending = existing.get("pending") if isinstance(existing.get("pending"), list) else []
        previous_chat = existing.get("chat")
        chat = previous_chat if chat_saved(home, previous_chat) else None
        write_state(
            home,
            {
                "supervisorPid": os.getpid(),
                "project": str(project_dir),
                "chat": chat,
                "childPid": None,
                "startedAt": timer.now(),
                "restarts": 0,
                "lastExit": None,
                "pending": pending,
            },
        )

    restarts = 0
    proc = None
    master = None
    reader = None
    child_chat: str | None = None
    before: set[str] = set()
    resume_mode = False
    spawned_at = 0.0
    alive_since = 0.0
    failures = 0
    started_logged = False
    chat_was_live = False
    notice: str | None = None

    try:
        while not stopping.is_set():
            if proc is None:
                resume = bool(chat and chat_saved(home, chat))
                if not resume and chat:
                    chat = None
                    update_state(home, chat=None)
                try:
                    proc, master, reader, before = spawn(home, project_dir, chat, resume)
                except OSError as error:
                    event(home, "exited", code=None, error=str(error))
                    delay = min(BACKOFF_CAP, 2**failures)
                    failures += 1
                    if stopping.wait(delay):
                        break
                    continue
                spawned_at = alive_since = time.monotonic()
                child_chat = chat if resume else None
                resume_mode = resume
                started_logged = False
                chat_was_live = False
                update_state(home, childPid=proc.pid)

            code = proc.poll()
            if code is not None:
                exited_chat = child_chat
                event(home, "exited", code=code, pid=proc.pid, chat=exited_chat)
                stop_child(proc, master, reader)
                proc = master = reader = None
                if exited_chat:
                    socket_file(home, exited_chat).unlink(missing_ok=True)
                if time.monotonic() - alive_since >= STABLE_ALIVE:
                    failures = 0
                delay = min(BACKOFF_CAP, 2**failures)
                failures += 1
                update_state(home, childPid=None, lastExit=code)
                notice = (
                    f"[braid seat] restarted after exit {code}; check the journal and scratchpad"
                    if chat_was_live
                    else None
                )
                if stopping.wait(delay):
                    break
                restarts += 1
                update_state(home, restarts=restarts)
                event(home, "restarted", restarts=restarts, lastExit=code, chat=exited_chat)
                continue

            if child_chat is None:
                found = new_socket(home, before)
                if found:
                    child_chat = chat = found
                    update_state(home, chat=chat)
            socket_ok = child_chat is not None and socket_live(home, child_chat)
            if socket_ok:
                chat_was_live = True
                if not started_logged:
                    event(home, "started", pid=proc.pid, chat=child_chat, mode="resume" if resume_mode else "fresh")
                    started_logged = True
                if notice:
                    if deliver(home, project_dir, child_chat, notice):
                        event(home, "message-sent", chat=child_chat, text=notice)
                        notice = None
                try:
                    due_now = timer.due(home)
                except ValueError as error:
                    print(f"timers: {error}", file=sys.stderr, flush=True)
                    due_now = []
                for entry in due_now:
                    if stopping.is_set():
                        break
                    text = f"[braid timer {entry['id']}] {entry['reason']}"
                    if not deliver(home, project_dir, child_chat, text):
                        continue  # still due: the next pass tries again
                    try:
                        timer.fire(home, entry["id"])
                    except ValueError:
                        pass  # fired meanwhile by another caller
                    else:
                        event(home, "timer-fired", id=entry["id"], chat=child_chat)
                drain_pending(home, project_dir, child_chat, stopping)
            elif time.monotonic() - spawned_at >= SOCKET_TIMEOUT:
                try:
                    proc.kill()
                except ProcessLookupError:
                    pass
                try:
                    proc.wait(timeout=TERM_GRACE)
                except subprocess.TimeoutExpired:
                    pass
                if stopping.wait(0.1):
                    break
                continue
            if stopping.wait(POLL):
                break
    finally:
        stop_child(proc, master, reader)
        if child_chat:
            try:
                socket_file(home, child_chat).unlink(missing_ok=True)
            except OSError:
                pass
        event(home, "stopped")
        with store.locked(home):
            state = read_state(home)
            state["supervisorPid"] = None
            state["childPid"] = None
            write_state(home, state)
    return 0


def start(home: Path, project_dir: Path) -> dict:
    """Start the supervisor detached and wait up to 30 s for the session socket."""
    home = Path(home)
    project_dir = Path(project_dir).resolve()
    package_root = str(Path(__file__).resolve().parents[1])
    with store.locked(home):
        state = read_state(home)
        supervisor = state.get("supervisorPid")
        if alive(supervisor):
            raise ValueError(f"the seat supervisor is already running, pid {supervisor}")
        if alive(state.get("childPid")):
            terminate_pid(state.get("childPid"))  # an orphan of a supervisor that died
        pending = state.get("pending") if isinstance(state.get("pending"), list) else []
        previous_chat = state.get("chat")
        chat = previous_chat if chat_saved(home, previous_chat) else None
        env = launch.environment(home)
        inherited = env.get("PYTHONPATH")
        env["PYTHONPATH"] = package_root + (os.pathsep + inherited if inherited else "")
        log = log_file(home)
        log.parent.mkdir(parents=True, exist_ok=True)
        argv = [sys.executable, "-m", "braid", "--home", str(home), "seat", "run", "--project", str(project_dir)]
        with log.open("ab") as output:
            proc = subprocess.Popen(
                argv,
                cwd=str(project_dir),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                close_fds=True,
            )
        write_state(
            home,
            {
                "supervisorPid": proc.pid,
                "project": str(project_dir),
                "chat": chat,
                "childPid": None,
                "startedAt": timer.now(),
                "restarts": 0,
                "lastExit": None,
                "pending": pending,
            },
        )
    deadline = time.monotonic() + START_TIMEOUT
    while time.monotonic() < deadline:
        try:
            current = read_state(home)
        except ValueError:
            current = {}
        session_chat = current.get("chat")
        if session_chat and socket_live(home, session_chat):
            return status_dict(home)
        if proc.poll() is not None:
            detail = ""
            if log.is_file():
                tail = log.read_text(encoding="utf-8", errors="replace").splitlines()[-5:]
                detail = (": " + " | ".join(tail))[-600:] if tail else ""
            raise RuntimeError(f"the seat supervisor exited before the session was up; see {log}{detail}")
        time.sleep(0.1)
    terminate_pid(proc.pid)
    try:
        proc.wait(timeout=TERM_GRACE)
    except subprocess.TimeoutExpired:
        pass
    raise TimeoutError(f"the seat session socket did not appear within {START_TIMEOUT:g}s; see {log}")


def stop(home: Path) -> dict:
    """SIGTERM the supervisor, wait for it and its child to end, and clear the state if needed."""
    home = Path(home)
    state = read_state(home)
    supervisor = state.get("supervisorPid")
    if not alive(supervisor):
        raise ValueError("the seat supervisor is not running")
    child_before = state.get("childPid")
    os.kill(supervisor, signal.SIGTERM)
    deadline = time.monotonic() + STOP_WAIT
    while time.monotonic() < deadline and alive(supervisor):
        time.sleep(0.05)
    forced = alive(supervisor)
    if forced:
        try:
            os.kill(supervisor, signal.SIGKILL)
        except ProcessLookupError:
            pass
        deadline = time.monotonic() + TERM_GRACE
        while time.monotonic() < deadline and alive(supervisor):
            time.sleep(0.05)
    after = read_state(home)
    for child in (after.get("childPid"), child_before):
        if alive(child):
            terminate_pid(child)
    chat = after.get("chat") or state.get("chat")
    if chat:
        socket_file(home, chat).unlink(missing_ok=True)
    clean = True
    with store.locked(home):
        current = read_state(home)
        if current.get("supervisorPid") == supervisor:
            clean = False
            current["supervisorPid"] = None
            current["childPid"] = None
            write_state(home, current)
    if not clean:
        event(home, "stopped")
    return {"stopped": supervisor, "chat": chat, "clean": clean and not forced}


def transcript(home: Path, limit: int | None = None) -> str:
    """The live session's conversation, as `a0lite --session=<chat> transcript` prints it."""
    home = Path(home)
    state = read_state(home)
    chat = state.get("chat")
    if not alive(state.get("supervisorPid")) or not chat or not socket_live(home, chat):
        raise ValueError("the seat is not running")
    if limit is not None and limit < 1:
        raise ValueError("--limit must be 1 or more")
    project_dir = state.get("project") or os.getcwd()
    argv = [*launch.binary(), f"--session={chat}", "transcript"]
    try:
        done = subprocess.run(
            argv,
            cwd=str(project_dir),
            env=launch.environment(home),
            capture_output=True,
            text=True,
            timeout=MESSAGE_TIMEOUT,
        )
    except (OSError, subprocess.SubprocessError) as error:
        raise RuntimeError(f"a0lite transcript did not answer: {error}") from None
    if done.returncode != 0:
        detail = (done.stderr or done.stdout).strip()
        raise RuntimeError(detail or f"a0lite transcript exited {done.returncode}")
    text = done.stdout
    if limit is not None:
        text = "".join(text.splitlines(keepends=True)[-limit:])
    return text


def status_dict(home: Path) -> dict:
    """The supervisor, child, chat, queue, timer count and last event, as `seat status` reports them."""
    home = Path(home)
    state = read_state(home)
    supervisor = state.get("supervisorPid")
    child = state.get("childPid")
    pending = state.get("pending")
    restarts = state.get("restarts")
    return {
        "running": alive(supervisor),
        "project": state.get("project"),
        "chat": state.get("chat"),
        "childPid": child,
        "childAlive": alive(child),
        "supervisorPid": supervisor,
        "startedAt": state.get("startedAt"),
        "restarts": restarts if isinstance(restarts, int) and not isinstance(restarts, bool) else 0,
        "lastExit": state.get("lastExit"),
        "pendingTimers": len(timer.pending(home)),
        "pendingMessages": len(pending) if isinstance(pending, list) else 0,
        "lastEvent": last_event(home),
    }


def status_text(data: dict) -> str:
    last = data.get("lastEvent")
    name = last.get("event") if isinstance(last, dict) else None
    return (
        f"seat {'running' if data['running'] else 'not running'}, chat {data['chat'] or '-'}, "
        f"child pid {data['childPid'] or '-'} ({'live' if data['childAlive'] else 'not live'}), "
        f"supervisor pid {data['supervisorPid'] or '-'}, restarts {data['restarts']}, "
        f"pending timers {data['pendingTimers']}, pending messages {data['pendingMessages']}, "
        f"last event {name or '-'}"
    )
