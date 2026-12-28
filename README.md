# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It sends a system prompt and conversation history, then prints the model's reasoning field (when present) and final answer separately.

## Layout

- `cli.py` loads configuration and handles chat and session commands.
- `model.py` sends OpenAI-compatible requests and parses responses.
- `runtime.py` runs the model and tool loop for the active session.
- `session.py` manages session IDs, history, todos and local JSON storage.
- `tools/` registers the tools in `__init__.py` and validates arguments in `registry.py`.
- `tests/` contains offline tests and a separately invoked live model suite.

Each session offers four tools. `calculator` handles arithmetic, `weather` returns
simulated forecasts, `todo` manages session-local tasks and `search` requests
approval before sending a web query.

`session.tools.specs()` generates function schemas from signatures and docstrings.
`session.tools.execute("todo", '{"action":"list"}')` validates and dispatches a call.
The model receives tool schemas on each request. The runtime executes calls in order,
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
tool calls and results) and todos. The directory is ignored by Git. Conversation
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

## Tests

```powershell
python -m unittest discover -v
```

Default discovery runs offline. To exercise the real model, configure `.env` and run:

```powershell
python -m unittest tests.live_e2e -v
```

This uses API credits. It checks direct replies, arithmetic, both branches of a
weather-dependent todo and a follow-up. Weather is simulated; the model is real.
Each case starts a fresh session with web search disabled.
