---
name: skill-usage
description: "Measure skill adoption in this port from chat scrollback: per-skill read counts, conversion from a catalog line to a read, and active or never-read buckets. Use when deciding keep, refresh or prune for a skill, taking before/after numbers around a skill change, or reporting adoption. Do NOT use for general research or project metrics outside the skills subsystem."
triggers:
  - "skill adoption"
  - "skill usage"
  - "skill_stats"
  - "needs-refresh"
  - "adoption report"
validated: 2026-09-09
verdict: KEEP
---

# Skill Usage: Measuring Skill Adoption

Skill loading is unmeasured by a0lite. This skill turns "skills are barely used" from an owner observation into a number you can act on, computed from what is already on disk.

The validation-first stance: **a zero-evidence skill must NOT be KEEP.** Every skill is suspect until measured. This skill is the measurement instrument; `meta-improvement` is the evolution engine. Run this first, feed the result to `meta-improvement`.

## When to use

- Checking whether skills are being used (adoption report).
- Deciding keep / needs-refresh / prune for a skill or the whole pack.
- Validating whether a skill improvement changed usage.
- Answering "is skill X used?" with data, not vibes.

## Step 1: Count reads in chat scrollback (the only evidence a0lite leaves)

a0lite has no per-skill counters and no matcher: every description is in the system prompt, and the only evidence of use is that an agent read the file. Chats are on disk at `$A0LITE_HOME/chats/<id>/scrollback.jsonl`, one JSON object per line with `kind` (`in`/`out`/`err`) and `text`; tool calls and their results are in the `out`/`err` text, so a read of a skill file leaves its path there.

```bash
grep -oh 'skills/[a-z0-9-]*/SKILL.md' "${A0LITE_HOME:-$HOME/.a0lite}"/chats/*/scrollback.jsonl \
  | sort | uniq -c | sort -rn
```

One line per skill opened at least once. A skill absent from the output was never opened in any chat on this machine.

To date the reads, one chat at a time:

```bash
for chat in "${A0LITE_HOME:-$HOME/.a0lite}"/chats/*/; do
  echo "$(basename "$chat"): $(grep -oh 'skills/[a-z0-9-]*/SKILL.md' "$chat/scrollback.jsonl" | sort -u | tr '\n' ' ')"
done
```

**This is a floor estimate, not a precision signal** - a read counts whether it helped or not, and a path also appears when you grep or list the skills folder yourself. Use it to confirm a skill is opened at all, never to prove disuse.

## Step 2: Emit the table and bucket

| skill    | reads | bucket |
| -------- | ----- | ------ |
| research | 2     | active |
| meme     | 0     | prune  |

Buckets (validation-first):

- **active** - read at least once this measurement window.
- **needs-refresh** - in the catalog but never read: the description is the only pre-load view, and it is not selling the skill.
- **prune** - never read across a full window: the skill is not part of how this port works.

There is no outcome proxy to join here - no per-turn stability metric exists - so the only comparison is the delta between two windows. State the window.

## Step 3: Persist and feed the loop

1. `python3 -m braid memory add "<the table>" --tags skill-usage` so the next measurement has a baseline.
2. Hand the `needs-refresh` and `prune` rows to `meta-improvement` - it owns the evolution/archive loop.
3. If a skill is listed but never opened, the fix is usually the **description** (the model's only pre-load view of the skill) - tighten it, don't rewrite the body.

## Failure modes

- **One session is not a trend.** A single session with zero loads proves nothing; measure across a window (e.g. a week) before pruning.
- **Absence of evidence ≠ evidence of absence.** No counter hit can mean the skill was never relevant, not that it is bad. The honest tag is "unvalidated", not "useless".
- **Don't prune on a whim.** Rotation is scheduled, not one-off: prune, record the verdict and its reason in the audit doc, then delete the folder in the same change.
