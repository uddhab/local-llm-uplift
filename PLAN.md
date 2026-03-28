# Implementation Plan: Local Skills System (Phases 1-4)

## Context

Building a local LLM skills/tools system from scratch. Only `README.md` exists — zero code. The goal is 22 small, independently testable commits that incrementally build the full system: chat runtime → tool dispatch → skill injection → evaluation framework.

**Tooling:** `uv` for venv and dependency management.

---

## Phase 1: Walking Skeleton (Steps 1-6)

### Step 1 — `feat: add pyproject.toml and package skeleton`
- Create `pyproject.toml` (deps: openai, pydantic, rich, pyyaml; requires-python >=3.11)
- Create `src/local_skills/__init__.py`
- **Verify:** `uv venv && uv pip install -e .` and `uv run python -c "import local_skills"`

### Step 2 — `feat: add pydantic models`
- Create `src/local_skills/models.py`
- Models: `ToolDefinition`, `ToolCall`, `ToolResult`, `Skill`, `EvalCase`, `EvalResult`
- **Verify:** `uv run python -c "from local_skills.models import ToolDefinition, Skill, EvalCase"`

### Step 3 — `feat: add LMStudio client wrapper`
- Create `src/local_skills/client.py`
- Thin wrapper around `openai.OpenAI(base_url, api_key="lm-studio")`
- Methods: `chat(messages, tools, model)`, `list_models()`
- Env vars: `LMSTUDIO_URL`, `LMSTUDIO_MODEL` with defaults
- **Verify:** `uv run python -c "from local_skills.client import LMStudioClient; c = LMStudioClient(); print(c.list_models())"` (LMStudio running)

### Step 4 — `feat: add chat session runtime`
- Create `src/local_skills/runtime.py`
- `ChatSession` class: manages messages, calls client, returns content
- Uses `rich` for markdown rendering
- **Verify:** `uv run python -c "from local_skills.runtime import ChatSession"` (import check)

### Step 5 — `feat: add CLI with interactive chat command`
- Create `cli.py` with argparse
- `chat` subcommand: interactive REPL, Ctrl+C/exit to quit
- Flags: `--model`, `--url`
- **Verify:** `uv run python cli.py chat` starts interactive session (LMStudio running)

### Step 6 — `feat: add configuration module`
- Create `src/local_skills/config.py`
- Pydantic `Config` model loaded from env vars (lmstudio_url, lmstudio_model, skills_dir, tools_dir, evals_dir)
- Update `client.py` and `cli.py` to use Config
- **Verify:** `LMSTUDIO_MODEL=test uv run python -c "from local_skills.config import Config; print(Config().lmstudio_model)"` → `test`

---

## Phase 2: Tools (Steps 7-12)

### Step 7 — `feat: add tool registry with filesystem discovery`
- Create `src/local_skills/registry.py` with `ToolRegistry` class
- Discovers `*.py` files in tools dir via `importlib.util`
- Reads `TOOL_DEFINITION` dict + `handler` callable from each module
- Methods: `discover()`, `get_tool(name)`, `list_tools()`, `get_openai_tools()`
- **Verify:** `uv run python -c "from local_skills.registry import ToolRegistry; from pathlib import Path; r = ToolRegistry(Path('tools')); r.discover(); print(r.list_tools())"`

### Step 8 — `feat: add calculator tool`
- Create `tools/calculator.py` with `TOOL_DEFINITION` + `handler()`
- Safe evaluation using `ast.parse` with node whitelist (no raw `eval`)
- Only allow: `Constant`, `BinOp`, `UnaryOp` with arithmetic operators
- **Verify:** `uv run python -c "from tools.calculator import handler; print(handler('2 + 3 * 4'))"` → `14`

### Step 9 — `feat: add tool call dispatch to chat runtime`
- Modify `src/local_skills/runtime.py`
- Check `response.choices[0].message.tool_calls`, dispatch to registry
- Build tool result messages, loop until text response or max 10 rounds
- **Verify:** `uv run python cli.py chat` → "What is 234 * 567?" → model invokes calculator → `132678`

### Step 10 — `feat: add tools list CLI command`
- Modify `cli.py`: add `tools list` subcommand
- `rich.table.Table` output with name + description
- **Verify:** `uv run python cli.py tools list` shows calculator

### Step 11 — `fix: add error handling for tool dispatch`
- Modify `src/local_skills/runtime.py`
- Handle: unknown tool, handler exception, JSON parse failure
- Add `max_tool_rounds` parameter, log tool calls to stderr
- **Verify:** chat with request for nonexistent tool → graceful error

### Step 12 — `feat: add file_reader tool`
- Create `tools/file_reader.py`
- Params: `path: str`, `max_lines: int = 100`
- Validates path exists, file size < 1MB
- **Verify:** `uv run python cli.py tools list` shows both tools; chat "Read README.md" works

---

## Phase 3: Skills (Steps 13-18)

### Step 13 — `feat: add SKILL.md parser to registry`
- Add `SkillRegistry` class to `src/local_skills/registry.py`
- Discovers `*/SKILL.md` one level deep, parses YAML frontmatter + markdown body
- Methods: `discover()`, `get_skill(name)`, `list_skills()`
- **Verify:** after step 14 creates a skill file

### Step 14 — `feat: add python_debugging skill`
- Create `skills/python_debugging/SKILL.md` with frontmatter (name, description, tools: [shell, file_reader]) + debugging instructions (<2K tokens)
- **Verify:** `uv run python -c "from local_skills.registry import SkillRegistry; from pathlib import Path; r = SkillRegistry(Path('skills')); r.discover(); print(r.list_skills()[0].name)"`

### Step 15 — `feat: add system prompt injection for skills`
- Modify `src/local_skills/runtime.py`
- `ChatSession` accepts `skills: list[Skill]`
- Builds system prompt: base prompt + each skill's content as `## Skill: {name}\n\n{content}`
- Skill-scoped tool filtering (only register tools declared by active skills)
- **Verify:** `uv run python cli.py chat --skills python_debugging` responds with structured debugging approach

### Step 16 — `feat: add skills list command and --skills flag`
- Modify `cli.py`
- `skills list` subcommand with rich table
- `--skills skill1,skill2` and `--no-skills` flags on `chat`
- Default: load all skills
- **Verify:** `uv run python cli.py skills list`, `uv run python cli.py chat --no-skills`

### Step 17 — `feat: add shell tool`
- Create `tools/shell.py`
- Runs via `subprocess.run`, timeout 30s, shell=False
- Max output 10KB truncation
- **Verify:** chat "Run python --version" → executes and returns version

### Step 18 — `feat: add multi-skill loading with tool deduplication`
- Modify `runtime.py` and `registry.py`
- Merge + deduplicate tool requirements across skills
- Warn on missing tool references
- When `--no-skills`, all tools still available
- **Verify:** load multiple skills with overlapping tools → no duplicates

---

## Phase 4: Evaluation (Steps 19-22)

### Step 19 — `feat: add YAML eval case loader`
- Create `src/local_skills/eval.py` with `load_eval_cases(evals_dir)`
- Create `evals/baseline/calculator_test.yaml` and `evals/baseline/debugging_test.yaml`
- **Verify:** `uv run python -c "from local_skills.eval import load_eval_cases; from pathlib import Path; print(len(load_eval_cases(Path('evals/baseline'))))"`

### Step 20 — `feat: add 4-mode evaluation runner`
- Add `EvalRunner` class to `src/local_skills/eval.py`
- 4 modes: bare (nothing), context (skills only), tools (tools only), full (both)
- For each case × mode: create session, send prompt, record response + duration, check expected_keywords
- **Verify:** structural import check (full test in step 22)

### Step 21 — `feat: add eval results writer and comparison display`
- Modify `src/local_skills/eval.py`
- Write results to `evals/results/{timestamp}.json`
- `print_comparison()` using `rich.table.Table` — rows=cases, columns=modes, green/red pass/fail
- **Verify:** mock results display correctly

### Step 22 — `feat: add eval CLI command`
- Modify `cli.py`: add `eval` subcommand
- Flags: `--modes bare,full`, `--cases calculator_test`
- `rich.progress` bar during execution
- Prints comparison table, saves JSON
- **Verify:** `uv run python cli.py eval --modes bare --cases calculator_test` runs and prints results

---

## Key Design Decisions

- **uv** for venv and dependency management (fast, reliable)
- **No raw eval()** — calculator uses `ast.parse` with node whitelist (~30 lines, zero attack surface)
- **No async** — start synchronous everywhere, optimize later if needed
- **One registry module** — `ToolRegistry` + `SkillRegistry` in same `registry.py`
- **importlib for tools** — plain Python files, no package structure needed in `tools/`
- **Loose skill-tool coupling** — skills declare tool deps, but tools work independently

## Critical Files
- `src/local_skills/models.py` — all data structures, imported everywhere
- `src/local_skills/registry.py` — discovery engine for tools + skills
- `src/local_skills/runtime.py` — conversation loop + tool dispatch (central module)
- `src/local_skills/client.py` — LMStudio connection layer
- `cli.py` — user-facing entry point wiring all layers

---

## Phase 5: Review Fixes (Steps 23-27)

Issues identified during code review (see `REVIEW.md`). Each step is one fix, one commit.

### Step 23 — `fix: resolve relative path defaults in config`
- Modify `src/local_skills/config.py`
- Resolve `skills_dir`, `tools_dir`, `evals_dir` relative to the project root (directory containing `pyproject.toml`) instead of cwd
- **Verify:** run from a different directory and confirm registries still discover files

### Step 24 — `fix: add warnings for silent registry failures`
- Modify `src/local_skills/registry.py`
- Print warning to stderr when `_load_tool()` skips a file (missing `TOOL_DEFINITION` or `handler`)
- Print warning when `_load_skill()` skips a file (bad frontmatter)
- **Verify:** create a malformed tool file, run `tools list`, see warning

### Step 25 — `fix: correct redundant calculation in eval comparison`
- Modify `src/local_skills/eval.py` line 124
- Fix `total = matched + (len(r.matched_keywords) - matched)` to use the actual expected keyword count
- Pass `expected_keywords` through to the display or store it on `EvalResult`
- **Verify:** FAIL rows show `matched/expected` counts correctly

### Step 26 — `fix: make eval _run_one public for CLI progress tracking`
- Modify `src/local_skills/eval.py` — rename `_run_one` to `run_one`
- Update `cli.py` line 154 to call `runner.run_one()`
- **Verify:** `python cli.py eval` still works with progress bar

### Step 27 — `fix: use word-boundary keyword matching in eval`
- Modify `src/local_skills/eval.py` line 80
- Strip commas/formatting from response before matching, or use regex word boundaries
- Also strip commas from expected keywords check so `132,678` matches `132678`
- **Verify:** `calc_basic_arithmetic` passes when model responds with `132,678`
