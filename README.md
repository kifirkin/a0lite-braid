# a0lite-braid

The braid agent on a0lite: memory, journal, scratchpad, workers, timers, the seat and skills as an
a0lite plugin, plus the `braid` CLI the agent calls through its terminal.

Requires Python 3.12 or newer and an a0lite installation or checkout. No third-party dependencies.

Docs: [design](docs/DESIGN.md), [boot smoke](docs/SMOKE-2026-12-14.md),
[live trial](docs/LIVE-TRIAL-2026-12-15.md), [prompt size](docs/PROMPT-SIZE.md),
[skills audit](docs/SKILLS-AUDIT-2026-12-14.md), [tree audit](docs/AUDIT-2026-12-15.md).

## Quickstart

Run the real a0lite from this checkout, with the plugin loaded from `.a0lite/` and state out of
`~/.a0lite`:

```sh
A0LITE_HOME=/tmp/a0lite-home PYTHONPATH=/path/to/a0lite \
  python3 -m a0lite --isolated message "say hi"
```

`PYTHONPATH` is the folder that holds the `a0lite/` package (the a0lite checkout), not the package
folder itself. `A0LITE_HOME` is where a0lite keeps config, chats and braid's state; without it they
go to `~/.a0lite`. The plugin applies when this checkout is the working directory and is trusted:
answer the trust question, run `a0lite trust`, or put `{"/path/to/checkout": true}` in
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

## Always online: seat and timers

The seat keeps one a0lite session resident under a pty and wakes it when a timer comes due:

```sh
braid seat start --project /path/to/project   # start the supervisor, wait for the session socket
braid seat status                             # supervisor, child, chat, pending timers, last event
braid seat say "check the journal"            # send now, or queue in seat.json while no socket is up
braid seat transcript --limit 20              # print the live conversation
braid seat stop                               # end the supervisor and its session
```

Before it spawns a session, the seat answers the trust question the way `a0lite trust` does for the
project folder and its ancestors that bring instructions, config or skills: those folders get `true`
in `$A0LITE_HOME/trust.json`. No other folder is trusted. State is `$A0LITE_HOME/braid/seat.json`,
events `seat-events.jsonl`, child output `seat.log`.

```sh
braid timer set 60 "check the log" --tag deploy  # a durable timer, in $A0LITE_HOME/braid/timers.json
braid timer list --all                           # newest due first; --all includes fired
braid timer due --json                           # due, unfired timers; non-mutating
braid timer cancel <id>                          # remove a pending timer
braid timer fire <id>                            # stamp it fired (refuses a second time)
```

The seat delivers each due timer as a message into the session and then stamps it fired. If the
message does not reach a running session, the timer stays due for the next loop.

## Tests

```sh
python3 -m unittest discover -t . tests
```

`tests/test_e2e_boot.py` boots the real a0lite against a stub model and checks the braid prompt, the
skills catalog and the tools list; `tests/test_e2e_install.py` does the same from a project that is
not this repository, after `scripts/install.py`; `tests/test_e2e_prompt_size.py` measures what that
boot request costs by region, against its budget, and is the instrument behind docs/PROMPT-SIZE.md.
The e2e tests need an a0lite checkout and skip without one: set `A0LITE_CHECKOUT` to it (the default
is `~/projects/agents/a0lite`).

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
| `LICENSE` | MIT license |

## License

MIT. See [LICENSE](LICENSE).
