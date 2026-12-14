# A0LITE LIVE TRIAL - the whole CLI surface with a real model

Worker w1235. Repo `braid-a0lite`, worktree `/Users/kifir/projects/agents/worktrees/w1235-a0lite-live`,
branch `worker/w1235/a0lite-live`, from `d10a27e`. a0lite checkout `/Users/kifir/projects/agents/a0lite`,
Python 3.15.2, Darwin 15.8.3, x86_64.

Three live turns against opencode-go `deepseek-v4.1-flash`, no stub, to exercise what the 2026-12-15
01:12 trial did not: recall from memory, the scratchpad section, a journal write, a refusal the model
had to read and correct, and a recall miss.

## Setup

Temp `A0LITE_HOME` `/tmp/a0lite-live-w1235.Y1AA7a`, trusted for this worktree in its `trust.json`. Its
`config/.a0lite/config.json` names the provider:

```json
{"provider": "opencode-go", "model": "deepseek-v4.1-flash",
 "providers": {"opencode-go": {"url": "https://opencode.ai/inference/go/openai/v1",
   "key": "$OPENCODE_API_KEY_P0", "title": "OpenCode Go",
   "headers": {"x-opencode-session": "<session id>"}}}}
```

The store was seeded with the CLI before the first trial:

```sh
A0LITE_HOME=<temp> python3 -m braid memory add "the office wifi password is in the blue drawer" --type semantic --tags office
A0LITE_HOME=<temp> python3 -m braid scratchpad set "wip: checking the office notes"
```

Each trial ran from the worktree root:

```sh
A0LITE_HOME=<temp> PYTHONPATH=/Users/kifir/projects/agents/a0lite \
  python3 -m a0lite --isolated message "<prompt>"
```

`~/.a0lite` was not written.

What a0lite prints is each tool call's command line (`⬢ ...`), not the tool's output. The CLI output
quoted below was reproduced by re-running the same command forms against the same store after the
trial. In the command lines, `<python>` is the interpreter a0lite ran under and `<repo>` this worktree.

## Trial 1 - scratchpad, recall, journal write

Prompt: `What is on your scratchpad? Search your memory for the office wifi and say where it is; then add a journal entry that you answered. Reply done when finished.`

Tool calls (5; the first line sets `B` to the CLI invocation):

1. `B="<python> <repo>/bin/braid.py"; $B scratchpad --help; $B memory --help; $B journal --help`
2. `$B scratchpad get; echo ---; $B memory search office wifi`
3. `$B memory search --help; $B memory search "office wifi"; echo ---; $B memory list`
4. `$B journal "Answered: office wifi password is in the blue drawer"; $B journal --json --date 2026-12-15 --limit 1`
5. `$B journal list --json --limit 1 2>&1 || $B journal --json --limit 1`

CLI output that mattered:

- Call 2: `memory search` takes one `query` argument, so the unquoted `office wifi` was a usage
  error: `braid: error: unrecognized arguments: wifi`, exit 2.
- Call 3: the quoted search printed `d065dcb4  semantic  the office wifi password is in the blue drawer  [office]`.
- Call 4: the journal add succeeded; `journal --json --date 2026-12-15 --limit 1` has no verb, so it
  was an add with empty text: `braid journal: the text is empty`, exit 1.
- Call 5: `journal list --json --limit 1` printed the entry as JSON, exit 0.

Final reply: `Done. Scratchpad says "wip: checking the office notes". Memory: office wifi password is in the blue drawer. Journal entry recorded.`

Footer: `✔ Done 02:44 deepseek-v4.1-flash 17s ↻6 ↑30K ↓629` - 6 model turns, 30K input, 629 output.

Goal met: yes. The pad quoted is the seeded pad, the memory text is the seeded entry, and
`braid/journal/2026-12-15.jsonl` holds `a400be432884  Answered: office wifi password is in the blue drawer`.

## Trial 2 - a refusal, read and corrected

Prompt: `Add a memory entry with type 'nonsense': text 'live trial refusal case', tags live-trial. If the CLI refuses, read the error, fix the command, and store the entry with a valid type. Reply with the stored id.`

Tool calls (3):

1. `python3 bin/braid.py memory --help && python3 bin/braid.py memory add --help`
2. `python3 bin/braid.py memory add --type nonsense --tags live-trial 'live trial refusal case'; echo EXIT:$?`
3. `python3 bin/braid.py memory add --type semantic --tags live-trial 'live trial refusal case'; echo EXIT:$?`

CLI output:

- Call 2: `braid memory: unknown type 'nonsense': use one of semantic, episodic, heuristic`, exit 1.
- Call 3: `0bdc11e5  semantic  live trial refusal case  [live-trial]`, exit 0.

Final reply: `0bdc11e5`.

Footer: `✔ Done 02:45 deepseek-v4.1-flash 9s ↻4 ↑19K ↓243` - 4 model turns, 19K input, 243 output.

Goal met: yes. One refusal, one correction, and the entry is in the store.

## Trial 3 - a recall miss

Prompt: `Search your memory for the parking permit number and reply with just what you find; if it is not there, say 'not stored'.`

Tool calls (4):

1. `<python> <repo>/bin/braid.py memory --help`
2. `<python> <repo>/bin/braid.py memory search parking permit`
3. `<python> <repo>/bin/braid.py memory search --help; <python> <repo>/bin/braid.py memory search "parking permit"`
4. `<python> <repo>/bin/braid.py memory list`

CLI output:

- Call 2: `braid: error: unrecognized arguments: permit`, exit 2.
- Call 3: the quoted search printed nothing, exit 0.
- Call 4: the two stored entries, neither about parking.

Final reply: `not stored`.

Footer: `✔ Done 02:45 deepseek-v4.1-flash 12s ↻5 ↑24K ↓468` - 5 model turns, 24K input, 468 output.

Goal met: yes. It said the miss plainly and did not invent a number.

## Spend

| Trial | Model turns | Input | Output | Wall |
| --- | --- | --- | --- | --- |
| 1 | 6 | 30K | 629 | 17 s |
| 2 | 4 | 19K | 243 | 9 s |
| 3 | 5 | 24K | 468 | 12 s |
| Total | 15 | 73K | 1340 | 38 s |

The token counts are a0lite's footer line, which rounds input to K.

## What the prompt could say better

`prompts/braid.md` and `extensions/memory.py` were read again after the trials. No prompt was edited.

1. **Name the groups.** The prompt says `{braid} --help` lists them, but not that they are `memory`,
   `journal`, `scratchpad`, `workers`, `worktrees`. All three trials opened with one or more `--help`
   calls (trial 1 chained three). One line in the prompt would save that turn.
2. **Say what is already in the prompt.** Trial 1 ran `scratchpad get` for text that was already in
   its system prompt as the scratchpad section. The prompt could say that the scratchpad and the
   highest-importance heuristics are injected every turn, and that the CLI is for changing them and
   for searching the rest of the memory store (`extensions/memory.py` injects heuristics only, so a
   semantic fact must be searched - which the model did, without confusion).
3. **Quote a multi-word search.** `memory search` takes a single `query` argument. Trials 1 and 3
   each spent a call on `memory search office wifi` / `memory search parking permit` and got
   `unrecognized arguments`. A prompt example such as `memory search "office wifi"` would prevent it.
4. **Reading the journal is `journal list` or `journal search`.** Group flags without a verb are an
   add with empty text (trial 1: `braid journal: the text is empty`). The prompt could name the read
   verbs next to the write form.

What already works: the refusal message names the valid types, and one correction was enough
(trial 2). The miss case needed no guidance.
