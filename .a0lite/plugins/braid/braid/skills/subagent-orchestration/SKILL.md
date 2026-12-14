---
name: subagent-orchestration
description: "Use when coordinating multi-agent work in this port: spawn a0lite workers on briefs, manage their lifecycles, hand off context, review and merge their branches, and clean up worktrees and stale registry rows. Covers both orchestrator and worker roles - an orchestrator is a subagent that owns coordination; every subagent orchestrates its own tools."
triggers:
  - "spawn a worker"
  - "spawn workers"
  - "multi-agent"
  - "mastership transfer"
  - "context handoff"
validated: 2026-08-16
verdict: KEEP
---

# Subagent Orchestration

## Role & Identity

Two roles, one skill:

- **Orchestrator** - coordinates other agents. Spawns workers, assigns tasks, reviews results, manages lifecycles. Never executes work outside its own CWD.
- **Worker** - executes one brief in its CWD. Receives the brief, produces the deliverable, writes the report. Does not coordinate other agents.

An orchestrator is a subagent that owns coordination responsibility. Every subagent implicitly orchestrates its own tool calls. The distinction is a responsibility boundary, not a different kind of agent.

## CWD & Workspace Discipline

### The orchestrator's process CWD

a0lite finds its config through `A0LITE_HOME`, not through the CWD, so the orchestrator can start anywhere without breaking the runtime. Still start it in the workspace that holds the work: every relative path in a brief, a log or a report then resolves against one directory, and `braid workers start --worktree <dir>` defaults `--repo` to the CWD.

### Workspace-Level Isolation

The isolation this port offers is a git worktree per worker (`braid workers start ... --worktree <dir>`): its own checkout, its own branch, its own registry row and log. The orchestrator stays in the repository root.

| Scope          | Where               | Purpose                             |
| -------------- | ------------------- | ----------------------------------- |
| Orchestration  | repository root     | start, check, review and close workers |
| A worker's work | its own worktree   | edits, its branch, its commits       |
| Skills/content | a worktree of its own | content-only edits               |

**Rule:** never point two workers at one worktree, and never let a worker edit the orchestrator's checkout.

### Worker CWD Must Match Task Scope

A worker's CWD determines what it can reach. Always start a worker in the tree whose scope matches the task:

| Task                                | Worker CWD           |
| ----------------------------------- | -------------------- |
| Orchestration (coordinating agents) | repository root      |
| Code changes in a repo              | a worktree of that repo |
| Skills/content changes              | a worktree of the skills repo |
| Research on the host or the port     | the repo it is about |
| Fire-and-forget extraction          | the target project's root |
| a0lite or braid config work        | `$A0LITE_HOME`       |

## Context-Transfer Docs

When transferring context between agents, write documentation to disk rather than composing giant inline prompts. This produces a durable artifact that survives session boundaries.

Pattern:

1. Write a context document to a well-known path (e.g., `context/<slug>.md`)
2. The receiving agent reads the document
3. The document serves as the shared understanding between agents

This is preferred over inline context because documents survive session compaction and agent restarts, can be referenced by multiple agents, and are inspectable/editable.

## Spawning Subagents

A worker in this port is one a0lite process of its own, started for a brief and detached, so it goes on after the command that started it returns (`braid/workers.py`, `braid/launch.py`). One method, two placements.

### Start a worker

```bash
python3 -m braid workers start w1 --brief /abs/w1.md --worktree /abs/wt-w1 --base HEAD --repo /abs/repo
python3 -m braid workers start w1 --brief /abs/w1.md --cwd /abs/project
```

- `--worktree` creates the git worktree first (branch `worker/<id>/<slug>` unless `--branch` names one) and the worker works in it; `--cwd` and `--worktree` are exclusive. If the launch fails, the tree is removed again.
- `--base` and `--repo` belong with `--worktree`; `--repo` defaults to the CWD.
- The worker runs `a0lite --isolated message <brief>` (or `A0LITE_BIN`): the whole brief is one message, and the process exits when the turn is answered.
- It inherits this environment with `A0LITE_HOME` set, `A0LITE_SESSION` removed, and `BRAID_WORKER` / `BRAID_WORKER_BRIEF` added.
- Its output goes to `$A0LITE_HOME/braid/workers/<id>.log`; the registry is `$A0LITE_HOME/braid/workers.json`.

Worker ids are letters, digits, dot, dash or underscore, starting with a letter or digit. One id is one worker: reusing a live id is refused.

### What a worker is not

- Not interactive: it reads no messages after its brief. Give feedback to a successor, not to it.
- Not a pane: there is nothing to watch live, only the log and the deliverable on disk.
- Not role-marked: `BRAID_WORKER` is the marker the launcher sets, and the prompt tells the worker it is one (`extensions/workers.py`).

### Which placement to use

| Situation | Placement |
| --- | --- |
| Code changes in a git repo | `--worktree`, its own branch |
| Content edits in an existing directory | `--cwd` |
| Verifying another worker's branch | `--cwd` in the closed worker's tree, or a new tree branched from its commit |
| Fire-and-forget extraction | `--cwd`, short brief |

## Task Prompt Guidelines

Workers start from scratch - the task prompt is their entire context. Write accordingly.

**Good task prompt** - specific, scoped, has clear done condition:

```
Analyze src/auth/login.ts for security vulnerabilities.
For each finding: file, line, OWASP category, severity, suggested fix.
Format as a markdown table.
```

**Bad task prompt** - vague, unbounded:

```
Look at the auth code and tell me if anything is wrong.
```

**Structuring tips:**

- State the exact files or paths to examine
- Define the output format
- Set scope boundaries ("do not modify files", "read-only analysis")
- Include verification commands the worker should run
- For file modification tasks: include exact search/replace strings

## Error Handling

### Stop on first provider error

If a worker encounters a provider error, **stop immediately**. Do NOT retry the same provider/model. Do NOT switch providers silently. Signal the orchestrator.

**Errors that mean STOP:**

- **403 quota** - No quota on this provider/model. Stop.
- **400 bad request** - Provider misconfiguration. Stop.
- **Stream ended without finish_reason** - Provider stream corruption. Stop.
- **Any unknown LLM error** - Stop and signal.

**How it surfaces:** the worker cannot message the orchestrator mid-turn; the error is in its log (`$A0LITE_HOME/braid/workers/<id>.log`) and in the registry row once the process ends. Write the error into the report the brief asks for (`ERROR: <error-type>. <error-message>. Model: <model>. Provider: <provider>.`) and exit.

**Orchestrator action on error:**

- Read the log tail; a provider error is not a code failure.
- Check if another provider or model has quota.
- If none, tell the owner and stop the wave.
- If another works, close the row and start a successor worker on another model.
- Never let a worker retry indefinitely on the same error

### Loop guardrails

Small/cheap models can enter infinite think/respond loops. Detect and halt:

- **Repeat output** ≥3 turns (same content/hash) → stop
- **Max-token limit** error ≥2 turns → stop
- **Thinking without a tool call** while context grows for ≥N turns → stop

On detection: stop all work, signal orchestrator with `LOOP_DETECTED`. Orchestrator may: lower the `thinking` level, switch to a different cheap model, escalate to a stronger model for one corrective turn, or branch to a fresh session. **Never retry the same loop.**

## Worker Review

When a worker's process ends, review critically before closing its row.

### Review procedure

1. **Read the log and the report** - `tail -n 60 "$A0LITE_HOME/braid/workers/<id>.log"`, then the report the brief asked for
2. **Verify claims** - Check git diff on the worker's branch, run grep for key patterns, confirm unchanged files are untouched
3. **Check side effects** - No stale processes, no unintended file modifications, no files outside the brief's scope
4. **Re-run the gates yourself** - A claimed exit 0 is a claim, not evidence
5. **Assess quality** - Does the output meet the original task requirements?

### Decision outcomes

- **APPROVED** - merge the branch, then `python3 -m braid workers close <id> --outcome completed`, and capture knowledge with `braid memory add`.
- **REVISION** - a running worker reads no messages after its brief: close it, write the feedback into a new brief, and start a successor worker on it.
- **REJECTED** - `python3 -m braid workers close <id> --outcome failed`, then remove its worktree.

### Failure modes

- **Worker does not respond**: no log growth across two checks - close the row after the timeout.
- **Worker crashes mid-task**: `braid workers check <id>` says not running - read the log, then start a replacement.
- **Orchestrator is busy**: the worker cannot signal back at all, so the report path in the brief is the only channel: always name it.

### What the report must carry

`braid workers close` records only an outcome (`--outcome completed`), so the evidence lives in the worker's report, and the orchestrator re-derives it:

- one row per gate: the exact command and its exit code;
- for a gate that scans a population (files, rows, cases), what it scanned and at which revision, so a later reader can tell a run before `git add` from one after it;
- each claim with the instrument that checked it, not just the conclusion: a search is not a census, and a count is not a decomposition.

A claim whose wording is stronger than its instrument ("every reader gone", grounded on one grep) is the failure this section exists to catch, and here the reviewer catches it, not a script.

## Completion Signal

A worker is one turn: it commits on its branch, writes its report, and exits. There is no signal to send and no pane to close.

- The orchestrator notices the end with `braid workers check <id>` (not running) and the log tail.
- The worker's last duty is the report: what changed, the gates and their exits, and what it could not verify.
- A worker that cannot finish writes why into the report and leaves the tree as it is; the orchestrator closes the row with `--outcome failed` or `--outcome stalled`.

## Context Hygiene

a0lite compacts a long chat itself, and `/compact` is a command the user runs between turns - it is refused while an answer is being made, because it would replace the conversation under the turn. So an agent cannot archive its own context here. What it can do:

- Keep the working set small: read a brief, a log or a diff in slices (`sed -n`, `tail`), not whole.
- Write durable state to disk early: `braid scratchpad set`, `braid journal add`, the report file. Compaction keeps the summary, not your reasoning.
- Split work into short worker turns: a worker gets a fresh context by construction, the cheapest hygiene available here.
- Watch the size: `$A0LITE context` reports what is in use, and a long autonomous loop is the usual cause of growth.

Subagents are responsible for their own context. The orchestrator cannot reach into a worker's window; if a worker's brief is too big, split the brief.

## Session Cascade

When this orchestrator's context is nearly exhausted, hand off instead of fighting:

1. Write a handoff document: goal, open plan, worker rows and their branches, unmerged work, traps learned.
2. Record the durable state first: `braid journal add "handoff: ..."` and `braid scratchpad set "<the plan>"`. After the successor starts, anything only in context is lost.
3. Start the successor on the handoff: a worker (`braid workers start next --brief /abs/handoff.md --cwd <orchestrator-cwd>`) or a fresh chat that reads the document.
4. Close the predecessor row when its process is gone; the successor owns the continuation.

This is a pipeline, not a loop: each session is a fresh stage with a clean window.

## Non-blocking Orchestration

The orchestrator never blocks on a worker. The tool that replaces the timer in this port is `$A0LITE wait`:

1. Start the worker.
2. `$A0LITE wait 10` - the next turn starts by itself in ten minutes - and end the turn with a text-only reply.
3. On the next turn: `braid workers check <id>`, read the log tail, handle the result.
4. Repeat with another wait if the worker needs longer.

A background terminal is the other long surface: a0lite tells you when it ends. Never loop `sleep` calls while waiting on a worker: the loop spins the turn and burns quota, and the wait is the wake-up.

### Wake-up discrimination

- **Wait elapsed**: a system wake-up. Check the worker rows and the scratchpad, continue pending work.
- **User message**: actual input. Respond normally.

When woken by a wait: do not assume the user replied. Re-read the scratchpad and the worker rows, then continue without user interaction.

## Workspace Hygiene

### One workspace per project

Each project gets one worktree group. Do not create a duplicate worktree for a branch that is already checked out: git refuses the second checkout, and the error is the rule working.

### Clear worker naming

- `w<number>` - the orchestrator's own wave worker ids
- `<role>-<task>` - a worker started for one job
- `worker/<id>/<slug>` - one branch per worker

### Close stale workers

When a worker finishes, close its row and remove its worktree. `braid workers list` shows what is still running; `braid worktrees list` shows what is still on disk.

## Subagent Hygiene

Workers are ephemeral: created, do their work, cleaned up. Stale rows accumulate as registry entries, open worktrees, abandoned branches and orphaned processes.

### Fleet status at a glance

```bash
python3 -m braid workers list          # one row per worker, with whether its process runs
python3 -m braid worktrees list        # the trees on disk
```

The registry is the claim; the process table proves liveness (`alive` in the row); git proves commits and dirty state in each tree; the filesystem proves the deliverable exists. None is trustworthy alone.

Flags worth acting on:

| Flag | Means | Do |
| --- | --- | --- |
| row running, no log growth | stalled or dead | read the log tail; close with `--outcome stalled` |
| row not running, not closed | process ended without a close | `braid workers close <id> --outcome <what the log shows>` |
| deliverable on disk, row running | may be done | read the report, review the branch, close |
| deliverable missing after "done" | false done | close as failed; the report was untrue |

### Periodic sweep

At regular intervals (every few turns, or when spawning new work):

1. `braid workers list` - close rows that are not running.
2. `tail` each live worker's log - kill nothing that is progressing.
3. `braid worktrees list` - remove trees whose branch is merged or abandoned (`braid worktrees remove <path>`, `--force` only when you know what is in it).
4. `ps aux | grep a0lite | grep -v grep` - a process in a removed tree's directory is orphaned; kill it.

### Branch cleanup

```
git branch -d worker/<id>/<slug>
git push origin --delete worker/<id>/<slug>   # if previously pushed
git branch -D worker/<id>/<slug>              # only for a crashed, abandoned worker
```

### Orphaned process cleanup

```
ps aux | grep a0lite | grep -v grep
pkill -f 'a0lite.*<pattern>'   # cautiously
```

### Recommended cadence

| Situation | Action |
| --- | --- |
| After every worker completion | Close the row, merge or abandon, remove the tree, delete the branch |
| Before spawning a new worker | Quick sweep: stale rows, trees, branches |
| At session start | Check rows left from previous sessions |
| Weekly | Clean merged worker branches |

## Handoff to a Successor

A running process keeps the modules and settings it booted with, so a fresh process is the only way to pick up a new build, a changed setting, or a new model. The orchestrator may hand over whenever that is what the work needs; it does not wait for a crisis.

Reach for it when:

- a newer build exists than the one this process booted with,
- settings or model changed and the running process cannot see them,
- the seat is wedged, or its context is exhausted past recovery,
- the owner asks for it.

Not a first resort for a long session: a handover costs a boot, a re-derivation of every claim, and a window in which neither seat fully owns the work.

1. **Finish the durable writes first.** The journal and the scratchpad are the record; anything only in context is lost after the handoff.
2. **Write the handoff document.** Goal, live worker rows and branches, open work with paths, traps learned.
3. **Start the successor** on it (a new worker or a fresh chat) and let it re-derive its boot claims from its own instruments.
4. **Verify from its output.** A successor on a different build than the one you meant to hand to has not picked up the change; stop there.
5. **Stand down.** Close your row when its process is gone and touch nothing after.

The journal is the transfer record: an intention line before the successor starts, an outcome line once the predecessor is gone. An intention with no outcome is an unfinished handover.

## Next-Task Selection

After every worker is closed, decide what to do next. Do not guess - use this procedure:

1. **scratchpad** - `python3 -m braid scratchpad get`: open plan items, incomplete tasks
2. **parking lot** - deferred items, blocked tasks
3. **user priorities** - what did the owner last ask for? Does anything remain unaddressed?
4. **memory** - `python3 -m braid memory search <words>` for patterns, goals, or constraints related to the project
5. **project state** - the project directory for changes, errors, or signals (`git status`, worker rows)
6. **present options** - offer the owner a ranked list of next steps. Let them choose; do not self-assign without confirmation.

This procedure prevents autonomous drift. Always end with the user deciding.
