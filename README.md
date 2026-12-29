# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It keeps a local conversation history and builds a smaller model context when the session grows.

[架构设计题](Architecture_Design.md) · [AI Prompt 与问题解决记录](AI_Prompt.md)

## Layout

- `cli.py` loads configuration and handles chat and session commands.
- `model.py` sends OpenAI-compatible requests and parses responses.
- `runtime.py` runs the model and tool loop for the active session.
- `context.py` budgets each request and summarizes older turns.
- `session.py` manages session IDs, history, todos and local JSON storage.
- `tools/` registers the tools in `__init__.py` and validates arguments in `registry.py`.
- `tests/` contains offline tests and a separately invoked live model suite.

Each session offers four tools. `calculator` handles arithmetic, `weather` returns
simulated forecasts, `todo` manages session-local tasks and `search` requests
approval before sending a web query.

`session.tools.specs()` generates function schemas from signatures and docstrings.
`session.tools.execute("todo", '{"action":"list"}')` validates and dispatches a call.
The model receives tool schemas on each agent step. The runtime executes calls in order,
returns JSON results by call ID and asks the model again. Each user input permits
five rounds of tools plus a final answer. `tool>` shows each execution status.
Completed tool batches stay in history even if a later model request fails.

## Web search

`search(query, limit=3)` sends the approved query to Tavily's public search API
using `TAVILY_API_KEY` from `.env` when configured. Without it the request is
anonymous; if rejected with 401, configure the key and restart the CLI.
Review the query for private information before accepting. Results
include titles, URLs and short snippets (up to five results). Rate limits and
network errors are reported to the model, not replaced with simulated results.

## Requirements

- Python 3.10+
- A MiniMax API key

## Run

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
Copy-Item .env.example .env
# Put your key in .env
python cli.py
```

The `.env` file configures `MINIMAX_API_KEY`, `MINIMAX_BASE_URL`, and `MINIMAX_MODEL`. `.env` is ignored by Git; never commit a real key.

## Sessions

Each launch of `python cli.py` creates a fresh session. Open two terminals to
work on two tasks independently. Both can have a todo with ID 1. Completing
one leaves the other unchanged.

| Command | Effect |
| --- | --- |
| `/new` | Start another session in the same terminal. |
| `/sessions` | Show IDs and titles in order of most recent activity. A star marks the current session. |
| `/resume` | Pick a saved session by number or ID. Press Enter to cancel. |
| `/resume <id>` | Switch to an existing conversation and its todos. |
| `/exit` or `/quit` | Leave the CLI. Saved sessions remain available. |

Run `python cli.py --resume` to pick a conversation at startup without creating
a new session. Use `python cli.py --list-sessions` to list IDs or
`python cli.py --resume <id>` to open a specific session directly.
Both resume commands accept a full ID or a unique prefix of at least eight
characters, like the one shown in the chat prompt.

The CLI stores one UTF-8 file per session at `sessions/<session_id>.json`
beside `cli.py`. Each snapshot contains the ID, title, revision, messages (including
tool calls and results), todos and an optional summary. The directory is ignored by Git. Conversation
content is plain text, so keep the files private.

New sessions start as `新会话`. On the first message, the CLI generates a title
locally from the opening sentence, up to 32 characters. It saves the title and
message before contacting the model. Follow-ups keep the original title.

The runtime saves each complete tool batch together with its todo changes, then
saves the final reply. It writes a temporary file before replacing the previous
snapshot. If another window has updated the same ID, reload with `/resume <id>`
before continuing. Different IDs save independently. A forced shutdown during a
write can leave a `.tmp` file that blocks further saves for that ID. Once all
windows using that session are closed, move the leftover temporary file aside
and resume from the last complete JSON file.

On resume the runtime prepends the current system prompt to the saved history.
It restores the todo list directly, without replaying tool calls. Model reasoning
fields and API configuration are omitted from the snapshot. In Python,
`AgentSession(model)` is in-memory by default. Pass `store=SessionStore(path)`
to enable persistence and `session_id=...` to load an existing conversation.

## Context and memory

The five-tool-round limit stops a single request from looping forever. A separate
token budget controls how much of a conversation the model sees. A session can
continue for any number of user turns.

| Optional setting in `.env` | Default | Purpose |
| --- | ---: | --- |
| `MINIMAX_CONTEXT_WINDOW` | 1000000 | Combined input and output window for [MiniMax-M4](https://platform.minimax.io/docs/api-reference/text-openai-api). Adjust this for another model or a gateway with a smaller limit. |
| `MINIMAX_MAX_COMPLETION_TOKENS` | 8192 | Reserved for reasoning and the answer. Also sent as `max_completion_tokens`. |

Before every model step, including after tool calls, the runtime checks the system
prompt, tool schemas, memory and messages against `floor(0.9 × (window − output))`.
The default threshold is 892,627 input tokens. The remaining 10% of the input
budget allows for estimation error. For a matching request prefix, the runtime
reuses the provider's prompt and completion token counts. It estimates new
content at roughly three UTF-8 bytes per token in compact JSON. After a restart,
prefix change or missing usage data, it can estimate the whole request locally.
This heuristic can differ from the provider's tokenizer.

When the estimate exceeds the threshold, `context.py` sends the previous summary
and older turns to the same model with a [dedicated prompt](context.py) and no
tools. This costs an extra model call, or several for a large imported history.
The prompt asks for decisions, corrections, unresolved work and tool outcomes,
including which todo was created and why. Reasoning fields stay out of this
request. An oversized old turn may be excerpted in the summary input.

Each subsequent model request uses this order.

1. The current system instructions.
2. An assistant memory message containing the rolling summary and a preview of
   up to eight latest todos from this session. The summary captures past intent.
   The `todo` tool reads current state, including changes made since the summary.
3. Recent turns. Compaction keeps up to six previous turns intact when they fit.
   More turns accumulate until the next compaction.
4. The entire active turn, starting with the original user message, including
   every tool call and its matching result.

The JSON snapshot retains the full history. `summary.end` is the first message
index outside the summary and must point to a user message. On resume, the
runtime can reuse the summary and continue from that index. Summary requests
and synthetic memory messages never enter the transcript.

If a summary fails, the runtime uses recent turns for this request and can retry
from the last saved summary on the next user turn. A provider
`context_length_exceeded` response allows one retry with reduced history.
Completed tools are never replayed by that retry. If the active turn alone
exceeds the available input budget, the CLI reports the problem and keeps the
original messages. The `context>` trace reports compaction separately from `tool>`.

## Tests

```powershell
python -m unittest discover -v
```

Default discovery runs offline. `python -m unittest tests.test_context -v` covers
200 turns with a small test window, interrupted tool workflows and independent
sessions with identical tasks created for different reasons. To exercise the
real model, configure `.env` and run:

```powershell
python -m unittest tests.live_e2e -v
```

This uses API credits. It checks direct replies, arithmetic, both branches of a
weather-dependent todo, a follow-up and recall after summarizing a seeded history.
Weather is simulated. The model is real.
Each case starts a fresh session with web search disabled.
