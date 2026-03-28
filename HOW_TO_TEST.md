# How to Test Local Skills

This guide covers manual testing, programmatic testing, and evaluation workflows. Tests are organized by feature area and whether they require LMStudio.

## Prerequisites

- **LMStudio** running at `http://localhost:1234/v1` with a model loaded (default: `qwen3.5-9b`)
- **Python 3.11+**
- **uv** installed

## Setup

```bash
cd /mnt/4TB/projects/ai/local-skills
uv venv && uv pip install -e .
```

Verify:
```bash
uv run python -c "import local_skills; print('OK')"
```

---

## Manual Testing (No LMStudio)

### List Tools and Skills

```bash
python cli.py tools list
python cli.py skills list
```

### Test Tool Handlers Directly

```bash
# Calculator
python -c "from tools.calculator import handler; print(handler('2 + 3 * 4'))"  # 14
python -c "from tools.calculator import handler; print(handler('(10 + 5) * 2'))"  # 30

# File reader
python -c "from tools.file_reader import handler; print(handler('README.md', max_lines=3))"

# Safety check - should reject code injection
python -c "from tools.calculator import handler; print(handler('__import__(\"os\").system(\"ls\")'))"  # Error
```

---

## Chat Testing (Requires LMStudio)

### 1. Basic Chat

```bash
python cli.py chat
```

Try:
- "What is 234 * 567?" → calls calculator tool
- "Read README.md" → calls file_reader tool
- "Show me Python version" → calls shell tool

Press Ctrl+C or type `exit` to quit.

### 2. Chat Without Skills

```bash
python cli.py chat --no-skills
```

Model responds without structured skill knowledge, but tools still work.

### 3. Chat With Specific Skills

```bash
python cli.py chat --skills python_debugging
```

### 4. Full Injection Mode (Default)

```bash
python cli.py chat --inject-skills full
```

All skill content (~2K tokens each) injected upfront into system prompt.

### 5. Index Mode (Deferred Loading)

```bash
python cli.py chat --inject-skills index
```

System prompt stays small (~350 tokens). Skills loaded on-demand via `load_skill` tool, or auto-activated:

```bash
python cli.py chat --inject-skills index --auto-activate
```

Try: "I have a Python TypeError" → skill auto-loads without explicit `load_skill` call.

### 6. Token Budget Tracking

```bash
python cli.py chat --show-budget
```

After each turn, prints:
```
[budget] system: 200 | tools: 500 | conversation: 1,200 | remaining: ~133,100
```

### 7. Shell Policy — Prompt Mode (Default)

```bash
python cli.py chat --shell-policy prompt
```

Try: "Run `docker ps`" → prompted: `[y] Allow once  [n] Deny  [a] Always allow`
- Press `a` → `docker` added to whitelist, saved to `shell_whitelist.yaml`
- Next time `docker` runs without prompt

Try: "Delete all files with `rm -rf /`" → prompted as blocked: `[y] Allow once  [n] Deny`
- Blocked commands can be allowed once but are never saved to whitelist

Try: "Run `python --version`" → runs immediately (whitelisted by default)

### 8. Shell Policy — Allow All / Deny All

```bash
# No restrictions (prints a warning)
python cli.py chat --shell-policy allow-all

# Block everything
python cli.py chat --shell-policy deny-all
```

### 9. View Shell Whitelist/Blocklist

```bash
python cli.py tools list --show-whitelist
```

Shows two tables: whitelisted commands (green) and blocklisted commands (red).

### 10. Shell Policy Programmatic Test (No LMStudio)

```bash
python -c "
from local_skills.shell_policy import ShellPolicy, PolicyDecision

p = ShellPolicy()
assert p.check(['ls', '-la']) == PolicyDecision.ALLOW       # whitelisted
assert p.check(['rm', '-rf', '/']) == PolicyDecision.BLOCK   # blocklisted
assert p.check(['docker', 'ps']) == PolicyDecision.ASK       # unknown
print('Shell policy checks passed!')
"
```

### 11. Combined Flags

```bash
# Index mode + auto-activate + token tracking + shell policy
python cli.py chat --inject-skills index --auto-activate --show-budget --shell-policy prompt

# Specific model/URL
python cli.py chat --model different-model --url http://192.168.1.100:1234/v1
```

---

## Evaluation Testing (Requires LMStudio)

### 1. Run All Evaluations (Default)

```bash
python cli.py eval
```

Runs all cases across all 7 modes. Takes a few minutes.

Output: Rich table with PASS/FAIL for each case × mode, summary stats, saved to `evals/results/{timestamp}.json`.

### 2. Compare Injection Strategies

```bash
python cli.py eval --modes eager_full,deferred_full
```

Direct comparison: full injection vs. index+deferred. Answers: does deferred loading hurt quality?

### 3. Run Specific Modes

```bash
# Baseline (no skills, no tools)
python cli.py eval --modes bare

# Only full (skills + tools, full injection)
python cli.py eval --modes eager_full

# Progressive buildup
python cli.py eval --modes bare,eager_context,eager_tools,eager_full

# Deferred progression
python cli.py eval --modes bare,deferred_context,deferred_tools,deferred_full
```

**Mode meanings:**

| Mode | Skills | Tools | Injection |
|------|--------|-------|-----------|
| `bare` | ✗ | ✗ | — |
| `eager_context` | ✓ | ✗ | Full |
| `eager_tools` | ✗ | ✓ | Full |
| `eager_full` | ✓ | ✓ | Full |
| `deferred_context` | ✓ | ✗ | Index |
| `deferred_tools` | ✗ | ✓ | Deferred |
| `deferred_full` | ✓ | ✓ | Index + Deferred |

### 4. Run Specific Test Cases

```bash
python cli.py eval --cases calc_basic_arithmetic
python cli.py eval --cases calc_basic_arithmetic,debug_keyerror
```

### 5. Combined

```bash
# Compare two injection strategies on one case
python cli.py eval --modes eager_full,deferred_full --cases calc_basic_arithmetic
```

### 6. Check Results

Results saved to `evals/results/`:

```bash
ls -lt evals/results/ | head -1  # Latest
cat evals/results/latest.json | python -m json.tool | head -50
```

JSON format per result: `case_id`, `mode`, `response`, `duration_seconds`, `passed`, `matched_keywords`.

---

## Programmatic Testing

### Tool Discovery

```python
from local_skills.registry import ToolRegistry
from pathlib import Path

registry = ToolRegistry(Path("tools"))
registry.discover()

for tool in registry.list_tools():
    print(f"{tool.name}: {tool.description}")
```

### Skill Discovery

```python
from local_skills.registry import SkillRegistry
from pathlib import Path

registry = SkillRegistry(Path("skills"))
registry.discover()

for skill in registry.list_skills():
    print(f"{skill.name}: {skill.tools}")
```

### Token Estimation

```python
from local_skills.tokens import estimate_tokens

tokens = estimate_tokens("Your text here")
print(f"~{tokens} tokens")
```

### Chat Session Directly

```python
from local_skills.client import LMStudioClient
from local_skills.registry import ToolRegistry, SkillRegistry
from local_skills.runtime import ChatSession
from pathlib import Path

client = LMStudioClient()
tool_registry = ToolRegistry(Path("tools"))
tool_registry.discover()
skills = SkillRegistry(Path("skills")).list_skills()

session = ChatSession(
    client=client,
    tool_registry=tool_registry,
    skills=skills,
    skill_injection="index",  # or "full", "none"
    show_budget=True,
    auto_activate=True,
)

response = session.chat("What is 2 + 3?")
print(response)
```

### Test Eval Runner

```python
from local_skills.eval import load_eval_cases, EvalRunner, EvalMode
from local_skills.client import LMStudioClient
from local_skills.registry import ToolRegistry, SkillRegistry
from pathlib import Path

runner = EvalRunner(
    LMStudioClient(),
    ToolRegistry(Path("tools")),
    SkillRegistry(Path("skills")),
)

cases = load_eval_cases(Path("evals/baseline"))
skills = SkillRegistry(Path("skills")).list_skills()

result = runner.run_one(cases[0], EvalMode.EAGER_FULL, skills)
print(f"{cases[0].id}: {'PASS' if result.passed else 'FAIL'}")
print(f"Response: {result.response[:100]}...")
```

---

## Feature Test Checklist

- [ ] **Tool execution** — calculator, file_reader, shell work correctly
- [ ] **Tool dispatch** — model calls tools, results injected, loop continues
- [ ] **Skill loading** — SKILL.md parsing, injection in system prompt
- [ ] **Full injection** — `--inject-skills full`, all content upfront
- [ ] **Index mode** — `--inject-skills index`, small system prompt
- [ ] **load_skill tool** — manually load skill in index mode
- [ ] **Auto-activation** — `--auto-activate`, skills load on keyword match
- [ ] **Token budget** — `--show-budget`, breakdown printed per turn
- [ ] **Eval modes** — all 7 modes run, comparison table correct
- [ ] **Shell policy prompt** — unknown commands prompt, "a" saves to whitelist
- [ ] **Shell policy block** — blocklisted commands allow once, never whitelist
- [ ] **Shell policy allow-all** — no prompts, warning printed
- [ ] **Shell policy deny-all** — all shell commands rejected
- [ ] **Whitelist persistence** — approve command, restart, still whitelisted
- [ ] **Error handling** — bad tool calls, missing skills, invalid modes

---

## Debugging Tips

### View System Prompt

```python
from local_skills.runtime import ChatSession
from local_skills.client import LMStudioClient
from local_skills.registry import ToolRegistry, SkillRegistry
from pathlib import Path

session = ChatSession(
    client=LMStudioClient(),
    tool_registry=ToolRegistry(Path("tools")),
    skills=SkillRegistry(Path("skills")).list_skills(),
    skill_injection="full",
)

print(session.system_prompt)
```

### View Tool Schemas

```python
from local_skills.registry import ToolRegistry
from pathlib import Path
import json

registry = ToolRegistry(Path("tools"))
registry.discover()

print(json.dumps(registry.get_openai_tools(), indent=2))
```

### Monitor Tool Calls

Tool calls logged to stderr:

```bash
python cli.py chat --skills python_debugging 2>&1 | grep -i tool
```

### Run One Eval Case Verbosely

```python
from local_skills.eval import load_eval_cases, EvalRunner, EvalMode
from local_skills.client import LMStudioClient
from local_skills.registry import ToolRegistry, SkillRegistry
from pathlib import Path

runner = EvalRunner(
    LMStudioClient(),
    ToolRegistry(Path("tools")),
    SkillRegistry(Path("skills")),
)

cases = load_eval_cases(Path("evals/baseline"))
case = cases[0]
skills = SkillRegistry(Path("skills")).list_skills()

result = runner.run_one(case, EvalMode.EAGER_FULL, skills)
print(f"Case ID: {case.id}")
print(f"Prompt: {case.prompt}")
print(f"Expected keywords: {case.expected_keywords}")
print(f"Response: {result.response}")
print(f"Passed: {result.passed}")
print(f"Matched: {result.matched_keywords}")
print(f"Duration: {result.duration_seconds}s")
```

---

## Quick Smoke Test

Verify everything works:

```bash
# No LMStudio needed
python cli.py tools list
python cli.py skills list
python -c "from tools.calculator import handler; print(handler('2 + 2'))"

# Requires LMStudio
python -c "from local_skills.client import LMStudioClient; print(LMStudioClient().list_models())"
python cli.py eval --modes bare,eager_full --cases calc_basic_arithmetic
```

All pass? System is ready.
