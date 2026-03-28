import json
import re
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import yaml
from rich.console import Console
from rich.table import Table

from .client import LMStudioClient
from .models import EvalCase, EvalResult, Skill
from .registry import SkillRegistry, ToolRegistry
from .runtime import ChatSession

console = Console()

EvalMode = Literal["bare", "context", "tools", "full"]
ALL_MODES: list[EvalMode] = ["bare", "context", "tools", "full"]


def load_eval_cases(evals_dir: Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for path in sorted(evals_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text())
        if not isinstance(raw, list):
            continue
        for item in raw:
            cases.append(EvalCase(**item))
    return cases


class EvalRunner:
    def __init__(
        self,
        client: LMStudioClient,
        tool_registry: ToolRegistry,
        skill_registry: SkillRegistry,
    ):
        self.client = client
        self.tool_registry = tool_registry
        self.skill_registry = skill_registry

    def run(
        self,
        cases: list[EvalCase],
        modes: list[EvalMode] | None = None,
    ) -> list[EvalResult]:
        if modes is None:
            modes = ALL_MODES
        results: list[EvalResult] = []
        all_skills = self.skill_registry.list_skills()

        for case in cases:
            for mode in modes:
                result = self.run_one(case, mode, all_skills)
                results.append(result)
        return results

    def run_one(
        self,
        case: EvalCase,
        mode: EvalMode,
        all_skills: list[Skill],
    ) -> EvalResult:
        use_skills = mode in ("context", "full")
        use_tools = mode in ("tools", "full")

        session = ChatSession(
            client=self.client,
            tool_registry=self.tool_registry if use_tools else None,
            skills=all_skills if use_skills else None,
        )

        start = time.monotonic()
        response = session.send(case.prompt)
        duration = time.monotonic() - start

        # Strip number formatting (commas, spaces) so "132,678" matches "132678"
        normalized = re.sub(r"[,\s]", "", response.lower())
        matched = [
            kw for kw in case.expected_keywords
            if re.sub(r"[,\s]", "", kw.lower()) in normalized
        ]
        passed = len(matched) == len(case.expected_keywords)

        return EvalResult(
            case_id=case.id,
            mode=mode,
            response=response,
            duration_seconds=round(duration, 2),
            passed=passed,
            matched_keywords=matched,
            expected_keywords=case.expected_keywords,
        )


def write_results(results: list[EvalResult], output_dir: Path) -> Path:
    output_dir.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    path = output_dir / f"{timestamp}.json"
    data = [r.model_dump() for r in results]
    path.write_text(json.dumps(data, indent=2))
    return path


def print_comparison(results: list[EvalResult], modes: list[EvalMode]) -> None:
    # Group by case_id
    by_case: dict[str, dict[str, EvalResult]] = {}
    for r in results:
        by_case.setdefault(r.case_id, {})[r.mode] = r

    table = Table(title="Evaluation Results")
    table.add_column("Case", style="bold")
    for mode in modes:
        table.add_column(mode, justify="center")

    for case_id, mode_results in by_case.items():
        row = [case_id]
        for mode in modes:
            r = mode_results.get(mode)
            if r is None:
                row.append("—")
            elif r.passed:
                row.append(f"[green]PASS[/green] ({r.duration_seconds:.1f}s)")
            else:
                matched = len(r.matched_keywords)
                expected = len(r.expected_keywords)
                row.append(f"[red]FAIL {matched}/{expected}[/red] ({r.duration_seconds:.1f}s)")
        table.add_row(*row)

    console.print(table)
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    console.print(f"\n[bold]{passed}/{total} passed[/bold]")
