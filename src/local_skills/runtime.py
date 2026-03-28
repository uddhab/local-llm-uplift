import json
import sys
from pathlib import Path
from typing import Any, Callable, Literal

from rich.console import Console
from rich.markdown import Markdown
from rich.prompt import Prompt

from .builtins import (
    GET_TOOL_SCHEMA_DEFINITION,
    LOAD_SKILL_DEFINITION,
    make_get_tool_schema_handler,
    make_load_skill_handler,
)
from .client import LMStudioClient
from .mcp import MCPManager
from .models import Skill
from .registry import ToolRegistry
from .shell_policy import PolicyDecision, ShellPolicy
from .tokens import estimate_messages_tokens, estimate_tools_tokens, format_budget

console = Console()
MAX_TOOL_ROUNDS = 10

BASE_SYSTEM_PROMPT = "You are a helpful assistant."

SkillInjection = Literal["index", "full", "none"]
ShellPolicyMode = Literal["prompt", "allow-all", "deny-all"]


def build_system_prompt(
    skills: list[Skill],
    mode: SkillInjection = "full",
    shell_policy: ShellPolicy | None = None,
) -> str:
    parts = [BASE_SYSTEM_PROMPT]
    if mode == "full":
        for skill in skills:
            parts.append(f"\n## Skill: {skill.name}\n\n{skill.content}")
    elif mode == "index" and skills:
        lines = ["\n## Available Skills"]
        lines.append("Use the `load_skill` tool to activate a skill before using its approach.")
        for skill in skills:
            lines.append(f"- {skill.name}: {skill.description}")
        parts.append("\n".join(lines))

    if shell_policy is not None:
        lines = ["\n## Shell Policy"]
        lines.append("Shell commands are subject to user approval. Whitelisted commands run immediately.")
        lines.append("Other commands will prompt the user. Some commands are blocked by default.")
        lines.append(f"Whitelisted: {', '.join(sorted(shell_policy.whitelist))}")
        lines.append("Prefer whitelisted commands when possible.")
        parts.append("\n".join(lines))

    return "\n".join(parts)


class ChatSession:
    def __init__(
        self,
        client: LMStudioClient | None = None,
        system_prompt: str | None = None,
        tool_registry: ToolRegistry | None = None,
        skills: list[Skill] | None = None,
        max_tool_rounds: int = MAX_TOOL_ROUNDS,
        skill_injection: SkillInjection = "full",
        show_budget: bool = False,
        auto_activate: bool = False,
        shell_policy: ShellPolicy | None = None,
        shell_policy_mode: ShellPolicyMode = "prompt",
        shell_whitelist_path: Path | None = None,
        mcp_manager: MCPManager | None = None,
    ):
        self.client = client or LMStudioClient()
        self.tool_registry = tool_registry
        self.max_tool_rounds = max_tool_rounds
        self.show_budget = show_budget
        self.auto_activate = auto_activate and skill_injection == "index"
        self.shell_policy = shell_policy
        self.shell_policy_mode = shell_policy_mode
        self.shell_whitelist_path = shell_whitelist_path
        self.mcp_manager = mcp_manager
        self.messages: list[dict[str, Any]] = []
        self._builtin_handlers: dict[str, Callable[..., str]] = {}
        self._builtin_tools: list[dict[str, Any]] = []
        self._deferred = skill_injection == "index"
        self._activated_tools: set[str] = set()
        self._skills_map: dict[str, Skill] = {}
        self._loaded_skills: set[str] = set()

        # Build system prompt from skills if provided, else use explicit prompt
        if skills:
            prompt = build_system_prompt(skills, mode=skill_injection, shell_policy=shell_policy)
            self._skills_map = {s.name: s for s in skills}
            if skill_injection == "index":
                self._builtin_tools.append(LOAD_SKILL_DEFINITION)
                self._builtin_handlers["load_skill"] = make_load_skill_handler(
                    self._skills_map,
                    on_load=self._on_skill_loaded,
                )
                # Register get_tool_schema if we have a tool registry
                if tool_registry:
                    tools_map = {t.name: t for t in tool_registry.list_tools()}
                    self._builtin_tools.append(GET_TOOL_SCHEMA_DEFINITION)
                    self._builtin_handlers["get_tool_schema"] = make_get_tool_schema_handler(tools_map)
                    
                    # Auto-activate standalone tools so they get full schemas immediately
                    skill_tools = {t for s in skills for t in s.tools}
                    for t in tools_map:
                        if t not in skill_tools:
                            self._activated_tools.add(t)
        else:
            prompt = system_prompt

        if prompt:
            self.messages.append({"role": "system", "content": prompt})

    def _on_skill_loaded(self, skill: Skill) -> None:
        """Callback when a skill is loaded — activate its declared tools."""
        self._loaded_skills.add(skill.name)
        for tool_name in skill.tools:
            self._activated_tools.add(tool_name)
        print(f"[skill] loaded {skill.name}, activated tools: {skill.tools}", file=sys.stderr)

    def _get_tools(self) -> list[dict[str, Any]] | None:
        tools = list(self._builtin_tools)
        if self.tool_registry:
            if self._deferred:
                tools.extend(self.tool_registry.get_openai_tools_for_names(self._activated_tools))
            else:
                tools.extend(self.tool_registry.get_openai_tools())
        if self.mcp_manager:
            tools.extend(self.mcp_manager.get_tools())
        return tools or None

    def _auto_activate_skills(self, user_input: str) -> None:
        """Auto-load skills whose description keywords match the user message."""
        if not self.auto_activate or not self._skills_map:
            return
        input_words = set(user_input.lower().split())
        for name, skill in self._skills_map.items():
            if name in self._loaded_skills:
                continue
            desc_words = set(skill.description.lower().split())
            if not desc_words:
                continue
            overlap = len(input_words & desc_words) / len(desc_words)
            if overlap >= 0.5:
                self._on_skill_loaded(skill)
                # Inject skill content as system message
                self.messages.append({
                    "role": "system",
                    "content": f"## Skill: {skill.name}\n\n{skill.content}",
                })

    def send(self, user_input: str) -> str:
        self._auto_activate_skills(user_input)
        self.messages.append({"role": "user", "content": user_input})

        for _ in range(self.max_tool_rounds):
            # Rebuild tools each round (activated set may change mid-turn)
            tools = self._get_tools()
            response = self.client.chat(self.messages, tools=tools)
            message = response.choices[0].message

            # No tool calls — we have a final text response
            if not message.tool_calls:
                content = message.content or ""
                self.messages.append({"role": "assistant", "content": content})
                if self.show_budget:
                    self._print_budget()
                return content

            # Append assistant message with tool calls
            self.messages.append(message.model_dump(exclude_none=True))

            # Dispatch each tool call
            for tc in message.tool_calls:
                name = tc.function.name
                print(f"[tool] {name}({tc.function.arguments})", file=sys.stderr)
                result = self._dispatch(tc.id, name, tc.function.arguments)
                
                if isinstance(result, dict) and result.get("__image_response__"):
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": f"Image loaded: {result.get('path')}. See subsequent user message.",
                    })
                    self.messages.append({
                        "role": "user",
                        "content": [
                            {"type": "text", "text": f"Here is the image from {result.get('path')}:"},
                            {"type": "image_url", "image_url": {"url": result["image_url"]}}
                        ]
                    })
                else:
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": str(result),
                    })

        # Exceeded max rounds — ask for a plain response
        self.messages.append({
            "role": "user",
            "content": "Please summarize what you found.",
        })
        response = self.client.chat(self.messages)
        content = response.choices[0].message.content or ""
        self.messages.append({"role": "assistant", "content": content})
        return content

    def _check_shell_policy(self, command: list[str]) -> str | None:
        """Check shell policy. Returns error string if denied, None if allowed."""
        if self.shell_policy_mode == "allow-all":
            return None
        if self.shell_policy_mode == "deny-all":
            return "Error: all shell commands are denied by policy"
        if self.shell_policy is None:
            return None

        decision = self.shell_policy.check(command)
        cmd_str = " ".join(command)

        if decision == PolicyDecision.ALLOW:
            return None

        if decision == PolicyDecision.BLOCK:
            console.print(f"\n[bold red]🚫 Blocked command:[/bold red] [yellow]{cmd_str}[/yellow] (in blocklist)")
            choice = Prompt.ask(
                "  [y] Allow once (will NOT be added to whitelist)  [n] Deny",
                choices=["y", "n"],
                default="n",
            )
            if choice == "y":
                return None  # Allow once
            return "Error: command blocked by policy"

        # ASK — unknown command
        console.print(f"\n[bold yellow]⚠ Model wants to run:[/bold yellow] [cyan]{cmd_str}[/cyan]")
        choice = Prompt.ask(
            "  [y] Allow once  [n] Deny  [a] Always allow",
            choices=["y", "n", "a"],
            default="n",
        )
        if choice == "n":
            return "Error: command denied by user"
        if choice == "a":
            basename = Path(command[0]).name
            self.shell_policy.add_to_whitelist(basename)
            if self.shell_whitelist_path:
                self.shell_policy.save(self.shell_whitelist_path)
            console.print(f"  [green]Added '{basename}' to whitelist[/green]")
        return None  # Allow (once or always)

    def _dispatch(self, call_id: str, name: str, arguments_json: str) -> Any:
        try:
            args = json.loads(arguments_json)
        except json.JSONDecodeError as e:
            return f"Error: could not parse tool arguments: {e}"

        # MCP tools (prefixed serverName__toolName)
        if self.mcp_manager and self.mcp_manager.handles(name):
            try:
                return self.mcp_manager.call_tool(name, args)
            except Exception as e:
                return f"Error: MCP tool '{name}' raised {type(e).__name__}: {e}"

        # Check built-in handlers first
        handler = self._builtin_handlers.get(name)
        if handler is None:
            if self.tool_registry is None:
                return "Error: no tool registry configured"
            handler = self.tool_registry.get_handler(name)
        if handler is None:
            return f"Error: unknown tool '{name}'"

        # Shell policy gate
        if name == "shell" and "command" in args:
            # Normalize: model may send command as string instead of list
            cmd = args["command"]
            if isinstance(cmd, str):
                import shlex
                args["command"] = shlex.split(cmd)
            denial = self._check_shell_policy(args["command"])
            if denial is not None:
                return denial

        try:
            return handler(**args)
        except Exception as e:
            return f"Error: tool '{name}' raised {type(e).__name__}: {e}"

    def _print_budget(self) -> None:
        system_msgs = [m for m in self.messages if m.get("role") == "system"]
        conv_msgs = [m for m in self.messages if m.get("role") != "system"]
        system_tokens = estimate_messages_tokens(system_msgs)
        conv_tokens = estimate_messages_tokens(conv_msgs)
        tools_tokens = estimate_tools_tokens(self._get_tools())
        print(format_budget(system_tokens, tools_tokens, conv_tokens), file=sys.stderr)

    def display(self, text: str) -> None:
        console.print(Markdown(text))

    def run_interactive(self) -> None:
        console.print("[bold green]Chat started. Type 'exit' or Ctrl+C to quit.[/bold green]")
        while True:
            try:
                user_input = input("\nYou: ").strip()
            except (KeyboardInterrupt, EOFError):
                console.print("\n[yellow]Goodbye.[/yellow]")
                break
            if user_input.lower() in ("exit", "quit"):
                console.print("[yellow]Goodbye.[/yellow]")
                break
            if not user_input:
                continue
            response = self.send(user_input)
            console.print("\n[bold blue]Assistant:[/bold blue]")
            self.display(response)
