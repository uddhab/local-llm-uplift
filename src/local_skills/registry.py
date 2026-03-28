import importlib.util
import sys
from pathlib import Path
from typing import Any, Callable

import yaml

from .models import Skill, ToolDefinition

_warn = lambda msg: print(f"[warn] {msg}", file=sys.stderr)


class ToolRegistry:
    def __init__(self, tools_dir: Path):
        self.tools_dir = tools_dir
        self._tools: dict[str, ToolDefinition] = {}
        self._handlers: dict[str, Callable[..., str]] = {}

    def discover(self) -> None:
        if not self.tools_dir.exists():
            return
        for path in sorted(self.tools_dir.glob("*.py")):
            self._load_tool(path)

    def _load_tool(self, path: Path) -> None:
        module_name = f"_tool_{path.stem}"
        spec = importlib.util.spec_from_file_location(module_name, path)
        if spec is None or spec.loader is None:
            _warn(f"skipping {path.name}: could not create module spec")
            return
        module = importlib.util.module_from_spec(spec)
        sys.modules[module_name] = module
        spec.loader.exec_module(module)  # type: ignore[attr-defined]

        definition: dict[str, Any] = getattr(module, "TOOL_DEFINITION", None)
        handler: Callable[..., str] = getattr(module, "handler", None)
        if definition is None or handler is None:
            missing = []
            if definition is None:
                missing.append("TOOL_DEFINITION")
            if handler is None:
                missing.append("handler")
            _warn(f"skipping {path.name}: missing {', '.join(missing)}")
            return

        tool = ToolDefinition(**definition)
        self._tools[tool.name] = tool
        self._handlers[tool.name] = handler

    def get_tool(self, name: str) -> ToolDefinition | None:
        return self._tools.get(name)

    def get_handler(self, name: str) -> Callable[..., str] | None:
        return self._handlers.get(name)

    def list_tools(self) -> list[ToolDefinition]:
        return list(self._tools.values())

    def get_openai_tools(self) -> list[dict[str, Any]]:
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": t.parameters,
                },
            }
            for t in self._tools.values()
        ]

    def get_openai_tools_deferred(self) -> list[dict[str, Any]]:
        """Return tool schemas with only name+description (no parameters)."""
        return [
            {
                "type": "function",
                "function": {
                    "name": t.name,
                    "description": t.description,
                    "parameters": {"type": "object", "properties": {}},
                },
            }
            for t in self._tools.values()
        ]

    def get_openai_tools_for_names(self, names: set[str]) -> list[dict[str, Any]]:
        """Return full schemas only for named tools, deferred schemas for the rest."""
        result = []
        for t in self._tools.values():
            if t.name in names:
                result.append({
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": t.parameters,
                    },
                })
            else:
                result.append({
                    "type": "function",
                    "function": {
                        "name": t.name,
                        "description": t.description,
                        "parameters": {"type": "object", "properties": {}},
                    },
                })
        return result


class SkillRegistry:
    def __init__(self, skills_dir: Path):
        self.skills_dir = skills_dir
        self._skills: dict[str, Skill] = {}

    def discover(self) -> None:
        if not self.skills_dir.exists():
            return
        for skill_md in sorted(self.skills_dir.glob("*/SKILL.md")):
            self._load_skill(skill_md)

    def _load_skill(self, path: Path) -> None:
        text = path.read_text()
        if not text.startswith("---"):
            _warn(f"skipping {path}: missing YAML frontmatter (no leading ---)")
            return
        # Split on first two "---" delimiters
        parts = text.split("---", 2)
        if len(parts) < 3:
            _warn(f"skipping {path}: incomplete YAML frontmatter (missing closing ---)")
            return
        frontmatter = yaml.safe_load(parts[1])
        body = parts[2].strip()
        skill = Skill(
            name=frontmatter["name"],
            description=frontmatter.get("description", ""),
            tools=frontmatter.get("tools", []),
            content=body,
        )
        self._skills[skill.name] = skill

    def get_skill(self, name: str) -> Skill | None:
        return self._skills.get(name)

    def list_skills(self) -> list[Skill]:
        return list(self._skills.values())
