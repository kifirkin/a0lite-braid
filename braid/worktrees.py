"""Worktrees: one git working tree per worker, so two workers never edit one checkout.

A worktree is not a clone: it shares the repository's object store and has its own .git file
pointing back at it, so `git worktree add -b worker/<id>/<slug> <path> <base>` gives a worker an
isolated tree in a moment. `git worktree list --porcelain` reads the group, `git worktree remove
<path>` ends one. Starting a worker uses this: `braid workers start w1 --brief b.md --worktree dir`.

Every command prints plain text, or one JSON object with --json.
"""

import argparse
import json
import re
import subprocess
from pathlib import Path

HELP = "Create, list and remove the git worktrees of workers"
NOT_BRANCH = re.compile(r"[^A-Za-z0-9_-]+")
JSON = argparse.ArgumentParser(add_help=False)  # --json on every verb: the root flag must not be the only place
JSON.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")


def git(*args, cwd) -> str:
    """git in a directory: what it printed, or the reason it refused."""
    done = subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True)
    if done.returncode != 0:
        lines = (done.stderr or done.stdout).strip().splitlines()
        raise RuntimeError(f"git {' '.join(args)}: {lines[-1] if lines else done.returncode}")
    return done.stdout


def root(path) -> Path:
    """The repository a directory belongs to."""
    try:
        return Path(git("rev-parse", "--show-toplevel", cwd=path).strip())
    except RuntimeError:
        raise ValueError(f"No git repository at {path}") from None


def slug(name: str) -> str:
    """A branch-safe word from a path's name."""
    return NOT_BRANCH.sub("-", name).strip("-") or "worker"


def branch_name(branch: str) -> str:
    """The branch name, checked by git itself: it knows every rule for one."""
    done = subprocess.run(["git", "check-ref-format", "--branch", branch], capture_output=True, text=True)
    if done.returncode != 0:
        raise ValueError(f"Not a branch name: {branch!r}")
    return branch


def create(repository, path, branch: str, base: str = "HEAD") -> dict:
    """Add a worktree on a new branch from base, and say where it landed."""
    repository = root(repository)
    path = Path(path).expanduser().resolve()
    branch = branch_name(branch)
    if path.exists() and (not path.is_dir() or any(path.iterdir())):
        raise FileExistsError(f"The worktree path {path} is not empty")
    git("worktree", "add", "-b", branch, str(path), base, cwd=repository)
    return {"path": str(path), "branch": branch, "base": base, "head": git("rev-parse", "HEAD", cwd=path).strip()}


def listing(repository) -> list[dict]:
    """Every worktree of the repository, as git lists them: the main tree first."""
    repository = root(repository)
    trees = []
    entry = None
    for line in git("worktree", "list", "--porcelain", cwd=repository).splitlines():
        if not line:
            continue
        key, _, value = line.partition(" ")
        if key == "worktree":
            entry = {"path": value, "head": None, "branch": None}
            trees.append(entry)
        elif entry is None:
            continue
        elif key == "HEAD":
            entry["head"] = value
        elif key == "branch":
            entry["branch"] = value.removeprefix("refs/heads/")
        else:  # bare, detached, locked, prunable: the state, with the reason git gives
            entry[key] = value or True
    return trees


def find(repository, path) -> dict:
    """The worktree at a path, or a refusal naming it."""
    path = Path(path).expanduser().resolve()
    for tree in listing(repository):
        if Path(tree["path"]).resolve() == path:
            return tree
    raise LookupError(f"No worktree at {path}")


def remove(repository, path, force: bool = False) -> dict:
    """End a worktree. Its branch and its commits stay in the repository."""
    repository = root(repository)
    tree = find(repository, path)
    if Path(tree["path"]).exists():
        git("worktree", "remove", *(["--force"] if force else []), tree["path"], cwd=repository)
    else:  # the directory is gone: drop what git still records of it
        git("worktree", "prune", cwd=repository)
    return tree


def add_arguments(parser) -> None:
    verbs = parser.add_subparsers(dest="verb", required=True, metavar="verb")
    create_parser = verbs.add_parser("create", help="Add a worktree on a new branch", parents=[JSON])
    create_parser.add_argument("path", help="Where the worktree goes")
    create_parser.add_argument("--branch", required=True, help="The branch the worktree checks out")
    create_parser.add_argument("--base", default="HEAD", help="The commit the branch starts from")
    create_parser.add_argument("--repo", help="The repository (default: this directory's)")
    list_parser = verbs.add_parser("list", help="List the worktrees of the repository", parents=[JSON])
    list_parser.add_argument("--repo", help="The repository (default: this directory's)")
    remove_parser = verbs.add_parser("remove", help="End a worktree", parents=[JSON])
    remove_parser.add_argument("path", help="The worktree to remove")
    remove_parser.add_argument("--force", action="store_true", help="Remove it even with changes in it")
    remove_parser.add_argument("--repo", help="The repository (default: this directory's)")


def show(tree: dict, args) -> None:
    if args.json:
        print(json.dumps(tree, ensure_ascii=False))
        return
    branch = tree.get("branch") or ("detached" if tree.get("detached") else "-")
    print(f"{tree['path']} {branch} {tree['head'][:12] if tree.get('head') else '-'}")


def run(args) -> int:
    repository = Path(args.repo).expanduser() if args.repo else Path.cwd()
    if args.verb == "create":
        tree = create(repository, args.path, args.branch, args.base)
        if args.json:
            print(json.dumps(tree, ensure_ascii=False))
        else:
            print(f"{tree['path']} on {tree['branch']} from {tree['base']}, HEAD {tree['head'][:12]}")
    elif args.verb == "list":
        trees = listing(repository)
        if args.json:
            print(json.dumps({tree["path"]: tree for tree in trees}, ensure_ascii=False))
        else:
            for tree in trees:
                show(tree, args)
    elif args.verb == "remove":
        tree = remove(repository, args.path, args.force)
        if args.json:
            print(json.dumps(tree, ensure_ascii=False))
        else:
            print(f"{tree['path']} removed, branch {tree.get('branch') or '-'} kept")
    return 0
