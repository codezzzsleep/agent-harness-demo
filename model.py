from dataclasses import dataclass

from openai import OpenAI


@dataclass(frozen=True)
class ModelReply:
    text: str
    reasoning: str | None = None
    tool_calls: tuple[dict, ...] = ()


class OpenAICompatibleModel:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def complete(self, messages: list[dict[str, object]], tools: list[dict]) -> ModelReply:
        response = self.client.chat.completions.create(
            model=self.model,
            reasoning_effort="max",
            messages=messages,
            tools=tools,
        )
        model_message = response.choices[0].message
        calls = tuple(call.model_dump(exclude_none=True) for call in model_message.tool_calls or ())
        if not model_message.content and not calls:
            raise ValueError("The model returned an empty response.")
        return ModelReply(
            text=model_message.content or "",
            tool_calls=calls,
            reasoning=getattr(model_message, "reasoning_content", None),
        )
