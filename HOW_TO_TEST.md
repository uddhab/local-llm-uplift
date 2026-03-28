# How to Test

## Prerequisites

- **LMStudio** running at `http://localhost:1234` with a model loaded (default: `qwen3.5-9b`)
- **Python 3.11+**
- **uv** installed (`curl -LsSf https://astral.sh/uv/install.sh | sh`)

## Setup

```bash
cd /mnt/4TB/projects/ai/local-skills
uv venv && uv pip install -e .
```

Verify the install:

```bash
uv run python -c "import local_skills; print('OK')"
```

---

## 1. Verify Registries (No LMStudio Required)

### List tools

```bash
uv run python cli.py tools list
```

Expected: Table showing `calculator`, `file_reader`, `shell` with descriptions.

### List skills

```bash
uv run python cli.py skills list
```

Expected: Table showing `python_debugging` with description and tools `shell, file_reader`.

### Test tool discovery directly

```bash
uv run python -c "
from pathlib import Path
from local_skills.registry import ToolRegistry, SkillRegistry

tr = ToolRegistry(Path('tools'))
tr.discover()
print('Tools:', [t.name for t in tr.list_tools()])

sr = SkillRegistry(Path('skills'))
sr.discover()
print('Skills:', [s.name for s in sr.list_skills()])
print('Skill tools:', sr.list_skills()[0].tools)
"
```

Expected:
```
Tools: ['calculator', 'file_reader', 'shell']
Skills: ['python_debugging']
Skill tools: ['shell', 'file_reader']
```

---

## 2. Test Tools Directly (No LMStudio Required)

### Calculator

```bash
uv run python -c "from tools.calculator import handler; print(handler('234 * 567'))"
# Expected: 132678

uv run python -c "from tools.calculator import handler; print(handler('2 + 3 * 4 - 1'))"
# Expected: 13

uv run python -c "from tools.calculator import handler; print(handler('2 ** 10'))"
# Expected: 1024

# Safety: should reject non-arithmetic
uv run python -c "from tools.calculator import handler; print(handler('__import__(\"os\").system(\"ls\")'))"
# Expected: Error: ...
```

### File reader

```bash
uv run python -c "from tools.file_reader import handler; print(handler('README.md', max_lines=5))"
# Expected: first 5 lines of README.md + truncation indicator

uv run python -c "from tools.file_reader import handler; print(handler('nonexistent.txt'))"
# Expected: Error: file not found: nonexistent.txt
```

### Shell

```bash
uv run python -c "from tools.shell import handler; print(handler(['python', '--version']))"
# Expected: Python 3.x.x

uv run python -c "from tools.shell import handler; print(handler(['ls', '-la', 'tools/']))"
# Expected: directory listing

uv run python -c "from tools.shell import handler; print(handler(['nonexistent_command']))"
# Expected: Error: command not found: 'nonexistent_command'
```

---

## 3. Test Config (No LMStudio Required)

```bash
# Default config
uv run python -c "from local_skills.config import Config; c = Config(); print(c.lmstudio_url, c.lmstudio_model)"
# Expected: http://localhost:1234/v1 qwen/qwen3.5-9b

# Override with env vars
LMSTUDIO_MODEL=test-model uv run python -c "from local_skills.config import Config; print(Config().lmstudio_model)"
# Expected: test-model
```

---

## 4. Test LMStudio Connection (Requires LMStudio)

Start LMStudio and load a model before running these tests.

### Check connection

```bash
uv run python -c "from local_skills.client import LMStudioClient; c = LMStudioClient(); print(c.list_models())"
```

Expected: List of loaded model IDs.

### Quick chat (no tools, no skills)

```bash
uv run python cli.py chat --no-skills
```

Type `Hello, who are you?` then `exit`. Should get a response from the model.

---

## 5. Test Chat With Tools (Requires LMStudio)

```bash
uv run python cli.py chat --no-skills
```

Try these prompts and watch stderr for `[tool]` dispatch logs:

| Prompt | Expected behavior |
|--------|-------------------|
| `What is 234 * 567?` | Calls `calculator`, responds with `132678` |
| `Read the first 5 lines of README.md` | Calls `file_reader`, shows file content |
| `Run python --version` | Calls `shell`, shows Python version |
| `What is 2^10 + 3^5?` | Calls `calculator` (possibly twice), responds with `1267` |

Check stderr output -- you should see lines like:
```
[tool] calculator({"expression": "234 * 567"})
```

---

## 6. Test Chat With Skills (Requires LMStudio)

### All skills loaded (default)

```bash
uv run python cli.py chat
```

### Specific skill

```bash
uv run python cli.py chat --skills python_debugging
```

Try this debugging prompt:
```
I'm getting this error:

Traceback (most recent call last):
  File "app.py", line 42, in process
    result = data["key"]["value"]
KeyError: 'value'

What's wrong?
```

**With skill:** Response should follow the structured 5-step approach (read traceback, identify category, etc.)

**Without skill (`--no-skills`):** Response will be more generic, less structured.

### Verify skill injection

To confirm the system prompt includes the skill, add a quick debug print:

```bash
uv run python -c "
from local_skills.registry import SkillRegistry
from local_skills.runtime import build_system_prompt
from pathlib import Path

sr = SkillRegistry(Path('skills'))
sr.discover()
prompt = build_system_prompt(sr.list_skills())
print(prompt[:200])
print(f'... ({len(prompt)} chars total)')
"
```

Expected: `You are a helpful assistant.\n\n## Skill: python_debugging\n\n...`

---

## 7. Test Evaluations (Requires LMStudio)

### Run all evaluations (all modes, all cases)

```bash
uv run python cli.py eval
```

This runs 5 cases x 4 modes = 20 evaluations. Takes a few minutes depending on model speed.

Expected output: Rich table with PASS/FAIL for each case/mode combination, plus `X/20 passed` summary.

### Run specific modes

```bash
# Only bare (no skills, no tools) -- baseline
uv run python cli.py eval --modes bare

# Only full (skills + tools) -- best case
uv run python cli.py eval --modes full

# Compare bare vs full
uv run python cli.py eval --modes bare,full
```

### Run specific cases

```bash
uv run python cli.py eval --cases calc_basic_arithmetic
uv run python cli.py eval --cases calc_basic_arithmetic,debug_keyerror
```

### Combined

```bash
uv run python cli.py eval --modes bare,full --cases calc_basic_arithmetic
```

### Check saved results

After running evals, results are saved as JSON:

```bash
ls evals/results/
cat evals/results/*.json | python -m json.tool | head -30
```

Each result contains: `case_id`, `mode`, `response`, `duration_seconds`, `passed`, `matched_keywords`.

---

## 8. What to Look For in Eval Results

The 4 modes reveal how skills and tools contribute:

| Mode | Skills | Tools | What it measures |
|------|--------|-------|------------------|
| `bare` | No | No | Raw model capability |
| `context` | Yes | No | Does the skill prompt improve reasoning? |
| `tools` | No | Yes | Does tool access improve accuracy? |
| `full` | Yes | Yes | Combined effect |

**Calculator tests:** Expect `bare` to sometimes fail (model does mental math wrong on large numbers), `tools` and `full` to pass (calculator tool gives exact answers).

**Debugging tests:** Expect `context` and `full` to produce more structured responses. `bare` may still pass keyword checks but with less structured analysis.

---

## 9. Test with a Different Model

If you have multiple models loaded in LMStudio:

```bash
# Chat with a different model
uv run python cli.py chat --model "different-model-name"

# Eval with a different model
uv run python cli.py eval --model "different-model-name"
```

Or use a different LMStudio instance:

```bash
uv run python cli.py chat --url http://192.168.1.100:1234/v1
```

---

## Quick Smoke Test (All-in-One)

Run this sequence to verify everything works end-to-end:

```bash
# 1. No LMStudio needed
uv run python cli.py tools list
uv run python cli.py skills list
uv run python -c "from tools.calculator import handler; print(handler('2 + 2'))"

# 2. Requires LMStudio
uv run python -c "from local_skills.client import LMStudioClient; print(LMStudioClient().list_models())"
uv run python cli.py eval --modes bare,full --cases calc_basic_arithmetic
```

If all of the above succeed, the system is working correctly.
