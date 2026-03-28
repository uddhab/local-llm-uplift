"""Simple token estimation without external tokenizer dependencies."""

import json
from typing import Any


def estimate_tokens(text: str) -> int:
    """Estimate token count using ~4 chars per token heuristic."""
    return len(text) // 4


def estimate_messages_tokens(messages: list[dict[str, Any]]) -> int:
    """Estimate total tokens across all messages."""
    total = 0
    for msg in messages:
        content = msg.get("content", "")
        if isinstance(content, str):
            total += estimate_tokens(content)
        # Tool calls in assistant messages
        tool_calls = msg.get("tool_calls", [])
        for tc in tool_calls:
            if isinstance(tc, dict):
                fn = tc.get("function", {})
                total += estimate_tokens(fn.get("name", ""))
                total += estimate_tokens(fn.get("arguments", ""))
    return total


def estimate_tools_tokens(tools: list[dict[str, Any]] | None) -> int:
    """Estimate tokens consumed by tool schema definitions."""
    if not tools:
        return 0
    return estimate_tokens(json.dumps(tools))


def format_budget(
    system_tokens: int,
    tools_tokens: int,
    conversation_tokens: int,
    context_limit: int = 135_000,
) -> str:
    """Format a token budget summary line."""
    remaining = context_limit - system_tokens - tools_tokens - conversation_tokens
    return (
        f"[budget] system: {system_tokens:,} | tools: {tools_tokens:,} "
        f"| conversation: {conversation_tokens:,} | remaining: ~{remaining:,}"
    )
