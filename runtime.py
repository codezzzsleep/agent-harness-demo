import json
from collections.abc import Callable
from typing import Protocol

from model import ModelReply
from tools import build_tools

SYSTEM_PROMPT = (
    "Answer clearly and accurately. Use the available tools for arithmetic, weather "
    "and todos. Label simulated data and never claim a failed action succeeded."
)
MAX_TOOL_ROUNDS = 5


class Model(Protocol):
    def complete(self, messages: list[dict[str, object]], tools: list[dict]) -> ModelReply: ...


class AgentSession:
    def __init__(self, model: Model) -> None:
        self.model = model
        self.tools = build_tools()
        self.messages: list[dict[str, object]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def respond(self, user_text: str, trace: Callable[[str], None] | None = None) -> ModelReply:
        specs = self.tools.specs()
        pending = [{"role": "user", "content": user_text}]
        for step in range(MAX_TOOL_ROUNDS + 1):
            reply = self.model.complete(self.messages + pending, specs)
            assistant = {"role": "assistant", "content": reply.text or None}
            if reply.reasoning:
                assistant["reasoning_content"] = reply.reasoning
            pending.append(assistant)
            if not reply.tool_calls:
                self.messages.extend(pending)
                return reply
            if step == MAX_TOOL_ROUNDS:
                raise RuntimeError("Tool round limit reached; previous actions were kept.")

            assistant["tool_calls"] = list(reply.tool_calls)
            for call in reply.tool_calls:
                fn = call["function"]
                try:
                    result = self.tools.execute(fn["name"], fn["arguments"])
                except Exception:
                    result = {"error": "tool_execution_failed"}
                pending.append({
                    "role": "tool", "tool_call_id": call["id"],
                    "content": json.dumps(result, ensure_ascii=False),
                })
                if trace:
                    trace(f"{fn['name']}: {result.get('error', 'ok')}")
            # Keep completed actions in history even if the next model request fails.
            self.messages.extend(pending)
            pending = []
