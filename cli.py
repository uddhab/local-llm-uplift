import argparse
import sys

from rich.console import Console
from rich.progress import Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.table import Table

from local_skills.client import LMStudioClient
from local_skills.config import Config
from local_skills.mcp import MCPManager
from local_skills.eval import (
    ALL_MODES,
    EXTENDED_MODES,
    EvalMode,
    EvalRunner,
    load_eval_cases,
    print_comparison,
    resolve_mode,
    write_results,
)
from local_skills.registry import SkillRegistry, ToolRegistry
from local_skills.runtime import ChatSession, ShellPolicyMode, SkillInjection
from local_skills.shell_policy import ShellPolicy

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

    # Load tools
    tool_registry = ToolRegistry(cfg.tools_dir)
    tool_registry.discover()

    if active_skills:
        required_tools = {t for s in active_skills for t in s.tools}
        missing_tools = required_tools - {t.name for t in tool_registry.list_tools()}
        if missing_tools:
            console.print(f"[yellow]Warning: skills reference missing tools: {', '.join(sorted(missing_tools))}[/yellow]")

    # Shell policy
    shell_policy_mode: ShellPolicyMode = getattr(args, "shell_policy", "prompt")
    shell_policy = None
    if shell_policy_mode == "prompt":
        shell_policy = ShellPolicy.load(cfg.shell_whitelist_path)
    if shell_policy_mode == "allow-all":
        console.print("[yellow]⚠ Shell policy: all commands allowed without approval[/yellow]")

    inject: SkillInjection = getattr(args, "inject_skills", "full")
    mcp_server_names: list[str] = getattr(args, "mcp_servers", None) or []

    mcp_manager: MCPManager | None = None
    if mcp_server_names:
        mcp_manager = MCPManager.from_names(mcp_server_names)

    session = ChatSession(
        client=client,
        tool_registry=tool_registry,
        skills=active_skills or None,
        skill_injection=inject,
        show_budget=getattr(args, "show_budget", False),
        auto_activate=getattr(args, "auto_activate", False),
        shell_policy=shell_policy,
        shell_policy_mode=shell_policy_mode,
        shell_whitelist_path=cfg.shell_whitelist_path,
        mcp_manager=mcp_manager,
    )
    if active_skills:
        console.print(f"[green]Skills loaded: {', '.join(s.name for s in active_skills)}[/green]")
    if mcp_manager:
        total = sum(len(s.tools) for s in mcp_manager._servers)
        names = [s.name for s in mcp_manager._servers]
        console.print(f"[cyan]MCP servers: {', '.join(names)} ({total} tools)[/cyan]")
    try:
        session.run_interactive()
    finally:
        if mcp_manager:
            mcp_manager.stop_all()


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

    if getattr(args, "show_whitelist", False):
        policy = ShellPolicy.load(cfg.shell_whitelist_path)
        console.print()
        wl_table = Table(title="Shell Whitelist (auto-allowed)")
        wl_table.add_column("Command", style="green")
        for cmd in sorted(policy.whitelist):
            wl_table.add_row(cmd)
        console.print(wl_table)

        bl_table = Table(title="Shell Blocklist (blocked by default)")
        bl_table.add_column("Command", style="red")
        for cmd in sorted(policy.blocklist):
            bl_table.add_row(cmd)
        console.print(bl_table)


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


def cmd_eval(args: argparse.Namespace) -> None:
    cfg = Config()

    # Parse modes (supports aliases like eager_full → full)
    if args.modes:
        raw_names = [m.strip() for m in args.modes.split(",")]
        modes: list[EvalMode] = []
        invalid = []
        for name in raw_names:
            resolved = resolve_mode(name)
            if resolved is None:
                invalid.append(name)
            else:
                modes.append(resolved)
        if invalid:
            console.print(f"[red]Invalid modes: {', '.join(invalid)}. Choose from: {', '.join(EXTENDED_MODES)}[/red]")
            sys.exit(1)
    else:
        modes = list(ALL_MODES)

    # Load eval cases
    all_cases = load_eval_cases(cfg.evals_dir / "baseline")
    if args.cases:
        wanted = {c.strip() for c in args.cases.split(",")}
        all_cases = [c for c in all_cases if c.id in wanted]
        if not all_cases:
            console.print(f"[red]No cases matched: {args.cases}[/red]")
            sys.exit(1)

    # Set up registries
    client = LMStudioClient(
        base_url=args.url or None,
        model=args.model or None,
    )
    tool_registry = ToolRegistry(cfg.tools_dir)
    tool_registry.discover()
    skill_registry = SkillRegistry(cfg.skills_dir)
    skill_registry.discover()

    runner = EvalRunner(
        client=client,
        tool_registry=tool_registry,
        skill_registry=skill_registry,
    )

    total = len(all_cases) * len(modes)
    results = []

    with Progress(
        SpinnerColumn(),
        TextColumn("[progress.description]{task.description}"),
        TimeElapsedColumn(),
        console=console,
    ) as progress:
        task = progress.add_task("Running evaluations...", total=total)
        for case in all_cases:
            for mode in modes:
                progress.update(task, description=f"[cyan]{case.id}[/cyan] / [yellow]{mode}[/yellow]")
                result = runner.run_one(case, mode, skill_registry.list_skills())
                results.append(result)
                progress.advance(task)

    print_comparison(results, modes)
    out_path = write_results(results, cfg.evals_dir / "results")
    console.print(f"\nResults saved to [bold]{out_path}[/bold]")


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
    chat_parser.add_argument(
        "--inject-skills",
        choices=["index", "full", "none"],
        default="full",
        dest="inject_skills",
        help="Skill injection mode: index (name+desc only), full (all content), none",
    )
    chat_parser.add_argument(
        "--show-budget",
        action="store_true",
        dest="show_budget",
        help="Show token budget breakdown after each turn",
    )
    chat_parser.add_argument(
        "--auto-activate",
        action="store_true",
        dest="auto_activate",
        help="Auto-activate skills based on user message keywords (index mode only)",
    )
    chat_parser.add_argument(
        "--shell-policy",
        choices=["prompt", "allow-all", "deny-all"],
        default="prompt",
        dest="shell_policy",
        help="Shell command policy: prompt (whitelist/blocklist/ask), allow-all, deny-all",
    )
    chat_parser.add_argument(
        "--mcp",
        action="append",
        dest="mcp_servers",
        help="Pass MCP server references (e.g. playwright, fetch, or raw JSON)",
    )
    chat_parser.set_defaults(func=cmd_chat)

    # tools subcommand
    tools_parser = subparsers.add_parser("tools", help="Manage tools")
    tools_sub = tools_parser.add_subparsers(dest="tools_command")
    tools_list_parser = tools_sub.add_parser("list", help="List available tools")
    tools_list_parser.add_argument(
        "--show-whitelist",
        action="store_true",
        dest="show_whitelist",
        help="Also show shell command whitelist and blocklist",
    )
    tools_list_parser.set_defaults(func=cmd_tools_list)

    # skills subcommand
    skills_parser = subparsers.add_parser("skills", help="Manage skills")
    skills_sub = skills_parser.add_subparsers(dest="skills_command")
    skills_list_parser = skills_sub.add_parser("list", help="List available skills")
    skills_list_parser.set_defaults(func=cmd_skills_list)

    # eval subcommand
    eval_parser = subparsers.add_parser("eval", help="Run evaluations")
    eval_parser.add_argument("--model", help="Model name override")
    eval_parser.add_argument("--url", help="LMStudio base URL override")
    eval_parser.add_argument(
        "--modes",
        help=f"Comma-separated modes to run (default: {', '.join(ALL_MODES)}). Options: {', '.join(EXTENDED_MODES)}",
    )
    eval_parser.add_argument(
        "--cases",
        help="Comma-separated case IDs to run (default: all)",
    )
    eval_parser.set_defaults(func=cmd_eval)

    args = parser.parse_args()
    if not hasattr(args, "func"):
        parser.print_help()
        sys.exit(1)
    args.func(args)


if __name__ == "__main__":
    main()
