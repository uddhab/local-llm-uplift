import os
from typing import Any

from openai import OpenAI
from openai.types.chat import ChatCompletion


class LMStudioClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
    ):
        self.base_url = base_url or os.environ.get(
            "LMSTUDIO_URL", "http://localhost:1234/v1"
        )
        self.model = model or os.environ.get(
            "LMSTUDIO_MODEL", "qwen3.5-9b"
        )
        self._client = OpenAI(base_url=self.base_url, api_key="lm-studio")

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
    ) -> ChatCompletion:
        kwargs: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
        return self._client.chat.completions.create(**kwargs)

    def list_models(self) -> list[str]:
        return [m.id for m in self._client.models.list().data]
