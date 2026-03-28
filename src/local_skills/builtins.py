"""Built-in tools that are part of the runtime, not discovered from the tools/ directory."""

from typing import Any, Callable

from .models import Skill, ToolDefinition

LOAD_SKILL_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "load_skill",
        "description": "Load a skill by name to get its full instructions. Call this before using a skill's approach.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The skill name to load (from the Available Skills list)",
                }
            },
            "required": ["name"],
        },
    },
}


def make_load_skill_handler(
    skills: dict[str, Skill],
    on_load: Callable | None = None,
) -> Callable:
    """Create a load_skill handler bound to a skill registry.

    Args:
        skills: dict mapping skill name to Skill object
        on_load: optional callback(skill) called when a skill is loaded
    """
    loaded: set[str] = set()

    def handler(name: str) -> str:
        skill = skills.get(name)
        if skill is None:
            available = ", ".join(sorted(skills.keys()))
            return f"Error: unknown skill '{name}'. Available: {available}"
        loaded.add(name)
        if on_load:
            on_load(skill)
        return f"## Skill: {skill.name}\n\n{skill.content}"

    return handler


GET_TOOL_SCHEMA_DEFINITION: dict[str, Any] = {
    "type": "function",
    "function": {
        "name": "get_tool_schema",
        "description": "Get the full parameter schema for a tool. Use this to learn how to call a tool correctly.",
        "parameters": {
            "type": "object",
            "properties": {
                "name": {
                    "type": "string",
                    "description": "The tool name to get the schema for",
                }
            },
            "required": ["name"],
        },
    },
}


def make_get_tool_schema_handler(
    tools: dict[str, ToolDefinition],
) -> Callable:
    """Create a get_tool_schema handler bound to a tool registry."""
    import json

    def handler(name: str) -> str:
        tool = tools.get(name)
        if tool is None:
            available = ", ".join(sorted(tools.keys()))
            return f"Error: unknown tool '{name}'. Available: {available}"
        schema = {
            "name": tool.name,
            "description": tool.description,
            "parameters": tool.parameters,
        }
        return json.dumps(schema, indent=2)

    return handler
