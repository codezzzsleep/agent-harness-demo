# agent-harness-demo

A small terminal chat agent using the OpenAI Python SDK with MiniMax's OpenAI-compatible API. It sends a system prompt and conversation history, then prints the model's reasoning field (when present) and final answer separately.

## Layout

- `cli.py`: `.env` loading, terminal input/output, and process entry point
- `model.py`: OpenAI-compatible model transport and response type
- `runtime.py`: one in-memory conversation session and message history
- `test_cli.py`: offline unit tests with a fake model

Tool registration and persistent storage will live in their own modules when those features are added.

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
