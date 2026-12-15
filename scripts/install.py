#!/usr/bin/env python3
"""Install this repository's braid plugin into the user's a0lite config root.

a0lite reads plugins from `plugins/<author>/<repo>/` in every config root. `core.paths.personal`
adds `$A0LITE_HOME/config/<a folder's path>/.a0lite` for every folder above the working directory,
so the root for the filesystem root, `$A0LITE_HOME/config/.a0lite`, applies to every project. One
symlink there makes braid available wherever a0lite runs, with no trust answer and no copy per
project. The link points at this repository's plugin, so a change here is what a0lite loads next.

    python3 scripts/install.py

`A0LITE_HOME` names another installation, as it does for a0lite itself (default `~/.a0lite`).
"""

import os
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PLUGIN = (REPO / ".a0lite" / "plugins" / "braid" / "braid").resolve()


def home() -> Path:
    """a0lite's home, read as `core.paths.HOME` reads it, with `~` expanded as the braid CLI expands it."""
    return Path(os.environ.get("A0LITE_HOME") or Path.home() / ".a0lite").expanduser().absolute()


def target(home: Path) -> Path:
    """The plugin's place in the global config root, the root that applies to every project."""
    return home / "config" / ".a0lite" / "plugins" / "braid" / "braid"


def install(home: Path) -> int:
    path = target(home)
    if path.is_symlink() and path.resolve() == PLUGIN:
        print(f"already installed: {path} -> {PLUGIN}")
        return 0
    if path.exists() or path.is_symlink():
        print(f"refused: {path} exists and is not a link to {PLUGIN}; remove it first", file=sys.stderr)
        return 1
    path.parent.mkdir(parents=True, exist_ok=True)
    path.symlink_to(PLUGIN)
    print(f"installed: {path} -> {PLUGIN}")
    return 0


def main() -> int:
    return install(home())


if __name__ == "__main__":
    sys.exit(main())
