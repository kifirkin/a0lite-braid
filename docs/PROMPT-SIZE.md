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

Measured 2026-12-18 from an a0lite-braid worktree whose path is 59 characters long, Python
3.15.2, a0lite checkout `ff6bf49`, Darwin x86_64. The `<cwd>` and `<braid>` rows carry that
worktree's absolute path and the catalog carries its skill paths; another path moves them by tens
of characters.

| Region | Characters | Tokens (est.) |
| --- | ---: | ---: |
| base prompt (`prompts/system.md`) | 1,096 | 274 |
| `<cwd>` | 102 | 26 |
| `<context>` (AGENTS.md) | 3,474 | 869 |
| `<skills>` (catalog) | 4,509 | 1,128 |
| `<date>` | 20 | 5 |
| `<image>` | 46 | 12 |
| `<braid>` | 1,327 | 332 |
| **system prompt** | **10,688** | **2,672** |
| tools schema (`terminal`) | 989 | 248 |
| messages (JSON) | 10,895 | 2,724 |
| **request body (JSON)** | **11,991** | **2,998** |

The fifteen skill descriptions under `.a0lite/plugins/braid/braid/skills/` were cut from 5,123 to
2,081 characters, one sentence each. The same test in the same worktree before that change read
`<skills>` 7,536, system prompt 15,069, request body 16,412: the catalog lost 3,042 characters
and the request body 3,082, the other 40 being the em dash and arrows JSON escaping had
expanded. An earlier record here, measured 2026-12-15 at a 49-character worktree path, read
`<cwd>` 92, `<braid>` 1,317 and `<skills>` 7,401: the nine characters of path account for 9, 9
and 135 of the difference. Its `<context>` was 4,707 against 4,830, the 114 characters
`AGENTS.md` gained plus the same nine in the file tag.

This pass trimmed `AGENTS.md` from 4,645 to 3,288 characters in a 59-character worktree path,
one more than the record above: `<skills>` is 4,509 rather than 4,494 (the fifteen repository
skill paths each one character longer), `<cwd>` 102 and `<braid>` 1,327. At the parent revision
`3cee302` in the same worktree the test read `<context>` 4,831, system prompt 12,045 and request
body 13,348; after the change, `<context>` 3,474, system prompt 10,688 and request body 11,991.
Between the two runs in this worktree every section row but `<context>` is unchanged.

The section rows are the text between a section's tags; the wrappers (`\n\n<name>\n` … `\n</name>`)
are counted in the system prompt row only. `messages` is the system message and the user's message
(12 characters) as JSON; the request body adds the model name and the stream flags to it.

## Where it goes

- `<skills>` is 42% of the system prompt (4,509 of 10,688). One line per skill:
  `<SKILL.md path> | <title> | <description>`. Of the 16 lines here, the descriptions are 2,255
  characters (a0lite keeps at most 500 of each) and the absolute paths 1,844. Every
  skill added to `skills/` costs its line; a shorter description in a `SKILL.md` front matter is
  the lever on the rest.
- `<context>` is the project's `AGENTS.md` verbatim, in `<file path=...>` tags: 3,474 characters,
  3,288 of them the file. It is the second largest region and the one this repository edits most.
- The base prompt is a0lite's own (`prompts/system.md`, 1,096); the `<braid>` section is
  `prompts/braid.md` with the CLI invocation substituted (1,326).
- The tools schema is a0lite's single `terminal` tool, its description and argument schema (989).
- `<cwd>`, `<date>` and `<image>` are tens of characters each.

## Budget

The test holds a ceiling of 5,000 estimated tokens for the whole request body, against the 2,998
measured here. It is a ceiling, not a target: a change that crosses it is a prompt-budget
decision, so raise it only together with this table. The failure message says the same.

## Limits

- The `<cwd>`, `<braid>` and `<skills>` regions carry absolute paths: another worktree name or
  Python installation moves them by tens of characters. Compare region by region, not only the
  total.
- One turn without a tool call: the results of a longer turn are not in this request.
- The stub model answers in one event; nothing here measures the reply.
