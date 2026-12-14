---
name: skill-authoring
description: "Use when a skill has to be written, repaired or retired in this port: a SKILL.md a0lite does not list, a skill nobody opens, a body nobody follows, or a shipped skill with no read evidence. Produces the file and the run that proves it. Not for an ordinary text change or a single tool call fix."
validated: 2026-11-02
verdict: UNVALIDATED
triggers:
  - "create a skill"
  - "new skill"
  - "author a skill"
  - "write a skill.md"
  - "write the skill.md"
  - "skill frontmatter"
  - "trigger phrases"
  - "skill never fires"
  - "skill does not fire"
  - "skill fires on everything"
  - "retire a skill"
---

# Skill Authoring

A skill is two artifacts in one file: a declaration the matcher reads, and a procedure an agent follows. Both halves are machine-checked in this repository, and a file can satisfy one while failing the other. Author against the check, not against the last skill you happened to open.

## Is a skill the right carrier?

Two questions, in order.

1. **Does the situation recur?** A skill is a prediction that this situation will come up again, in another session, with no memory of this one. One-off advice belongs in the session.
2. **Is the knowledge a judgment rule?** If a test, a lint or a type can enforce it, add the check where the invariant lives and say nothing here. A skill that restates an enforceable rule trains agents to treat prose as the requirement; the check is what actually fails.

A skill that answers yes to both is worth its file. A skill that answers no to either is a comment with a frontmatter block.

## Step 1: capture the failing baseline

Run one realistic task without the skill, in a fresh context, and keep what goes wrong word for word. If the run does the right thing, stop: there is nothing to teach, and the file you were about to write would be decoration. The failures are the body's outline. One run per claim; a failure nobody observed is a failure you invented.

This is the cheapest gate in the process and the one most often skipped. Its cost is one run. Its value is that every later sentence can point at something an agent actually did.

## Step 2: frontmatter is the interface

Five fields appear in the frontmatter, and in this port only the first two are read:

| Field         | Read by                 | Rule                                                                                                 |
| ------------- | ----------------------- | ---------------------------------------------------------------------------------------------------- |
| `name`        | discovery, catalog title | equals the directory name; `a-z`, `0-9`, hyphen                                                      |
| `description` | catalog line             | one line, at most 500 chars, and it must name a situation (`Use when ...`); a topic list never earns the open |
| `triggers`    | nothing in a0lite        | the source pack's matcher data; carried as provenance, tune nothing here                               |
| `validated`   | nothing in a0lite        | an ISO date from the source pack's audit                                                              |
| `verdict`     | nothing in a0lite        | the source pack's audit verdict                                                                       |

Four traps follow.

- **The description must not summarize the workflow.** An agent that reads a workflow summary follows the summary and skips the body: a description saying "code review between tasks" produced one review where the body specified two. Conditions only, in the description; the procedure belongs in the body.
- **500 characters is the cap.** a0lite keeps `DESCRIPTION = 500` characters of a description and silently drops the rest (`a0lite/extensions/skills.py`). Count yours.
- **A folded block works, an empty first line does not.** The reader joins indented continuation lines, so `description: >-` followed by indented text reads correctly; a `description:` with nothing on its line and unindented text below reads as empty. One line is simplest.
- **The folder name is the key.** Two skills with the same folder name in different roots: the closer root wins and the other is invisible. A plugin skill loses to a project skill.

## Step 3: the description is the selector

There is no matcher in a0lite: the catalog lists every skill, and the model decides from the description alone whether to open the file (`a0lite/extensions/skills.py`). The description is the only thing to tune; a phrase list is dead metadata here.

- **Name the situation, not the subject.** "Use when a worker's log ends in a provider error" beats "workers": the subject word appears in unrelated prompts and selects nothing.
- **A phrase is one wording, not a family.** If you keep `triggers:` for provenance, declare the wordings a real prompt used; the articles and verbs are part of the phrase.
- **Two skills with one description theme are a coin flip.** Nothing ranks them here: the model sees both lines and chooses arbitrarily, so make each description distinct.

## Step 4: the body

- **Mechanism before instruction.** One sentence on why the step exists, then the step. A rule whose reason is on the page survives contact with a case the author did not anticipate.
- **Name the artifact, not the intention.** "Write the row into the ledger" is actionable; "record the decision" is not.
- **Name no tool the reader cannot call.** In this port the only tool is `terminal`; everything else is a command run through it (`$A0LITE ...`, `python3 -m braid ...`, `git`, `rg`). A skill that names a tool a0lite does not have teaches the agent to invent the missing call, which is worse than teaching nothing. No validator catches this here: the audit and the reviewer do.
- **Lead with the situation and the mechanism.** The body is read whole once the file is opened, and the first paragraph decides whether it is followed.
- **Ship no code in the skill.** The plugin's folders hold exactly one `SKILL.md` (`tests/test_skills.py`), so logic belongs in `braid/` and the skill names the command.

## Step 5: run the gate

From the repository root:

1. `python3 -m unittest discover -t . tests` - `tests/test_skills.py` reads every `SKILL.md` the way a0lite does: name and description present, name equals the folder, only `SKILL.md` in the folder.
2. **Tamper test.** Break one field on purpose (drop the description), run the gate, read the failure by name, restore the file. A green run you have never watched fail is a claim about the gate, not about the file.
3. **Check the catalog.** `$A0LITE info` lists the skills a0lite discovered; `$A0LITE reload` after a change.

## Step 6: prove it is opened

There is no matcher to probe here: "fires" means "was opened and followed". Measure it with `skill-usage` (SKILL.md reads in chat scrollback), and run the same task with and without the skill in a fresh context. Write the prompts down before you look at the results. A skill with no read evidence is `UNVALIDATED`, never `KEEP`, and one session with zero reads is not a trend.

## Retire or merge

a0lite reads no `status:` or `successor:` field: a deprecated file still costs a catalog line and can still be opened. Retiring a skill here means deleting the folder and recording the verdict and its reason in the audit doc (`docs/SKILLS-AUDIT-2026-12-14.md`).

Merging is usually the better move: move the surviving instruction into the successor, delete the folder, record the move. A pointer file that exists so a search for the old name lands somewhere is not worth a catalog line in this port, because nothing searches skill names.

## Match the form to the failure

The form of the guidance is a decision, not a style preference. The same wording that fixes one failure type measurably worsens another.

| Baseline failure                                            | Right form                                              | Wrong form                            |
| ----------------------------------------------------------- | ------------------------------------------------------- | ------------------------------------- |
| Skips a known rule under pressure                           | prohibition, rationalization table, red-flag list       | soft guidance ("prefer", "consider")  |
| Complies but the output has the wrong shape                 | a recipe stating what the output is, its parts in order | a prohibition list                    |
| Omits a required element from something it already produces | a required field in the template it fills               | a reminder in prose near the template |
| Behavior should depend on a condition                       | a conditional on an observable predicate                | an unconditional rule plus exemptions |

Two corollaries hold across all four: a nuance clause ("don't X unless it matters") reopens the negotiation the rule was meant to close, and an exemption clause does not scope: "this limit does not apply to code blocks" still suppresses code blocks.

## Symptom to fix

| Symptom                            | Mechanism, and the fix                                                                                  |
| ---------------------------------- | ------------------------------------------------------------------------------------------------------- |
| Never opened                       | the description names a topic instead of a situation; rewrite the description                            |
| Read, then ignored                 | the description summarized the workflow, so the agent followed the summary; strip it to conditions      |
| Body advice ignored under pressure | a discipline failure answered with soft guidance; switch to prohibition plus rationalizations           |
| Same helper rewritten every run    | the skill is missing its instrument; move it into `braid/` and name the command                        |
| Description cut off                | over 500 characters; the tail was silently dropped by the reader                                       |

## What this skill does not cover

It does not supply the domain knowledge the skill teaches, and it does not run the experiment loop that compares two versions of a body; that measurement belongs to meta-improvement, and the adoption counters belong to skill-usage. This file only makes the carrier correct.
