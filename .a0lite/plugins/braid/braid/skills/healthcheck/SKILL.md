---
name: healthcheck
description: "Run a structured self-diagnostic of the a0lite environment: what applies here, whether the braid plugin and its skills loaded, whether braid's state is reachable and writable, whether the terminal can do the work, and which workers or worktrees were left behind. Use when a tool misbehaves or fails, right after setup or a config change, before starting work in a fresh environment, or when the machine slows down under old agent processes."
triggers:
  - "healthcheck"
  - "tool diagnostics"
  - "stale processes"
  - "post-setup"
  - "environment readiness"
validated: 2026-11-03
verdict: IMPROVE
---

# Healthcheck

## What Applies Here

The only tool is `terminal`; everything below is a command run through it.

| Check | Command | Expected |
| --- | --- | --- |
| the session's commands | `$A0LITE info` | version, session, config roots, plugins, skills |
| the braid plugin | `$A0LITE plugins` | `braid/braid` listed, on, no problem |
| the skills catalog | the system prompt's skill lines, compared with `ls .a0lite/plugins/braid/braid/skills/*/SKILL.md` | every file listed |
| braid state | `echo "${A0LITE_HOME:-$HOME/.a0lite}"`, then `test -w` it | a writable home |
| the braid CLI | `python3 -m braid --help`, `python3 -m braid memory list` | usage, then entries or nothing |
| a worker registry read | `python3 -m braid workers list`, `python3 -m braid worktrees list` | rows, or "No workers" |
| the shell | `echo ok`, `python3 --version`, `git --version`, `rg --version` | each answers; `rg` is optional |


## Interpretation

- **All pass** → fully operational
- **Some warns** → degraded but functional
- **Any fails** → capability compromised

## Cold start

A different question from "do the tools work on this machine": "does braid work where nothing has happened yet". Run one real turn against a throwaway home, with a stub provider, and check that the braid section of the system prompt appears and that the plugin's skills are in the catalog:

```bash
A0LITE_HOME=$(mktemp -d) PYTHONPATH=<a0lite-checkout> \
  python3 -m a0lite --isolated message 'Say hi in one word.'
```

The full recipe, including the stub model, is in `docs/SMOKE-2026-12-14.md`. What a cold start cannot see, and a clean machine will not have: userland skills in `~/.agents/skills`, workers already running, and any chat history.


## Failure Recovery

| Symptom | Likely cause | Fix |
| --- | --- | --- |
| braid plugin not listed | project not trusted, or plugin folder missing | trust the project, check `.a0lite/plugins/braid/braid/plugin.json`, `$A0LITE reload` |
| a skill not in the catalog | no `SKILL.md`, or no `name`/`description` frontmatter | fix the file, `$A0LITE reload` |
| state not writable | `A0LITE_HOME` points somewhere read-only | point it at a writable directory |
| `No module named braid` | wrong working directory | run from the repository root or use `bin/braid` |
| a worker row says running, nothing happens | process died without a close | read its log, `braid workers close <id> --outcome stalled` |

## Process Cleanup

```bash
# a worker that is not running, with its row and tree still there
python3 -m braid workers list
python3 -m braid workers close <id> --outcome stalled
python3 -m braid worktrees remove <path>

# orphaned a0lite processes
ps aux | grep a0lite | grep -v grep
pkill -f 'a0lite.*<pattern>'   # cautiously, and only outside the last 5 minutes
```

Safety: never kill processes from the last 5 minutes; they are probably the check you are running.
