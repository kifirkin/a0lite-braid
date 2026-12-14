---
name: subagent-verification
description: "Verify changes by spawning an isolated subagent before merging. Use when: modifying braid core or contrib, running tests after edits, validating that an integration doesn't break existing functionality. Covers: spawn-and-verify workflow, test-gate integration, failure diagnosis, and merge gates."
triggers:
  - "verify worker"
  - "isolated subagent"
  - "verifier subagent"
  - "verify before merging"
  - "spawn a verifier"
validated: 2026-08-16
verdict: IMPROVE
---

# Subagent Verification

Before merging braid changes, spawn an isolated subagent to run tests and verify the build. The subagent operates in a clean context - no contamination from your editing session.

## Principle

An agent that modifies code is NEVER the agent that verifies it.

Isolation prevents:

- **Confirmation bias**: the editing agent remembers what it intended and reads tests in light of that intent
- **Context pollution**: leftover state from the edit session influences the verification pass
- **Hidden assumptions**: the editing agent knows which tests "should" pass; the verifier only knows what passes

## Workflow

```
1. Make changes in your session
2. Commit (or stash) locally so the verifier has a clean starting point
3. Spawn a subagent at the same CWD
4. Subagent runs: typecheck → build → test
5. Subagent reports results
6. If all pass: merge. If any fail: fix and repeat from step 1.
```

## Quick Spawn

Spawn the verifier as a worker - the terminal is the only tool here:

```bash
python3 -m braid workers start v1 --brief /abs/verify-v1.md --cwd /abs/wt-w1
```

The brief is the whole context, so it carries the gates and the report format:

```
Run the full check in /abs/wt-w1 on branch <branch>: the unit tests, the byte-compile check,
and `git diff --stat <base>..HEAD`. Report each step as PASS or FAIL with its exit code and
the failing lines. Do not fix anything; a failure is the answer.
```

## Verification Script

For a repeatable verification gate, keep the checks in one script under the project's `scripts/` directory, so the verifier and the orchestrator run the same thing:

```sh
#!/bin/sh
# verify-local.sh: the same checks as CI, against local changes. Exit 0 only when all pass.
set -u
failed=0
run() { echo "== $*"; "$@" || failed=1; }
run python3 -m unittest discover -t . tests
run python3 -m compileall -q braid .a0lite/plugins/braid/braid
[ "$failed" -eq 0 ] && echo "all gates pass" || echo "gates failed"
exit "$failed"
```

The script is a claim like any other: watch it fail once before you trust it green.

## CI Integration

If the project defines a CI pipeline, the verification gate mirrors it. Run the script locally before pushing:

```bash
sh scripts/verify-local.sh
# If all pass: git push
# If any fail: fix and re-run
```

## Failure Diagnosis

When a gate fails in the subagent:

| Symptom                                   | Likely Cause                                    | Fix                                                                          |
| ----------------------------------------- | ----------------------------------------------- | ---------------------------------------------------------------------------- |
| Type error in a file you didn't edit      | Pre-existing issue; verify it's not your change | `git stash` and re-run to compare                                            |
| Test fails in subagent but passes locally | Environment difference                 | Compare `A0LITE_HOME`, Python version and installed packages                  |
| Build fails after your edit               | Missing dependency or broken import             | Check the error message for the exact file                                   |

## Merge Gate

Only merge when ALL gates pass in the subagent:

```
PASS Type check
PASS Check docs
PASS Check deps
PASS Build
PASS Test
```

If any gate fails, do NOT merge. Fix the issue, re-verify, then merge.
