---
name: agent-testing
description: "Run and evaluate a0lite agents programmatically: drive `a0lite acp` (JSON-RPC over stdin/stdout), parse session updates, run multi-trial benchmarks, and verify tool execution results. Use when building a test harness for an agent, benchmarking or comparing agent configurations and models, asserting on the tool calls an agent made, or extracting structured results from agent runs."
triggers:
  - "rpc mode"
  - "agent benchmark"
  - "test harness"
  - "multi-trial"
  - "tool execution verification"
validated: 2026-09-09
verdict: KEEP
---

# Agent Testing

Test agent behavior programmatically. a0lite speaks ACP (Agent Client Protocol) on stdin and stdout: you send JSON-RPC objects, one per line, and receive replies and `session/update` notifications back. The implementation is a0lite's `acp` plugin (`a0lite/plugins/a0lite/acp/extensions/acp.py`).

---

## ACP Mode

```bash
a0lite acp
```

The process is the router: one JSON-RPC object per line on stdin and stdout. Each session is a worker process of its own, started when the session is new or resumed. In a checkout without an installed a0lite, use `python3 -m a0lite acp` with the a0lite folder on `PYTHONPATH`.

---

## Protocol

**Handshake** (measured 2026-12-14 against a0lite 0.11.3):

```json
{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}
{"jsonrpc":"2.0","id":2,"method":"session/new","params":{"cwd":"/path/to/project","mcpServers":[]}}
```

`initialize` answers with `protocolVersion`, `agentCapabilities` and `agentInfo`. `session/new` answers with `sessionId` and `configOptions` (the model).

**A turn:**

```json
{"jsonrpc":"2.0","id":3,"method":"session/prompt","params":{"sessionId":"<id>","prompt":[{"type":"text","text":"Run echo hi."}]}}
```

The reply is `{"result":{"stopReason":"end_turn"}}` (or `cancelled`). `session/cancel` interrupts; `session/set_config_option` with `configId: "model"` picks the model for the session.

**Notifications** arrive as `session/update` with a `sessionUpdate` kind:

| Kind | Carries |
| --- | --- |
| `agent_message_chunk` | streamed assistant text: `content: {type: "text", text}` |
| `tool_call` | a tool call starting: `toolCallId`, `title`, `status: "in_progress"` |
| `tool_call_update` | the same call ending: `status` `completed` or `failed` |

Measured with a stub model that asked for `terminal echo hi`: `tool_call {"toolCallId":"1","title":"echo hi","status":"in_progress"}`, then `tool_call_update {"status":"completed"}`, then `agent_message_chunk`. The `title` is the assertion surface for "did the agent run the command".


## Python Harness

Verified shape (handshake and one prompt):

```python
import subprocess, json, select, os, tempfile

# Isolated home keeps settings and chats out of the default location
home = tempfile.mkdtemp()

proc = subprocess.Popen(
    ["a0lite", "acp"],  # or [sys.executable, "-m", "a0lite", "acp"] with the checkout on PYTHONPATH
    stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
    text=True,
    env={**os.environ, "A0LITE_HOME": home},
)

def send(message):
    proc.stdin.write(json.dumps(message) + "\n"); proc.stdin.flush()

def read(timeout=60):
    ready, _, _ = select.select([proc.stdout], [], [], timeout)
    if not ready:
        raise TimeoutError("no line from a0lite acp")
    return json.loads(proc.stdout.readline())

def request(id, method, params=None):
    send({"jsonrpc": "2.0", "id": id, "method": method, "params": params or {}})
    events = []
    while True:
        message = read()
        if message.get("id") == id:
            return message, events
        events.append(message)

request(1, "initialize")
opened, _ = request(2, "session/new", {"cwd": os.getcwd(), "mcpServers": []})
reply, events = request(3, "session/prompt", {
    "sessionId": opened["result"]["sessionId"],
    "prompt": [{"type": "text", "text": "task"}],
})

proc.stdin.close(); proc.wait(timeout=30)
```


---

## Extract Code from Response

````python
import re
match = re.search(r'```(?:javascript|js|python)\n(.*?)```', final_text, re.DOTALL)
code = match.group(1).strip() if match else None
````

---

## Test Code Correctness

```python
import tempfile, subprocess

def test_code(code, test_code):
    tmpdir = tempfile.mkdtemp()
    with open(f"{tmpdir}/solution.js", "w") as f: f.write(code)
    with open(f"{tmpdir}/test.js", "w") as f: f.write(test_code)
    result = subprocess.run(["node", "test.js"], capture_output=True, text=True, cwd=tmpdir, timeout=10)
    return result.returncode == 0
```

---

## Timeout

```python
import signal
def timeout_handler(signum, frame): raise TimeoutError()
signal.signal(signal.SIGALRM, timeout_handler)
signal.alarm(60)
try:
    # ... run agent ...
finally:
    proc.kill(); proc.wait()
```

---

## Benchmark Template

Two arms, one difference: in this port the configuration is usually the plugin (a cwd with `.a0lite/plugins/braid`) versus a bare cwd, or two prompts. Reuse the `request` helper above.

````python
import subprocess, json, os, tempfile

CONFIGS = [
    {"name": "with-braid", "cwd": "/path/to/braid-a0lite"},
    {"name": "baseline",   "cwd": "/path/to/empty-project"},
]
PROMPT = "..."

def run(config, timeout=90):
    home = tempfile.mkdtemp()
    env = {**os.environ, "A0LITE_HOME": home}
    env.pop("A0LITE_SESSION", None)  # never join the session that started the trial
    proc = subprocess.Popen(["a0lite", "acp"], cwd=config["cwd"], env=env, text=True,
                            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    # ... the send/read/request helpers above, bound to this proc ...
    try:
        request(1, "initialize")
        opened, _ = request(2, "session/new", {"cwd": config["cwd"], "mcpServers": []})
        reply, events = request(3, "session/prompt", {
            "sessionId": opened["result"]["sessionId"],
            "prompt": [{"type": "text", "text": PROMPT}],
        })
        return {"config": config["name"], "stop": reply["result"]["stopReason"], "events": events}
    finally:
        proc.stdin.close(); proc.wait(timeout=30)

for config in CONFIGS:
    for trial in range(5):
        print(run(config))
````

- Same model, same prompt, same timeout per arm; record the resolved model per run.
- Worst-case timeout is the whole trial: `select` with a deadline, then kill.
- A run that errors is a data point (score it as a failure), not a rerun.
- Small N proves little: see `probe-evaluation` for the decision rule, control-arm sanity and statistics.
- For trials that outlive one turn, run them as a background terminal in the `terminal` tool and read the output when a0lite reports it ended.

For subprocess persistence and monitoring across trials, keep the trial's process in a variable and read its output with `select` as the harness above does; a background terminal in the `terminal` tool is the other long surface.
