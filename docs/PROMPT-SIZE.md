# The size of the boot prompt

What one a0lite turn costs before the user has said anything: the request body a0lite sends on
boot, read back region by region. The instrument is `tests/test_e2e_prompt_size.py`; this file is
the record it prints.

## The instrument

The test boots the real a0lite against the boot smoke's stub model (`tests/test_e2e_boot.py`),
keeps the request body, and splits the system prompt into its base and its `<name>` sections.
`A0LITE_HOME` and `HOME` are both temporary and empty, so the catalog carries only the skills this
repository and the a0lite installation bring, never the user's `~/.agents/skills`: what it lists
does not depend on who runs the test. One turn, one request, no tool call.

```sh
python3 -m unittest tests.test_e2e_prompt_size -v
```

Tokens are estimated at four characters each. That is a comparison between revisions, not a
provider's count.

## The measurement

Measured 2026-12-15 from a a0lite-braid worktree, Python 3.15.2, a0lite checkout `ff6bf49`,
Darwin x86_64. The `<cwd>` and `<braid>` rows carry that worktree's absolute path; another path
moves them by tens of characters.

| Region | Characters | Tokens (est.) |
| --- | ---: | ---: |
| base prompt (`prompts/system.md`) | 1,096 | 274 |
| `<cwd>` | 92 | 23 |
| `<context>` (AGENTS.md) | 4,707 | 1,177 |
| `<skills>` (catalog) | 7,401 | 1,851 |
| `<date>` | 20 | 5 |
| `<image>` | 46 | 12 |
| `<braid>` | 1,317 | 330 |
| **system prompt** | **14,793** | **3,699** |
| tools schema (`terminal`) | 989 | 248 |
| messages (JSON) | 15,040 | 3,760 |
| **request body (JSON)** | **16,136** | **4,034** |

The section rows are the text between a section's tags; the wrappers (`\n\n<name>\n` … `\n</name>`)
are counted in the system prompt row only. `messages` is the system message and the user's message
(12 characters) as JSON; the request body adds the model name and the stream flags to it.

## Where it goes

- `<skills>` is half of the system prompt (7,401 of 14,793). One line per skill:
  `<SKILL.md path> | <title> | <description>`. Of the 16 lines here, the descriptions are 5,297
  characters (a0lite keeps at most 500 of each) and the absolute paths 1,694. Every
  skill added to `skills/` costs its line; a shorter description in a `SKILL.md` front matter is
  the lever on the rest.
- `<context>` is the project's `AGENTS.md` verbatim, in `<file path=...>` tags: 4,707 characters,
  4,531 of them the file. It is the second largest region and the one this repository edits most.
- The base prompt is a0lite's own (`prompts/system.md`, 1,096); the `<braid>` section is
  `prompts/braid.md` with the CLI invocation substituted (1,317).
- The tools schema is a0lite's single `terminal` tool, its description and argument schema (989).
- `<cwd>`, `<date>` and `<image>` are tens of characters each.

## Budget

The test holds a ceiling of 5,000 estimated tokens for the whole request body, against the 4,034
measured here. It is a ceiling, not a target: a change that crosses it is a prompt-budget
decision, so raise it only together with this table. The failure message says the same.

## Limits

- The `<cwd>` and `<braid>` regions carry absolute paths: another worktree name or Python
  installation moves them by tens of characters. Compare region by region, not only the total.
- One turn without a tool call: the results of a longer turn are not in this request.
- The stub model answers in one event; nothing here measures the reply.
