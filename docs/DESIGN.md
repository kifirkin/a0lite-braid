# braid on a0lite - design

Owner direction (2026-12-14): rewrite braid from scratch for a0lite, or redesign braid fully to
match a0lite's philosophy. This is the design that both workers and the seat build from.

## What a0lite already is (read from `/Users/kifir/projects/agents/a0lite`, commit ff6bf49)

- Python, standard library only, one tool (the terminal), ~4.5k lines of source.
- Extension system: every `@extensible` function in `extensions.<file>` can be wrapped
  (`@wrap`), and run before / after (`@before`, `@after`) by any `extensions/*.py` file in a
  config root or a plugin, at import. Commands are `@command(...)`; tools are values built from
  `extensions.tools`; the system prompt is assembled in `extensions.agent.sections()` /
  `system_prompt()`.
- Plugins: `plugins/<author>/<repo>/` of any config root; a plugin is `plugin.json` +
  `extensions/*.py` + `skills/<name>/SKILL.md` + `prompts/<name>.md`. A project's config root is
  `<project>/.a0lite/`; the global root is `~/.a0lite/config/<path>/.a0lite` and
  `~/.a0lite/config/` for everything. `plugins/<author>/<repo>` is loaded from any root.
- State lives under `~/.a0lite` (A0LITE_HOME); `paths.roots()` lists the config roots that apply
  to a directory.

## What braid is, mapped onto a0lite

| braid function | a0lite mechanism | file |
| --- | --- | --- |
| memory: semantic, episodic, heuristics | extension injecting into `agent.sections()` + `braid` CLI | `extensions/memory.py`, `braid/memory.py` |
| scratchpad: the state of the task | extension injecting into `agent.sections()` + `braid` CLI | `extensions/scratchpad.py`, `braid/scratchpad.py` |
| journal (intent/decision/outcome/constraint) | CLI + file at `$A0LITE_HOME/braid/journal/YYYY-MM-DD.jsonl` | `braid/journal.py` |
| skills catalog | the plugin's `skills/*/SKILL.md` | `skills/` |
| prompt identity / preferences | the plugin's `prompts/*.md` + a section added in `agent.sections()` | `prompts/`, `extensions/identity.py` |
| orchestrator: workers, registry | CLI launching `a0lite` subprocesses + registry JSON | `extensions/workers.py`, `braid/workers.py` |
| timers: durable wake-ups | CLI + `$A0LITE_HOME/braid/timers.json`, fired as messages into the session | `braid/timer.py` |
| seat: the always-online supervisor | pty child (`a0lite`, `a0lite resume <chat>`) + session socket + state/events JSON | `braid/seat.py` |
| console / telegram | not in v1: a0lite is a terminal product; say so here rather than port the daemon | - |

## Philosophy rules this rewrite keeps

1. One tool: the terminal. The agent reaches braid through commands (`braid memory search ...`,
   `braid journal append ...`, `braid worker start ...`), never through a new tool class unless
   a0lite's `extensions.tools` makes it one line.
2. Zero dependencies: standard library only, Python >= 3.12 (a0lite's floor).
3. Settings: braid has none of its own today. If it gains any, they are read from the same
   `config/.a0lite/config.json` under a `braid` key, never hardcoded paths, and derived from
   `core.paths.HOME` when a0lite's core is importable.
4. Every extensible hook is used, never the core rewritten: `extensions/*.py` files register
   only in decorators at import and do nothing else at import.
5. State is JSON/JSONL files under `A0LITE_HOME/braid/`, human-readable, append-only where it
   records history. Every write takes braid's one advisory lock (`braid/store.py`: `fcntl.flock`
   on `$A0LITE_HOME/braid/.lock`), so a session and its workers never lose each other's entries;
   reads take no lock, because a write replaces a file in one step.
6. Skills are `SKILL.md` files with frontmatter (name, description), the same as a0lite's.

## Layout

```
.a0lite/plugins/braid/braid/   the plugin a0lite loads from a project that carries this repo
  plugin.json
  extensions/memory.py         system-prompt injection from the stores
  extensions/scratchpad.py     the scratchpad as a section of the prompt
  extensions/identity.py       the braid section, naming the CLI
  extensions/workers.py        the worker's own section, from BRAID_WORKER / BRAID_WORKER_BRIEF
  skills/...                   braid's skills as a0lite skills
  prompts/...                  braid prompt fragments
braid/                          the Python package (CLI + stores), importable by tests
  memory.py  journal.py  scratchpad.py  workers.py  worktrees.py  timer.py  seat.py  store.py  cli.py
bin/braid.py                    the launcher: python3 bin/braid.py <group> ... from any directory
bin/braid                       shell wrapper for bin/braid.py
scripts/install.py              links the plugin into a0lite's global config root, so every project loads it
pyproject.toml                  the package and its `braid` console script (pip install -e .)
tests/                          python3 -m unittest discover
```

## CLI

`braid <group> <verb>` once installed (`pip install -e .`), else `python3 <repo>/bin/braid.py <group> <verb>` - both run from any directory (`bin/braid` is the shell wrapper):

- `braid memory add <text> [--type semantic|episodic|heuristic] [--tags a,b] [--importance 0.5] [--source s]`
- `braid memory search <query> [--type T] [--tag T] [--limit N]` - substring/token match on the JSONL store
- `braid memory list [--type T] [--limit N]`, `braid memory forget <id>`
- `braid scratchpad get|set|add <text>` - the pad is `$A0LITE_HOME/braid/scratchpad.json`; `set` with no text clears it, and the prompt section keeps the newest part of a long pad
- `braid journal [add] <text> [--tag T]` - an entry; add is the default verb
- `braid journal list [--date DAY] [--limit N]`, `braid journal search <query>`, `braid journal show|rm <id>`
- `braid workers start|list|check|close` (registry JSON under `A0LITE_HOME/braid/workers.json`; `start --worktree dir` gives a worker a git worktree of its own)
- `braid worktrees create|list|remove` (the git worktrees of workers, in a repository)
- `braid timer set <seconds> <reason...> [--tag T]`, `braid timer list [--all]`, `braid timer cancel <id>`, `braid timer due [--json]`, `braid timer fire <id>` - durable timers in `$A0LITE_HOME/braid/timers.json`
- `braid seat start [--project DIR]`, `braid seat run [--project DIR]`, `braid seat status [--json]`, `braid seat stop`, `braid seat say <text...>`, `braid seat transcript [--limit N]` - the supervisor keeping one a0lite session resident and awake on timers

Every command prints JSON (one line) or plain text; exit 0 success, 1 refusal with a reason.
