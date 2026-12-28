from dataclasses import dataclass

from openai import OpenAI


@dataclass(frozen=True)
class ModelReply:
    text: str
    reasoning: str | None = None


class OpenAICompatibleModel:
    def __init__(self, api_key: str, base_url: str, model: str) -> None:
        self.client = OpenAI(api_key=api_key, base_url=base_url)
        self.model = model

    def complete(self, messages: list[dict[str, object]]) -> ModelReply:
        response = self.client.chat.completions.create(
            model=self.model,
            reasoning_effort="max",
            messages=messages,
        )
        model_message = response.choices[0].message
        if not model_message.content:
            raise ValueError("The model returned an empty response.")
        return ModelReply(
            text=model_message.content,
            reasoning=getattr(model_message, "reasoning_content", None),
        )
