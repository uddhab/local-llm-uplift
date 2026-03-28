import argparse
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from local_skills.client import LMStudioClient
from local_skills.config import Config
from local_skills.registry import SkillRegistry, ToolRegistry
from local_skills.runtime import ChatSession

console = Console()


def cmd_chat(args: argparse.Namespace) -> None:
    cfg = Config()
    client = LMStudioClient(
        base_url=args.url or None,
        model=args.model or None,
    )

    # Load skills
    skill_registry = SkillRegistry(cfg.skills_dir)
    skill_registry.discover()
    all_skills = {s.name: s for s in skill_registry.list_skills()}

    if args.no_skills:
        active_skills = []
    elif args.skills:
        names = [n.strip() for n in args.skills.split(",")]
        missing = [n for n in names if n not in all_skills]
        if missing:
            console.print(f"[red]Unknown skills: {', '.join(missing)}[/red]")
            sys.exit(1)
        active_skills = [all_skills[n] for n in names]
    else:
        active_skills = list(all_skills.values())

    # Load tools — when skills are active, only include tools declared by those skills
    tool_registry = ToolRegistry(cfg.tools_dir)
    tool_registry.discover()

    if active_skills:
        required_tools = {t for s in active_skills for t in s.tools}
        missing_tools = required_tools - {t.name for t in tool_registry.list_tools()}
        if missing_tools:
            console.print(f"[yellow]Warning: skills reference missing tools: {', '.join(sorted(missing_tools))}[/yellow]")

    session = ChatSession(
        client=client,
        tool_registry=tool_registry,
        skills=active_skills or None,
    )
    if active_skills:
        console.print(f"[green]Skills loaded: {', '.join(s.name for s in active_skills)}[/green]")
    session.run_interactive()


def cmd_tools_list(args: argparse.Namespace) -> None:
    cfg = Config()
    registry = ToolRegistry(cfg.tools_dir)
    registry.discover()
    tools = registry.list_tools()
    if not tools:
        console.print("[yellow]No tools found.[/yellow]")
        return
    table = Table(title="Available Tools")
    table.add_column("Name", style="bold cyan")
    table.add_column("Description")
    for tool in tools:
        table.add_row(tool.name, tool.description)
    console.print(table)


def cmd_skills_list(args: argparse.Namespace) -> None:
    cfg = Config()
    registry = SkillRegistry(cfg.skills_dir)
    registry.discover()
    skills = registry.list_skills()
    if not skills:
        console.print("[yellow]No skills found.[/yellow]")
        return
    table = Table(title="Available Skills")
    table.add_column("Name", style="bold cyan")
    table.add_column("Description")
    table.add_column("Tools")
    for skill in skills:
        table.add_row(skill.name, skill.description, ", ".join(skill.tools) or "—")
    console.print(table)


def main() -> None:
    parser = argparse.ArgumentParser(
        prog="local-skills",
        description="Local LLM skills and tools system",
    )
    subparsers = parser.add_subparsers(dest="command")

    # chat subcommand
    chat_parser = subparsers.add_parser("chat", help="Start interactive chat")
    chat_parser.add_argument("--model", help="Model name override")
    chat_parser.add_argument("--url", help="LMStudio base URL override")
    chat_parser.add_argument("--skills", help="Comma-separated skill names to load")
    chat_parser.add_argument(
        "--no-skills", action="store_true", help="Disable all skills"
    )
    chat_parser.set_defaults(func=cmd_chat)

    # tools subcommand
    tools_parser = subparsers.add_parser("tools", help="Manage tools")
    tools_sub = tools_parser.add_subparsers(dest="tools_command")
    tools_list_parser = tools_sub.add_parser("list", help="List available tools")
    tools_list_parser.set_defaults(func=cmd_tools_list)

    # skills subcommand
    skills_parser = subparsers.add_parser("skills", help="Manage skills")
    skills_sub = skills_parser.add_subparsers(dest="skills_command")
    skills_list_parser = skills_sub.add_parser("list", help="List available skills")
    skills_list_parser.set_defaults(func=cmd_skills_list)

    args = parser.parse_args()
    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
