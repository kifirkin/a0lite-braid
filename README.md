# braid-a0lite

The braid agent on a0lite: memory, journal, scratchpad, workers and skills as an a0lite plugin, plus
the `braid` CLI the agent calls through its terminal.

Design: docs/DESIGN.md. Boot smoke: docs/SMOKE-2026-12-14.md.

## Quickstart

Run the real a0lite from this checkout, in this worktree, with state out of `~/.a0lite`:

```sh
A0LITE_HOME=/tmp/a0lite-home PYTHONPATH=/path/to/a0lite \
  python3 -m a0lite --isolated message "say hi"
```

`PYTHONPATH` is the folder that holds the `a0lite/` package (the a0lite checkout), not the package
folder itself. `A0LITE_HOME` is where a0lite keeps config, chats and braid's state; without it they
go to `~/.a0lite`. The plugin applies when this worktree is the working directory and is trusted:
answer the trust question, run `a0lite trust`, or put `{"/path/to/worktree": true}` in
`$A0LITE_HOME/trust.json`.

The agent reaches braid through the terminal: `braid --help` once installed, or
`python3 bin/braid.py --help` from any directory without an install.

## Install

`python3 bin/braid.py --help` runs the CLI from any directory with nothing installed. To put
`braid` on PATH instead:

```sh
pip install -e .
braid --help
```

## Tests

```sh
python3 -m unittest discover -t . tests
```

`tests/test_e2e_boot.py` boots the real a0lite against a stub model and checks the braid prompt, the
skills catalog and the tools list; it needs an a0lite checkout at `~/projects/agents/a0lite` (or
`A0LITE_CHECKOUT`) and skips without one.

## Layout

| Path | What it is |
| --- | --- |
| `.a0lite/plugins/braid/braid/` | the plugin a0lite loads: `plugin.json`, `extensions/` (hooks), `prompts/` (`braid.md`), `skills/` |
| `braid/` | the CLI package behind `bin/braid.py` and the installed `braid`: `cli.py` dispatches to one module per group |
| `bin/braid.py` | Python launcher for the CLI: finds the package from its own location, so it runs from any directory |
| `bin/braid` | Shell wrapper for `bin/braid.py` |
| `pyproject.toml` | Package metadata and the `braid` console script (`pip install -e .`) |
| `tests/` | `unittest` tests of the CLI, the plugin and the boot |
| `docs/` | `DESIGN.md` and the boot smoke record |
