# Ported skills audit: 24 SKILL.md files against a0lite

Worker w1229, `a0lite-braid`, worktree `w1229-a0lite-skills`, branch `worker/w1229/a0lite-skills`, from
`8bfb14f`. Date 2026-12-14.

w1222 copied 24 skills from pi-braid and pi-docparser into
`.a0lite/plugins/braid/braid/skills/<name>/SKILL.md` untouched. a0lite has one tool, `terminal`, and
none of pi's tools. The question for each skill: does its body still teach something an agent in
this harness can do?

## The test applied

The callable surface in a0lite is: the `terminal` tool; `$A0LITE <command>` inside a session;
`braid memory|journal|scratchpad|workers|worktrees`; and any program the shell runs (`git`, `python3`,
`rg`, `curl`, `ast-grep`, `a0lite` itself). Nothing else.

1. Does the body name a tool the reader cannot call? If not, `keep`.
2. If yes, can a minimal edit replace it with the braid CLI or a shell equivalent? Then `adapt`.
3. If the skill's procedure is that tool end to end, or its trigger situation cannot happen here,
   `drop`.

Skills read in full before editing: `skill-authoring` (its domain is skill edits), from both the
installed copy and this port's copy. The facts the verdicts rest on were read from a0lite's own
source (`a0lite/extensions/skills.py`, `a0lite/plugins/a0lite/acp/extensions/acp.py`,
`a0lite/core/paths.py`) and from every `braid ... --help` group.

## Verdicts

`Lines` is the file as ported (base `8bfb14f`). The example is one line that exists in that file.

| Skill | Lines | Names tools/commands a0lite lacks | Verdict | Reason |
| --- | ---: | --- | --- | --- |
| agent-testing | 218 | pi CLI in RPC mode (`pi --mode rpc --no-session`), `extension_ui_request`, `--list-models`, `--no-extensions`, `--tools` | adapt | Rewritten to drive `a0lite acp` (JSON-RPC over stdin/stdout); the harness, assertions and trial-comparison sections stay. The ACP handshake and a prompt with a stub model were measured live. |
| braid-reference | 93 | `document_parse`, `document_screenshot`, `read` offsets, `~/.pi/agent/settings.json`, npm scripts: "A file too big to read whole (PDF, docx, HTML) goes through `document_parse`" | drop | Its whole body indexes pi-braid's package docs, which this port does not ship; the paths cannot resolve. The applicable part (the CLI is self-documenting, AGENTS.md is auto-injected) is one line, not a skill. |
| code-refactoring | 217 | `pi` in one limitation: "ts-mcp-server (MCP) is not supported by pi" | adapt | One line changed to "no MCP server is part of this harness". Everything else is ast-grep, rg, find, tsc, npm - all runnable in the terminal. |
| code-search | 18 | none callable; its banner cites pi's grep/find tooling: "Overlapped core grep/find tooling." | drop | A merged stub pointing at `code-refactoring`, which is present. It has no instruction of its own. |
| documentation | 94 | none | keep | git, shell and file writing only. |
| dox | 91 | none | keep | AGENTS.md discipline, no tools. |
| healthcheck | 88 | `read`/`write`/`edit`/`bash`/`grep`/`find`/`ls` tools, `think`, `hypothesize`, `scratchpad`, REPL, sub-agent, snapshots, `~/.pi`, `BRAID_HOME`, the `healthcheck` command: "Read a small file · Write temp file and verify · Edit existing file" | adapt | The checklist is replaced with what this harness can check (`$A0LITE info`, `$A0LITE plugins`, the skills catalog, `$A0LITE_HOME` writability, the braid CLI, the shell, worker rows); the interpretation and recovery shape stays. |
| meta-cognition | 30 | `verify_claim()`, `finalize()`, `think()`, `hypothesize()`, `memory_store()`, `heuristics_list`, `heuristics_evolve()`, `timer`, `context_navigate`, `context_compress`: "Call `verify_claim()` on the claim before the next `finalize()`." | drop | Every row is triggered by a pi-braid enforcement whisper, and a0lite emits none; every action is a pi tool. The two surviving habits (persist a learning, stop a loop) need no signal table: `braid memory` and `braid journal` are named in the braid prompt, and `software-engineer` covers the loop. |
| meta-improvement | 114 | `~/.pi/agent/skills/`, `./.pi/skills/`: "`~/.pi/agent/skills/` - User-level skills" | adapt | The storage section now names a0lite's skill roots (`~/.agents/skills`, the project roots, plugin skills, bundled). The experiment loop is shell and stays. |
| misdirection-audit | 69 | `npm run check:placement -- --strict`, `node scripts/prompt-capture.mjs`, `~/.pi/agent/npm/node_modules/pi-braid`: "`npm run check:placement -- --strict` at the repo root" | drop | Its three probes are braid-repo scripts this port does not have, and the ledger and promotion machinery has no owner here. |
| pane-topology | 291 | `herdr_layout`, `herdr_pane`, `herdr_agent`, `sleep`, `timer`: "`herdr_layout` (shape and inspect the topology), `herdr_pane` (raw" | drop | The procedure is those three tools end to end. Their facts are Herdr's and none of them exists in this harness. |
| parse-document | 202 | `document_parse`, `document_search`, `document_screenshot`, `read`: "Use `document_parse` to extract text or JSON from a local document." | drop | The document tools are the interface, and they do not exist here; the body itself forbids the CLI fallback. |
| pi-reference | 108 | pi docs, `system_info`: "Resolve the pi package root." | drop | It documents pi, a different harness. a0lite's own `a0lite_docs` skill covers the host. |
| placement-discipline | 73 | `check-result.mjs`, `npm run check:placement -- --strict`, `misdirection-audit`: "Run `check-result.mjs <worker-session>`" | adapt | The report, tamper-test and worker-review sections now name what exists (the orchestrator's reading, `braid workers check`, the log). The decision test and the ledger discipline are generic and stay. |
| probe-evaluation | 89 | none callable; its cross-reference named the pi RPC harness: "Cross-reference `agent-testing` for the RPC harness recipe" | adapt | One line: the cross-reference now says ACP. The methodology is tool-free. |
| release-pipeline | 260 | `herdr workspace_create`, `herdr run`, `pi`, `~/.pi/agent/settings.json`, `trust.json`, `node packages/core/scripts/update-pipeline.mjs`: "herdr workspace_create label=verify-<package> cwd=<target-cwd>" | drop | It is pi-braid's npm release flow; this repository is a Python CLI with no package or release pipeline to document. |
| research | 222 | `fetch_content`: "fetch_content \"https://html.duckduckgo.com/html/?q=your+search+query\"" | adapt | Every `fetch_content` call is now `curl -sL`, plus a verified HTML-to-text recipe; the search methods, X-post route and evidence tables stay. |
| skill-authoring | 137 | `node packages/skills/test/skills-contract.mjs`, `governs-declaration.mjs`, `matchSkill`, `npm run build -w packages/core`: "node packages/skills/test/skills-contract.mjs" | adapt | The frontmatter table, the traps, the gates and the retire section now state a0lite's reader (name and description only, 500-char cap, no matcher) and this repo's gate (`unittest`). |
| skill-usage | 87 | `skill_stats` tool, `~/.pi/agent/sessions/`, `list_skills`, `read`, `memory_store`, `measureStability`: "Call the `skill_stats` tool." | adapt | The instrument is now chat scrollback (`$A0LITE_HOME/chats/<id>/scrollback.jsonl`) with the read count as a stated floor estimate; the buckets and failure modes stay. |
| software-engineer | 86 | none | keep | No tools, pure protocol. |
| subagent-orchestration | 593 | `orchestrate`, `herdr_*`, `timer`, `context_navigate`/`context_compress`/`context_inspect`, `tool_search`, `finalize`, `memory recall_search`: "orchestrate action=spawn-worker workerId=<id> slug=<kebab-task> files=[<file-paths>]" | adapt | The spawn, monitoring, review, cascade, hygiene and handoff sections now use `braid workers`, `braid worktrees`, git and `$A0LITE wait`. The role, brief, error-handling and loop-guardrail discipline stays. |
| subagent-verification | 132 | `orchestrate action=spawn-worker`, `herdr action=run pane=... pi --mode json`, `pi-braid-lib`: "orchestrate action=spawn-worker workerId=v1 slug=verify-gates files=[]" | adapt | The spawn block and the gate script are now `braid workers start` and a POSIX `verify-local.sh`; the principle, workflow, diagnosis and merge gate stay. |
| tone-quality | 229 | `packages/core/scripts/check-voice.mjs`: "`packages/core/scripts/check-voice.mjs` in the repository counts them per 1000 words." | adapt | One sentence removed (the script is not here). The dimensions are prose discipline and stay. |
| voice-replies | 140 | `telegram_send`, `~/.pi/agent/settings.json` (`braid.telegram.tts`), `packages/telegram/...`: "`telegram_send voice:true` runs this pipeline in-process." | drop | Its trigger situation (a Telegram voice message) cannot occur here: a0lite has no Telegram channel, and the in-code path is a pi-braid tool. |

## What the catalog costs

The description string is the only part of a skill in every prompt, so its characters are the price.
Sum of the description strings, parsed the way a0lite's reader parses them (folded blocks joined,
quotes stripped), before a0lite's 500-character cap:

| Measure | Chars |
| --- | ---: |
| All 24 skills as ported | 8,545 |
| The 15 remaining skills as ported | 5,369 |
| The 15 remaining skills after this audit | 5,123 |
| Net catalog change (8,545 → 5,123) | -3,422 |

Six remaining descriptions changed: `agent-testing` 391 → 382, `healthcheck` 443 → 440,
`meta-improvement` 325 → 304, `skill-authoring` 376 → 294, `skill-usage` 544 → 365,
`subagent-orchestration` 301 → 349 (the honest description is longer; still far under the cap).
Two ported descriptions were already over a0lite's cap and were being silently truncated:
`pane-topology` (575, dropped) and `skill-usage` (544, now 365).

## Observations

- **a0lite reads two fields.** `a0lite/extensions/skills.py` reads `name` (the catalog title) and
  `description` (capped at 500 characters). `triggers`, `validated`, `verdict`, `status`,
  `successor`, `license` and `metadata` are read by nothing here. They were left in place as
  provenance, except where the description itself had to change because the skill's domain changed.
- **There is no matcher and no auto-inject.** The catalog lists every skill in every prompt and the
  model chooses from the description alone. There is no suggestion counter, ranking or cooldown,
  which is why `skill-usage` had to be rebuilt on chat scrollback.
- **The `herdr` skill in the catalog comes from `~/.agents/skills`**, a machine-local root, not from
  this plugin. This audit covers the plugin's skills only.
- **What remains unverified:** no behavioral probe was run, so these verdicts are structural
  (does it name callable tools, can it be rewritten to them), not measured adoption. `skill-usage`
  is the instrument for that, and it has no baseline yet.
