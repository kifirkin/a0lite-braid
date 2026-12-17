"""python3 -m braid <group> <verb> ... - the one entry point.

Each braid/<group>.py module registers its own subparser: add_arguments(sub)
and run(args) -> int. A new group is a new module plus its name in GROUPS; this
file knows nothing else about it.
"""

import argparse
import importlib
import sys

from braid import __version__

GROUPS = ("memory", "journal", "scratchpad", "workers", "worktrees", "timer", "seat")


def _groups():
    for name in GROUPS:
        try:
            module = importlib.import_module(f"braid.{name}")
        except ModuleNotFoundError:
            continue  # not built yet: skip silently
        if hasattr(module, "add_arguments") and hasattr(module, "run"):
            yield name, module


def main(argv=None):
    """Run one command; argv defaults to this process's, so `braid = braid.cli:main` is a console script."""
    argv = sys.argv[1:] if argv is None else argv
    parser = argparse.ArgumentParser(prog="braid", description="braid for a0lite")
    parser.add_argument("--version", action="version", version=f"braid {__version__}")
    parser.add_argument("--home", help="override A0LITE_HOME for the braid state")
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    sub = parser.add_subparsers(dest="group")
    loaded = {}
    for name, module in _groups():
        p = sub.add_parser(name, help=getattr(module, "HELP", ""))
        # SUPPRESS: a flag written before the group already set it, and the group must not reset it
        p.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="print one JSON object")
        module.add_arguments(p)
        loaded[name] = module
    args = parser.parse_args(argv)
    if not args.group or args.group not in loaded:
        parser.print_help()
        return 2
    try:
        return loaded[args.group].run(args) or 0
    except SystemExit:
        raise
    except Exception as error:  # a refusal is a message and exit 1
        print(f"braid {args.group}: {error}", file=sys.stderr)
        return 1
