# a0lite-braid DOX

## Purpose

braid rebuilt on a0lite's extension system: memory, journal, workers and skills as an a0lite plugin, plus the `braid` CLI package the agent calls through its terminal. This file is the repository's DOX rail.

## Ownership

Entry points:

- `braid <group> <verb> ...` once installed, or `python3 bin/braid.py <group> <verb> ...` without an install, from any directory - the CLI; `braid/cli.py` dispatches to one module per group.
- `.a0lite/plugins/braid/braid/plugin.json` - the plugin a0lite discovers in this project's `.a0lite` root.
- `python3 scripts/install.py` - links the plugin into a0lite's global config root, so it loads in every project.
- `python3 -m unittest discover -t . tests` - the tests.

| Path | Owns |
| --- | --- |
| `braid/` | The Python package: `cli.py` (the one entry point), the group modules a subcommand each (`memory.py`, `journal.py`, `scratchpad.py`, `workers.py`, `worktrees.py`, `timer.py`, `seat.py`), `launch.py` (how a worker and the seat start a0lite), `store.py`, `__main__.py`, `__init__.py` (`__version__`) |
| `braid/store.py` | The one advisory lock over braid's state: `locked(home)` holds `fcntl.flock` on `<home>/braid/.lock` around a write; `home(args)` resolves the a0lite home (`--home`, `A0LITE_HOME`, `~/.a0lite`) |
| `.a0lite/plugins/braid/braid/` | The a0lite plugin: `plugin.json`, `extensions/` (hooks into a0lite), `prompts/` (prompt fragments) |
| `tests/` | Standard library `unittest` tests of the CLI and the plugin files |
| `docs/` | `DESIGN.md`, the design this repository builds from; `PROMPT-SIZE.md`, the boot prompt's size by region. Dated audits, trials and smoke records are working records: they stay outside this repository (braid-docs/reports) and are never committed here |
| `bin/braid.py` | The launcher: `python3 bin/braid.py <group> ...` from any directory; `bin/braid` wraps it |
| `scripts/install.py` | The installer: one symlink from a0lite's global config root to this plugin |
| `pyproject.toml` | The installable package: `pip install -e .` puts `braid` on PATH |

## Local Contracts

- Standard library only, Python 3.12 or newer (a0lite's floor); no third-party dependencies.
- The plugin is a0lite's: `extensions/*.py` files register hooks at import and do nothing else at import; they extend a0lite, they never rewrite it.
- `prompts/braid.md` is the braid section of the system prompt; `extensions/identity.py` adds it to `extensions.agent.sections()` under the name `braid`, replacing its `{braid}` token with the CLI's invocation (the repository's `bin/braid.py`, else an installed `braid`).
- `extensions/scratchpad.py` adds the pad, `$A0LITE_HOME/braid/scratchpad.json`, to the same sections under the name `scratchpad` when it is not empty; `braid/scratchpad.py` is the CLI that writes it.
- `extensions/memory.py` adds the heuristics from `$A0LITE_HOME/braid/memory/entries.jsonl` to the same sections under the name `memory`: highest importance first, at most five, at most 1200 characters; `braid/memory.py` is the CLI that writes the store.
- State is JSON and JSONL under `A0LITE_HOME/braid`; the CLI is how the agent touches it. Every mutating verb holds the one lock (`braid/store.py`); reads hold nothing, because a write replaces a file in one step.
- `scripts/install.py` reads `A0LITE_HOME` as a0lite does (default `~/.a0lite`) and links the plugin to `$A0LITE_HOME/config/.a0lite/plugins/braid/braid`, the global config root that applies to every directory. It is idempotent and refuses to replace a path it did not create.
- The CLI prints JSON (one line) or plain text: exit 0 for success, 1 for a refusal with a reason, 2 for usage.

## Work Guidance

- A new CLI group is a module `braid/<group>.py` with `add_arguments(sub)` and `run(args) -> int`; `cli.py` lists the group names in `GROUPS`.
- A change to what a file means, or to how the plugin loads, updates this file in the same change.

## Verification

- `python3 -m unittest discover -t . tests`, from the repository root.
- The plugin loads in a0lite: from a trusted worktree with an isolated `A0LITE_HOME` under `tmp/`, `plugins list` shows `braid/braid on`, and the `braid` section of `agent.sections()` is `prompts/braid.md` with the CLI invocation in place of `{braid}`.
- It loads in a project that is not this repository: after `scripts/install.py` into a temporary `A0LITE_HOME`, a boot from an unrelated folder carries the braid section and the plugin's skills (`tests/test_e2e_install.py`).

## Child DOX Index

None yet. Deeper documentation: [docs/DESIGN.md](docs/DESIGN.md) for the design, [README.md](README.md) for running it.
