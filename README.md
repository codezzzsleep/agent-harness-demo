# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It sends a system prompt and conversation history, then prints the model's reasoning field (when present) and final answer separately.

## Layout

- `cli.py`: `.env` loading, terminal input/output, and process entry point
- `model.py`: OpenAI-compatible model transport and response type
- `runtime.py`: one in-memory conversation session and message history
- `tools.py`: per-session registry, tool schemas and validation
- `test_cli.py`, `test_tools.py`: offline chat and tool tests

Each session has a calculator, simulated weather lookup and in-memory todos.
`session.tools.specs()` generates function schemas from signatures and docstrings.
`session.tools.execute("todo", '{"action":"list"}')` validates and dispatches a call.
The model receives tool schemas on each request. The runtime executes calls in order,
returns JSON results by call ID and asks the model again. Each user input permits
five rounds of tools plus a final answer. `tool>` shows each execution status.
Completed actions stay in history even if a later request fails. Todos are discarded on exit.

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

Tests use a fake model client and do not make network requests.
