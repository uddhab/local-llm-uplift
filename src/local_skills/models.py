from typing import Any
from pydantic import BaseModel


class ToolDefinition(BaseModel):
    name: str
    description: str
    parameters: dict[str, Any]


class ToolCall(BaseModel):
    id: str
    name: str
    arguments: dict[str, Any]


class ToolResult(BaseModel):
    tool_call_id: str
    name: str
    content: str


class Skill(BaseModel):
    name: str
    description: str
    tools: list[str] = []
    content: str  # markdown body after frontmatter


class EvalCase(BaseModel):
    id: str
    prompt: str
    expected_keywords: list[str] = []
    description: str = ""


class EvalResult(BaseModel):
    case_id: str
    mode: str  # bare | context | tools | full
    response: str
    duration_seconds: float
    passed: bool
    matched_keywords: list[str] = []
    expected_keywords: list[str] = []
