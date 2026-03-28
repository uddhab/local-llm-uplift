import argparse
import sys
from pathlib import Path

from rich.table import Table
from rich.console import Console

from local_skills.client import LMStudioClient
from local_skills.config import Config
from local_skills.registry import ToolRegistry
from local_skills.runtime import ChatSession

console = Console()


def cmd_chat(args: argparse.Namespace) -> None:
    cfg = Config()
    client = LMStudioClient(
        base_url=args.url or None,
        model=args.model or None,
    )
    tool_registry = ToolRegistry(cfg.tools_dir)
    tool_registry.discover()
    session = ChatSession(client=client, tool_registry=tool_registry)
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
    chat_parser.set_defaults(func=cmd_chat)

    # tools subcommand
    tools_parser = subparsers.add_parser("tools", help="Manage tools")
    tools_sub = tools_parser.add_subparsers(dest="tools_command")
    tools_list_parser = tools_sub.add_parser("list", help="List available tools")
    tools_list_parser.set_defaults(func=cmd_tools_list)

    args = parser.parse_args()
    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
