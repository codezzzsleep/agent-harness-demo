# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It sends a system prompt and conversation history, then prints the model's reasoning field (when present) and final answer separately.

## Layout

- `cli.py`: `.env` loading, terminal input/output, and process entry point
- `model.py`: OpenAI-compatible model transport and response type
- `runtime.py`: one in-memory conversation session and message history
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
Completed actions stay in history even if a later request fails. Todos are discarded on exit.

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
Each case starts a fresh session with web search disabled.
