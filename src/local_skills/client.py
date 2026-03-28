import json
from typing import Any

from openai import OpenAI
from openai.types.chat import ChatCompletion

from .config import Config


class LMStudioClient:
    def __init__(
        self,
        base_url: str | None = None,
        model: str | None = None,
    ):
        cfg = Config()
        self.base_url = base_url or cfg.lmstudio_url
        self.model = model or cfg.lmstudio_model
        self._client = OpenAI(base_url=self.base_url, api_key="lm-studio")

    def chat(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        model: str | None = None,
        mcp_servers: list[str] | None = None,
    ) -> ChatCompletion:
        kwargs: dict[str, Any] = {
            "model": model or self.model,
            "messages": messages,
        }
        if tools:
            kwargs["tools"] = tools
            kwargs["tool_choice"] = "auto"
            
        if mcp_servers:
            integrations = []
            for mcp in mcp_servers:
                if "{" in mcp:
                    try:
                        integrations.append(json.loads(mcp))
                        continue
                    except json.JSONDecodeError:
                        pass
                identifier = mcp if mcp.startswith("mcp/") else f"mcp/{mcp}"
                integrations.append({"type": "plugin", "identifier": identifier})
            kwargs["extra_body"] = {"integrations": integrations}

        return self._client.chat.completions.create(**kwargs)

    def list_models(self) -> list[str]:
        return [m.id for m in self._client.models.list().data]
