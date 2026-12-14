"""The braid CLI from any directory: `python3 /path/to/bin/braid.py <group> <verb> ...`.

The repository root is put on `sys.path` from this file's own location, so the `braid` package that
runs is this repository's, whatever the working directory is and whatever `braid` sits in it.
`pip install -e .` gives the same entry point as `braid`.
"""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from braid.cli import main  # noqa: E402 - after the path is set

if __name__ == "__main__":
    sys.exit(main())
