from pathlib import Path

import yaml

from .models import EvalCase


def load_eval_cases(evals_dir: Path) -> list[EvalCase]:
    cases: list[EvalCase] = []
    for path in sorted(evals_dir.glob("*.yaml")):
        raw = yaml.safe_load(path.read_text())
        if not isinstance(raw, list):
            continue
        for item in raw:
            cases.append(EvalCase(**item))
    return cases
