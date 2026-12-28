# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It sends a system prompt and conversation history, then prints the model's reasoning field (when present) and final answer separately.

## Layout

- `cli.py`: `.env` loading, terminal input/output, and process entry point
- `model.py`: OpenAI-compatible model transport and response type
- `runtime.py`: one in-memory conversation session and message history
- `tools/`: one module per tool, shared file policy in `workspace.py`, schema validation in `registry.py`
- `tests/`: offline tests and a separately invoked live model suite

Each session has a calculator, simulated weather lookup and in-memory todos.
`session.tools.specs()` generates function schemas from signatures and docstrings.
`session.tools.execute("todo", '{"action":"list"}')` validates and dispatches a call.
The model receives tool schemas on each request. The runtime executes calls in order,
returns JSON results by call ID and asks the model again. Each user input permits
five rounds of tools plus a final answer. `tool>` shows each execution status.
Completed actions stay in history even if a later request fails. Todos are discarded on exit.

## Web search

`search(query, limit=3)` sends the approved query to Tavily's public search API
using `TAVILY_API_KEY` from `.env` when configured. Without it the request is
anonymous; if rejected with 401, configure the key and restart the CLI.
Review the query for private information before accepting. Results
include titles, URLs and short snippets (up to five results). Rate limits and
network errors are reported to the model, not replaced with simulated results.
`find` searches local filenames only.

## Workspace tools

Start the CLI in a trusted working directory. `find` recursively matches filename
globs like `*.py` (100 results). `read` pages UTF-8 text by character offset and
limit. `write` creates or replaces a whole file. These tools use relative paths
and skip `.env*`, `.git`, `.venv`, `node_modules` and `__pycache__`.
Files are shared across sessions. File contents and command output go to the model.

`write` and `bash` require interactive approval for every call (default: no).
On Windows, install Git for Windows for Git Bash. Bash starts in the workspace
but is **not sandboxed**: approved commands can access other paths, including
secrets, or start processes. Review commands before approving. The shell has a
15-second timeout; child processes may outlive it. Combined output returned to
the model is capped at 8 KiB.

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

Type `/exit` or `/quit` to end the session. Conversation history is kept in memory for the lifetime of the process.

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
Each case starts in an empty temporary workspace without approval for writes,
shell commands or web search. Tool registration lives in `tools/__init__.py`;
`tools/workspace.py` only resolves and checks file paths.
