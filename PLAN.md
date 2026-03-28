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

---

## Phase 6: Prompt Size Optimization (Steps 28-33)

### Context

Claude Code uses a **deferred loading** pattern: skills and tools are listed by name+description in the system prompt, but their full content/schema is only loaded when actually needed. This keeps the system prompt small and leaves more context for the conversation.

With a 9B model at 135K context, this matters even more than for Claude — every token in the system prompt is a token unavailable for reasoning. Current approach dumps all skill content (~2K tokens each) and all tool schemas upfront. With 5 skills that's ~10K tokens of instructions the model may never use.

**Three optimizations, inspired by Claude Code's architecture:**
1. **Skill index** — system prompt lists skills as name+description only, full content injected on demand via a built-in `load_skill` tool
2. **Deferred tool schemas** — tool schemas registered with the API only when the model requests them or when a loaded skill declares them as dependencies
3. **Token budget tracking** — measure and report how much of the context is consumed by system prompt vs. conversation

### Step 28 — `feat: add skill index mode to system prompt`
- Modify `src/local_skills/runtime.py`
- New `build_system_prompt` mode: `index` (default) vs `full` (current behavior)
- In index mode, system prompt contains:
  ```
  You are a helpful assistant.

  ## Available Skills
  Use the `load_skill` tool to activate a skill before using its approach.
  - python_debugging: Expert Python debugging and traceback analysis
  - code_review: Systematic code review checklist
  ```
- Add `--inject-skills` flag to CLI: `index` (new default), `full` (old behavior), `none`
- **Verify:** system prompt in index mode is ~200 tokens vs ~2K+ in full mode

### Step 29 — `feat: add load_skill built-in tool`
- Create `src/local_skills/builtins.py` for built-in tools that aren't in the `tools/` directory
- `load_skill` tool: takes `name: str`, returns the skill's full markdown content
- Modify `ChatSession` to register `load_skill` alongside filesystem tools
- When invoked, also injects the skill content as a system message so the model keeps it in context for the rest of the conversation
- **Verify:** chat → model decides to load a skill → skill content appears in conversation → model follows the skill's approach

### Step 30 — `feat: add deferred tool schema registration`
- Modify `src/local_skills/runtime.py` and `registry.py`
- New method `ToolRegistry.get_openai_tools_deferred()` — returns only name+description (no parameter schema)
- New method `ToolRegistry.get_openai_tool_full(name)` — returns complete schema for one tool
- Add `get_tool_schema` built-in tool that returns the full schema for a named tool
- When a skill is loaded (step 29), automatically register its declared tools with full schemas
- Tools without a loaded skill remain deferred (name+description only in system prompt)
- **Verify:** `get_openai_tools_deferred()` returns smaller payloads; loading a skill registers its tools

### Step 31 — `feat: add token budget tracking`
- Create `src/local_skills/tokens.py`
- Simple token estimator: `estimate_tokens(text) -> int` using `len(text) // 4` (rough but free, no tokenizer dependency)
- Modify `ChatSession` to track: system prompt tokens, conversation tokens, tool schema tokens
- Add `--show-budget` flag to CLI that prints token breakdown after each turn:
  ```
  [budget] system: 180 | tools: 420 | conversation: 3,200 | remaining: ~131,200
  ```
- **Verify:** token counts printed and roughly match expectations

### Step 32 — `feat: add smart skill activation heuristic`
- Modify `src/local_skills/runtime.py`
- Before sending to the model, check if user message matches any skill's description keywords
- If strong match (>50% keyword overlap with skill description), auto-load the skill
- This gives the model skill knowledge without requiring it to call `load_skill` itself (small models may not reliably use meta-tools)
- Configurable via `--auto-activate-skills` flag (default on)
- **Verify:** asking a debugging question auto-loads `python_debugging` without the model calling `load_skill`

### Step 33 — `feat: add eval mode for deferred vs full prompt comparison`
- Add two new eval modes: `deferred` (index + load_skill + deferred tools) and `eager` (current full mode)
- Rename existing modes: `bare` stays, `context` → `eager_context`, `tools` → `eager_tools`, `full` → `eager_full`
- New modes: `deferred_context`, `deferred_tools`, `deferred_full`
- This measures: does deferred loading hurt quality? How much does it save on prompt size?
- Update `cli.py` eval subcommand to accept new mode names, keep old names as aliases
- **Verify:** `python cli.py eval --modes eager_full,deferred_full` runs and shows comparison

---

### Design Notes for Phase 6

**Why this order:**
- Step 28-29 are the core: skill index + load tool. Minimal changes, big token savings.
- Step 30 extends the pattern to tool schemas. Depends on 29 (skill loading triggers tool registration).
- Step 31 is observability — need it to actually measure whether optimizations help.
- Step 32 is a UX optimization for small models that may not reliably use meta-tools.
- Step 33 closes the loop with measurable comparison.

**Risk: small models and meta-tools.** A 9B model may struggle with the concept "call `load_skill` to get instructions before answering." Step 32 mitigates this with auto-activation. Step 33 measures whether deferred loading actually helps or hurts for this model size.

**Token math (current vs. optimized):**
```
Current (full injection, 5 skills + 3 tools):
  System prompt:  ~200 tokens (base) + ~10,000 tokens (5 skills × 2K) = ~10,200
  Tool schemas:   ~500 tokens (3 tools × ~170 each)
  Total overhead: ~10,700 tokens

Optimized (index mode, 5 skills + 3 tools):
  System prompt:  ~200 tokens (base) + ~150 tokens (skill index) = ~350
  Tool schemas:   ~100 tokens (load_skill + get_tool_schema only)
  Total overhead: ~450 tokens (24× reduction)

  After loading 1 skill on demand: ~450 + 2,000 + ~170 = ~2,620 tokens
```

**Key tradeoff:** eager injection guarantees the model has skill knowledge from turn 1. Deferred loading saves tokens but requires the model to recognize when it needs a skill and load it — or relies on the auto-activation heuristic (step 32).

---

## Phase 7: Shell Command Safety (Steps 34-38) ✅ COMPLETE (commit d61f250)

### Context

The shell tool currently executes any command the model requests. This is dangerous — a small model can hallucinate destructive commands (`rm -rf /`, `curl | bash`, etc.) and the user has no gate. We need a whitelist/blocklist system that:

1. **Whitelist** — commands the user has pre-approved. Execute immediately, no prompt.
2. **Blocklist** — known-dangerous commands. Can be allowed **once** on explicit user approval, but **never** added to the whitelist.
3. **Unknown commands** — not in either list. Prompt the user: "Allow `<command>`? [y/n/always]". If "always", add to whitelist. If "y", allow once. If "n", reject.

The whitelist is persistent (saved to disk) so approvals survive across sessions. The blocklist is a hardcoded default set that can be extended via config but not reduced.

### Step 34 — `feat: add shell command policy module`
- Create `src/local_skills/shell_policy.py`
- `ShellPolicy` class with:
  - `whitelist: set[str]` — allowed command basenames (e.g., `python`, `ls`, `cat`, `git`)
  - `blocklist: set[str]` — dangerous commands (e.g., `rm`, `sudo`, `chmod`, `mkfs`, `dd`, `curl`, `wget`, `ssh`, `nc`)
  - `check(command: list[str]) -> PolicyDecision` — returns `ALLOW`, `BLOCK`, or `ASK`
  - Policy checks the **first element** (basename) of the command list
- Default whitelist: `python`, `python3`, `ls`, `cat`, `head`, `tail`, `wc`, `grep`, `find`, `echo`, `date`, `pwd`, `uname`
- Default blocklist: `rm`, `rmdir`, `sudo`, `su`, `chmod`, `chown`, `mkfs`, `dd`, `curl`, `wget`, `ssh`, `nc`, `ncat`, `telnet`, `kill`, `killall`, `shutdown`, `reboot`, `mount`, `umount`, `fdisk`, `parted`
- **Verify:** `ShellPolicy().check(["ls", "-la"])` → `ALLOW`, `ShellPolicy().check(["rm", "-rf", "/"])` → `BLOCK`, `ShellPolicy().check(["ffmpeg", "..."])` → `ASK`

### Step 35 — `feat: add persistent whitelist storage`
- Modify `src/local_skills/shell_policy.py`
- `ShellPolicy.load(path: Path)` — loads whitelist from YAML file (merges with defaults)
- `ShellPolicy.save(path: Path)` — writes current whitelist to YAML
- Whitelist file location: `{project_root}/shell_whitelist.yaml`
- Format:
  ```yaml
  # Shell commands approved by user. Auto-managed by local-skills.
  whitelist:
    - python
    - ls
    - git
    - ffmpeg  # added by user approval
  ```
- Add `shell_whitelist_path` to `Config`
- **Verify:** approve a command, restart, command still in whitelist

### Step 36 — `feat: add interactive approval prompt to shell tool`
- Modify `tools/shell.py` and `src/local_skills/runtime.py`
- When `ShellPolicy.check()` returns `ASK`:
  - Pause execution, print to console: `⚠ Model wants to run: <command>\n  [y] Allow once  [n] Deny  [a] Always allow`
  - Wait for user input via `rich.prompt.Prompt` or `input()`
  - `y` → execute once
  - `n` → return "Command denied by user" as tool result
  - `a` → add command basename to whitelist, save to disk, execute
- When `ShellPolicy.check()` returns `BLOCK`:
  - Print to console: `🚫 Blocked command: <command> (in blocklist)\n  [y] Allow once (will NOT be added to whitelist)  [n] Deny`
  - `y` → execute once, do NOT add to whitelist
  - `n` → return "Command blocked by policy" as tool result
- Pass `ShellPolicy` instance through `ChatSession` → tool dispatch
- **Verify:** model requests `ffmpeg` → user prompted → "a" → next time `ffmpeg` runs without prompt

### Step 37 — `feat: add --shell-policy flag to CLI`
- Modify `cli.py`
- `--shell-policy` flag: `prompt` (default, use whitelist/blocklist/ask flow), `allow-all` (no restrictions, current behavior), `deny-all` (reject all shell commands)
- `allow-all` mode prints a one-time warning: `⚠ Shell policy: all commands allowed without approval`
- **Verify:** `python cli.py chat --shell-policy allow-all` runs without prompts, `--shell-policy deny-all` blocks everything

### Step 38 — `feat: add shell policy info to skills list and system prompt`
- Modify system prompt to inform the model about shell restrictions:
  ```
  ## Shell Policy
  Shell commands are subject to user approval. Whitelisted commands run immediately.
  Other commands will prompt the user. Some commands are blocked by default.
  Whitelisted: python, ls, cat, git, ...
  ```
- This helps the model prefer whitelisted commands and avoid blocklisted ones
- Add `--show-whitelist` option to `tools list` that prints current whitelist/blocklist
- **Verify:** model prefers `python` over `bash -c "python ..."` because `python` is whitelisted

---

### Design Notes for Phase 7

**Why basename-only checking:** Checking just the first element of the command array (e.g., `rm` from `["rm", "-rf", "/"]`) is simple and avoids the complexity of argument parsing. A user who whitelists `git` trusts all git subcommands. This matches how most users think about command safety.

**Why blocklist allows "once":** Some legitimate workflows need a blocked command once (e.g., `curl` to fetch a dependency). Blocking permanently with no override would be frustrating. But these commands are too dangerous to auto-approve, so they can't be whitelisted.

**Why not argument-level policies:** Argument patterns (e.g., "allow `rm` but only with `-i`") add significant complexity for marginal safety gain. The model can always construct equivalent commands through other means. Basename-level is the right tradeoff for a local tool.

**Persistence format:** YAML over JSON because it supports comments (the user may hand-edit the whitelist). The file is human-readable and diffable.

---

## Phase 8: Multimodal & MCP Integration (Steps 39-43)

### Context

Two independent capability expansions added as unstaged working-tree changes:

1. **`view_image` tool** — model can read image files; runtime wraps the base64 payload into a multimodal `user` message so LMStudio receives it correctly.
2. **MCP server support** — `--mcp` CLI flag passes LMStudio plugin/integration references through `extra_body.integrations`, giving the model access to external tool servers without defining local Python tools.

Both are already implemented but need cleanup fixes before committing.

### Step 39 — `fix: clean up code issues before committing Phase 8`

Four issues to resolve in one cleanup commit before the feature commits land:

- **`config.py`**: Remove commented-out duplicate `lmstudio_model` field (lines 27-31)
- **`tools/shell.py`**: Remove redundant `shlex.split` normalization from `handler()` — normalization already happens in `runtime.py:_dispatch` before the policy check; restore type hint to `list[str]`
- **`cli.py`**: Extract `mcp_servers = getattr(args, "mcp_servers", None)` once before the `ChatSession` constructor and reuse the variable in both the constructor call and the print statement (currently extracted twice)
- **`client.py`**: Move `import json` to top-level; collapse duplicate `else` / `except json.JSONDecodeError` branches in MCP parsing (both produce identical output)
- **Verify:** `python cli.py chat --no-skills` works, `python cli.py tools list` shows all tools

### Step 40 — `feat: add view_image tool`
- Add `tools/view_image.py`
- Reads image file, base64-encodes it, returns a `__image_response__` sentinel dict
- Modify `src/local_skills/runtime.py`: detect `__image_response__` in `_dispatch` result, send tool ack + multimodal `user` message so LMStudio sees the image inline
- Change `_dispatch` return type to `Any` (can return `str` or `dict`)
- **Verify:** chat "look at this image: /path/to/img.png" → model describes image content

### Step 41 — `feat: add MCP server support`
- Modify `src/local_skills/client.py`: add `mcp_servers: list[str] | None` param to `chat()`, serialize as `extra_body={"integrations": [...]}` for LMStudio MCP plugin API
- Modify `src/local_skills/runtime.py`: add `mcp_servers` to `ChatSession.__init__`, pass through to every `client.chat()` call
- Modify `cli.py`: add `--mcp` flag (`action="append"`, `dest="mcp_servers"`), wire to `ChatSession`, print loaded servers on start
- **Verify:** `python cli.py chat --mcp playwright` starts session with MCP server declared

### Step 42 — `feat: auto-activate standalone tools in deferred mode`
- Modify `src/local_skills/runtime.py` `ChatSession.__init__`
- In `index` (deferred) mode, tools not claimed by any skill are immediately added to `_activated_tools` so they get full schemas from turn 1
- This avoids requiring the model to call `get_tool_schema` for tools like `calculator` that have no skill
- **Verify:** in index mode, `calculator` is available without loading any skill

### Step 43 — `docs: update README for view_image and MCP`
- Add `view_image` to tool list in README
- Document `--mcp` flag in CLI section
- **Verify:** README accurately reflects current feature set

---

### Design Notes for Phase 8

**Why `__image_response__` sentinel:** The tool dispatch system returns strings, but images need a multimodal message structure. A sentinel dict bridges this without changing the `handler` return type contract for all other tools.

**Why `extra_body` for MCP:** LMStudio extends the OpenAI API with `extra_body.integrations` for MCP/plugin servers. Using `extra_body` keeps the openai client code clean and avoids vendor lock-in at the library level.

**Why auto-activate standalone tools (Step 42):** In deferred mode, tools without a skill are invisible to the model unless it calls `get_tool_schema`. Small models may not think to do this. Auto-activating them at session start costs tokens upfront but ensures reliable tool availability — a reasonable default for simple standalone tools like `calculator`.
