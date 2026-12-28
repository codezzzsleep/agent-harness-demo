from dataclasses import dataclass
from typing import Protocol

from openai import BadRequestError, OpenAI


class ContextLengthExceeded(ValueError):
    """The provider rejected a request that exceeded its actual context window."""


@dataclass(frozen=True)
class TokenBudget:
    context_window: int = 1_000_000  # MiniMax-M4
    max_completion_tokens: int = 8192

    def __post_init__(self) -> None:
        if not 0 < self.max_completion_tokens < self.context_window:
            raise ValueError("Max completion tokens must be positive and below the context window.")

    @property
    def input_limit(self) -> int:
        # Reserve the full completion, then leave 10% for estimation error.
        return (self.context_window - self.max_completion_tokens) * 9 // 10


@dataclass(frozen=True)
class ModelReply:
    text: str
    reasoning: str | None = None
    tool_calls: tuple[dict, ...] = ()
    prompt_tokens: int | None = None
    completion_tokens: int | None = None


class Model(Protocol):
    def complete(self, messages: list[dict[str, object]], tools: list[dict]) -> ModelReply: ...


class OpenAICompatibleModel:
    def __init__(
        self, api_key: str, base_url: str, model: str, *, budget: TokenBudget = TokenBudget(),
    ) -> None:
        self.budget = budget
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def complete(self, messages: list[dict[str, object]], tools: list[dict]) -> ModelReply:
        # A summary is a text-only request. Some compatible APIs reject tools=[].
        options = {"tools": tools, "reasoning_effort": "max"} if tools else {}
        try:
            response = self.client.chat.completions.create(
                model=self.model, messages=messages,
                max_completion_tokens=self.budget.max_completion_tokens, **options,
            )
        except BadRequestError as exc:
            if exc.code == "context_length_exceeded":
                raise ContextLengthExceeded("Model context window exceeded.") from exc
            raise
        if not tools and response.choices[0].finish_reason == "length":
            raise ValueError("The summary was cut short.")
        model_message = response.choices[0].message
        calls = tuple(call.model_dump(exclude_none=True) for call in model_message.tool_calls or ())
        if not model_message.content and not calls:
            raise ValueError("The model returned an empty response.")
        return ModelReply(
            text=model_message.content or "",
            tool_calls=calls,
            reasoning=getattr(model_message, "reasoning_content", None),
            prompt_tokens=response.usage.prompt_tokens if response.usage else None,
            completion_tokens=response.usage.completion_tokens if response.usage else None,
        )
