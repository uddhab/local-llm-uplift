import argparse
import sys
from pathlib import Path

from local_skills.client import LMStudioClient
from local_skills.config import Config
from local_skills.registry import ToolRegistry
from local_skills.runtime import ChatSession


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

    args = parser.parse_args()
    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
