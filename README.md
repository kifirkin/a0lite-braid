# a0lite-braid

The braid agent on a0lite: memory, journal, scratchpad, workers and skills as an a0lite plugin, plus
the `braid` CLI the agent calls through its terminal.

Design: docs/DESIGN.md. Boot smoke: docs/SMOKE-2026-12-14.md. Prompt size: docs/PROMPT-SIZE.md.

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
`$A0LITE_HOME/trust.json`. `python3 scripts/install.py` links the plugin into a0lite's global config
root instead, so it applies in every project (see Install).

The agent reaches braid through the terminal: `braid --help` once installed, or
`python3 bin/braid.py --help` from any directory without an install.

## Install

For every project: a0lite reads plugins from every config root, and one root applies to all
directories. `scripts/install.py` links this repository's plugin into it:

```sh
python3 scripts/install.py
```

The link is `$A0LITE_HOME/config/.a0lite/plugins/braid/braid` (`A0LITE_HOME` defaults to
`~/.a0lite`), pointing at this checkout, so a change here is what the next a0lite run loads. No
trust answer and no per-project copy is involved. The script refuses to replace a path it did not
create; remove that path yourself first.

For the CLI: `python3 bin/braid.py --help` runs from any directory with nothing installed. To put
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
skills catalog and the tools list; `tests/test_e2e_install.py` does the same from a project that is
not this repository, after `scripts/install.py`; `tests/test_e2e_prompt_size.py` measures what that
boot request costs by region, against its budget, and is the instrument behind docs/PROMPT-SIZE.md.
The e2e tests need an a0lite checkout at `~/projects/agents/a0lite` (or `A0LITE_CHECKOUT`) and skip
without one.

## Layout

| Path | What it is |
| --- | --- |
| `.a0lite/plugins/braid/braid/` | the plugin a0lite loads: `plugin.json`, `extensions/` (hooks), `prompts/` (`braid.md`), `skills/` |
| `braid/` | the CLI package behind `bin/braid.py` and the installed `braid`: `cli.py` dispatches to one module per group |
| `bin/braid.py` | Python launcher for the CLI: finds the package from its own location, so it runs from any directory |
| `bin/braid` | Shell wrapper for `bin/braid.py` |
| `scripts/install.py` | Links the plugin into a0lite's global config root, for every project |
| `pyproject.toml` | Package metadata and the `braid` console script (`pip install -e .`) |
| `tests/` | `unittest` tests of the CLI, the plugin and the boot |
| `docs/` | `DESIGN.md`, `PROMPT-SIZE.md` and the dated records |
