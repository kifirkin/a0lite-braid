# a0lite-braid DOX

## Purpose

DOX rail for braid on a0lite's extension system: memory, journal, workers, skills as a plugin, plus the `braid` CLI the agent calls through its terminal.

## Ownership

Entry points:

- CLI: `braid <group> <verb> ...` or `python3 bin/braid.py <group> <verb> ...`, from any directory.
- Plugin: `.a0lite/plugins/braid/braid/plugin.json`, in the project's `.a0lite` root.
- Install: `python3 scripts/install.py`, into a0lite's global config root (every project).
- Tests: see Verification.

| Path | Owns |
| --- | --- |
| `braid/` | The Python package: `cli.py` (the one entry point), one module per CLI group, `launch.py` (starts workers and the seat), `store.py`; see module docstrings and `DESIGN.md` Layout |
| `braid/store.py` | Advisory lock: `locked(home)` around writes, and `home(args)` (`--home`, `A0LITE_HOME`, `~/.a0lite`) |
| `.a0lite/plugins/braid/braid/` | The plugin: `plugin.json`, `extensions/`, `prompts/`, `skills/` |
| `tests/` | `unittest` tests of the CLI and plugin |
| `docs/` | `DESIGN.md`; `PROMPT-SIZE.md` (prompt size by region). Dated audits, trials and smoke records live outside the repo (`braid-docs/reports`), never committed here |
| `bin/braid.py` | The launcher; `bin/braid` wraps it |
| `scripts/install.py` | The installer: one symlink to a0lite's global config root |
| `pyproject.toml` | The package: `pip install -e .` puts `braid` on PATH |

## Local Contracts

- Standard library only, Python 3.12+ (a0lite's floor).
- `extensions/*.py` register hooks at import and nothing else; the plugin extends a0lite, never rewrites it.
- Prompt sections (see docstrings): `identity.py` adds `prompts/braid.md` to `agent.sections()` as `braid`, `{braid}` replaced by the CLI invocation (`bin/braid.py` in this repo, else installed `braid`); `scratchpad.py` adds `$A0LITE_HOME/braid/scratchpad.json` as `scratchpad` when non-empty; `memory.py` adds heuristics from `$A0LITE_HOME/braid/memory/entries.jsonl` as `memory`, highest importance first, at most five, at most 1,200 chars.
- State is JSON/JSONL under `A0LITE_HOME/braid`, touched only through the CLI; writes hold the one lock (`braid/store.py`), reads hold nothing (`DESIGN.md` Philosophy 5).
- `scripts/install.py` reads `A0LITE_HOME` (default `~/.a0lite`) and links `$A0LITE_HOME/config/.a0lite/plugins/braid/braid`; idempotent, refuses to replace a path it did not create.
- CLI output: JSON (one line) or plain text; exit 0 success, 1 refusal with a reason, 2 usage.

## Work Guidance

- New CLI group: `braid/<group>.py` with `add_arguments(sub)` and `run(args) -> int`; `cli.py` lists `GROUPS`.
- A change to what a file means, or how the plugin loads, updates this file in the same change.

## Verification

- `python3 -m unittest discover -t . tests` from the repository root.
- Plugin load (trusted worktree, isolated `A0LITE_HOME` under `tmp/`): `plugins list` shows `braid/braid on`; `agent.sections()["braid"]` is `prompts/braid.md` with the CLI invocation replacing `{braid}`.
- Install load: `scripts/install.py` into a temporary `A0LITE_HOME`, boot from an unrelated folder carries the braid section and skills (`tests/test_e2e_install.py`).

## Child DOX Index

None yet. Design: [docs/DESIGN.md](docs/DESIGN.md); running it: [README.md](README.md).
