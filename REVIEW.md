# Code Review: Local Skills System

## Overview

All 4 phases from `PLAN.md` are implemented: walking skeleton, tools, skills, and evaluation. The system connects to LMStudio via OpenAI-compatible API, discovers tools and skills from the filesystem, dispatches tool calls in a conversation loop, and runs 4-mode evaluations to measure how skills and tools improve model responses.

**Total:** ~850 lines across 11 source files + 3 tools + 1 skill + 2 eval suites.

---

## Architecture Assessment

The layered design is clean and well-separated:

```
CLI (cli.py)
 └── Runtime (runtime.py)     ← conversation loop + tool dispatch
      ├── Client (client.py)   ← LMStudio API wrapper
      ├── Registry (registry.py) ← tool/skill discovery
      └── Eval (eval.py)       ← 4-mode evaluation runner
```

No circular dependencies. Each layer has a single responsibility. New tools and skills can be added by dropping files into `tools/` and `skills/` with zero code changes to the core.

---

## File-by-File Review

### `src/local_skills/models.py` (44 lines) -- Clean

Six Pydantic models, all minimal and correct. Good use of defaults (`tools: list[str] = []`, `description: str = ""`). No custom validators needed at this stage.

### `src/local_skills/client.py` (37 lines) -- Clean

Thin wrapper around `openai.OpenAI`. Accepts explicit `base_url`/`model` or falls back to `Config()`. Automatically sets `tool_choice="auto"` when tools are provided. API key hardcoded to `"lm-studio"` (correct for LMStudio).

### `src/local_skills/config.py` (30 lines) -- Minor Issue

Uses `pydantic_settings.BaseSettings` with `validation_alias` for env var mapping. Sensible defaults.

**Issue:** Directory paths (`skills_dir`, `tools_dir`, `evals_dir`) default to relative `Path("skills")` etc. Works when running from the project root but breaks if the script is invoked from another directory. Consider resolving relative to the project root.

### `src/local_skills/registry.py` (98 lines) -- Good, One Concern

`ToolRegistry` uses `importlib.util` to dynamically load `.py` files, extracts `TOOL_DEFINITION` and `handler`. `SkillRegistry` parses YAML frontmatter from `SKILL.md` files.

**Concern:** Both registries silently skip malformed files (no `TOOL_DEFINITION`, no `---` frontmatter). This makes debugging harder when a tool or skill isn't loading. A warning to stderr would help.

### `src/local_skills/runtime.py` (120 lines) -- Solid

The core module. `ChatSession.send()` loops up to `max_tool_rounds` (10), dispatching tool calls and feeding results back to the model. If max rounds exceeded, asks for a summary. `_dispatch()` handles 4 error cases (no registry, unknown tool, bad JSON, handler exception) and returns error strings so the model can recover.

Skills are injected into the system prompt via `build_system_prompt()` -- simple concatenation with `## Skill: {name}` headers.

Tool calls are logged to stderr (`[tool] calculator({"expression": "2+3"})`) which is helpful for debugging without polluting stdout.

### `src/local_skills/eval.py` (132 lines) -- Good, Two Issues

`EvalRunner` implements 4 orthogonal modes: bare (nothing), context (skills only), tools (tools only), full (both). Each case gets a fresh `ChatSession` for isolation. Keyword matching is case-insensitive substring.

**Issue 1 (line 124):** Redundant calculation in `print_comparison`:
```python
total = matched + (len(r.matched_keywords) - matched)  # always == len(r.matched_keywords)
```
This was intended to show "matched/expected" but `total` ends up being the matched count, not the expected count. The `expected_keywords` list isn't available in this scope.

**Issue 2:** Keyword matching is substring-based (`kw.lower() in response.lower()`). The keyword `"13"` would match `"132678"` or `"1300"`. For the current test cases this mostly works, but could produce false positives. Word-boundary matching would be more reliable.

### `cli.py` (215 lines) -- Good, One Concern

Well-structured argparse with 4 subcommands: `chat`, `tools list`, `skills list`, `eval`. Validates skill names and modes before use. Shows rich tables and progress bars.

**Concern (line 154):** Calls `runner._run_one()` (private method) from the CLI to get per-case progress updates. The public `runner.run()` batches everything without progress hooks. Either make `_run_one` public or add a callback/progress parameter to `run()`.

### `tools/calculator.py` (63 lines) -- Excellent

AST-based expression evaluator with a strict whitelist: only `Constant` (numeric), `BinOp` (+, -, *, /, **, %, //), and `UnaryOp` (-, +). No `eval()` or `exec()`. Returns int representation for whole numbers. This is the right approach.

### `tools/file_reader.py` (42 lines) -- Good

Validates file exists, is a file (not directory), and is under 1MB. Uses `errors="replace"` for encoding robustness. Truncates to `max_lines` with indicator. No path traversal restrictions, which is intentional for a local-only system.

### `tools/shell.py` (52 lines) -- Good

Uses `subprocess.run` with `shell=False` (prevents injection), 30s timeout, 10KB output cap. Catches `TimeoutExpired` and `FileNotFoundError` separately. Combined stdout+stderr output.

### `skills/python_debugging/SKILL.md` (66 lines) -- Good

Structured 5-step debugging approach with a category lookup table and example pattern. Declares `shell` and `file_reader` as tool dependencies. Well under the 2K token budget.

### Eval Cases -- Adequate for MVP

5 test cases across 2 files (3 calculator, 2 debugging). Keywords are reasonable but could be expanded. Missing: multi-turn eval cases, tool-usage verification, edge cases.

---

## What Works Well

1. **Modularity** -- Drop a `.py` file in `tools/` or a `SKILL.md` in `skills/` and it's automatically discovered. Zero boilerplate.
2. **Safety** -- Calculator uses AST whitelist, shell uses `shell=False`, file reader has size limits. No `eval()` anywhere.
3. **Error resilience** -- Tool errors return strings instead of crashing, so the model can see what went wrong and adapt.
4. **4-mode evaluation** -- Orthogonal skill/tool combinations let you measure exactly what each layer contributes.
5. **Minimal dependencies** -- Only openai, pydantic, rich, pyyaml. No frameworks.

## What Needs Attention

| Priority | Issue | Location |
|----------|-------|----------|
| Low | Relative path defaults in Config | `config.py:16-26` |
| Low | Silent failures in registry discovery | `registry.py:34-35, 78` |
| Low | Redundant calculation in comparison display | `eval.py:124` |
| Low | Private method called from CLI | `cli.py:154` |
| Low | Substring keyword matching may false-positive | `eval.py:80` |
| Nice-to-have | No test suite | -- |
| Nice-to-have | No logging (only stderr prints) | `runtime.py:68` |

None of these are blockers. The system is functional and ready for testing against LMStudio.

---

## Connection Map

How the pieces wire together at runtime:

```
User runs: python cli.py chat --skills python_debugging

cli.py:cmd_chat()
  ├── Config() ← reads env vars (LMSTUDIO_URL, LMSTUDIO_MODEL, etc.)
  ├── SkillRegistry(skills_dir).discover()
  │     └── Parses skills/python_debugging/SKILL.md → Skill object
  ├── ToolRegistry(tools_dir).discover()
  │     ├── Loads tools/calculator.py → ToolDefinition + handler
  │     ├── Loads tools/file_reader.py → ToolDefinition + handler
  │     └── Loads tools/shell.py → ToolDefinition + handler
  └── ChatSession(client, tool_registry, skills=[python_debugging])
        ├── build_system_prompt() → "You are a helpful assistant.\n\n## Skill: python_debugging\n\n..."
        └── run_interactive() → REPL loop
              └── send(user_input)
                    ├── client.chat(messages, tools) → LMStudio API
                    ├── If tool_calls → _dispatch() each → feed results back → loop
                    └── If text response → return to user
```

```
User runs: python cli.py eval --modes bare,full --cases calc_basic_arithmetic

cli.py:cmd_eval()
  ├── load_eval_cases(evals/baseline/) → [EvalCase, ...]
  ├── Filter by --cases, validate --modes
  ├── EvalRunner(client, tool_registry, skill_registry)
  └── For each case × mode:
        └── _run_one(case, mode, all_skills)
              ├── Mode determines: use_skills? use_tools?
              ├── ChatSession(fresh, configured per mode)
              ├── session.send(case.prompt) + timing
              ├── Keyword matching → passed: bool
              └── → EvalResult
  ├── print_comparison() → rich table (green PASS / red FAIL)
  └── write_results() → evals/results/{timestamp}.json
```

---

## Summary

Solid MVP. The architecture is clean, the code is concise, and the security decisions are sound. The main areas for improvement are all polish: better error visibility in registries, fixing the eval display bug, and adding tests. The system is ready for hands-on testing with LMStudio.
