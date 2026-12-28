from typing import Protocol

from model import ModelReply
from tools import build_tools

SYSTEM_PROMPT = "You are a helpful assistant. Answer clearly and accurately."


class Model(Protocol):
    def complete(self, messages: list[dict[str, object]]) -> ModelReply: ...


class AgentSession:
    def __init__(self, model: Model) -> None:
        self.model = model
        self.tools = build_tools()
        self.messages: list[dict[str, object]] = [
            {"role": "system", "content": SYSTEM_PROMPT}
        ]

    def respond(self, user_text: str) -> ModelReply:
        self.messages.append({"role": "user", "content": user_text})
        try:
            reply = self.model.complete(self.messages)
        except Exception:
            self.messages.pop()
            raise

        assistant_message: dict[str, object] = {
            "role": "assistant",
            "content": reply.text,
        }
        if reply.reasoning:
            assistant_message["reasoning_content"] = reply.reasoning
        self.messages.append(assistant_message)
        return reply
