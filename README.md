# Local Skills System for Qwen3.5 9B

Augment a local 9B model with skills and tools to make it more capable — similar to how Anthropic popularizes skills for Claude.

**Hardware**: 16GB VRAM, 32GB RAM · **Model**: Qwen3.5 9B, 135K context, full GPU offload · **Runtime**: LMStudio

## Motivation

Local models have basic knowledge but can't learn new things on their own. The idea: teach them like a junior developer, by giving them checklists, examples, and tools to work with. Low-parameter models need more skills to be useful.

**4-step evaluation strategy:**
1. Give model a problem — no hints, no examples. Record output (baseline).
2. Give model the same problem with context/hints/examples. Record output.
3. Add tools (executable functions the model can call).
4. Add skills (procedural knowledge injected into the system prompt).

## Architecture

No frameworks — just the `openai` Python library talking to LMStudio's OpenAI-compatible API. Three layers:

- **Runtime** — conversation loop + tool call dispatch
- **Registry** — discovers and loads skills/tools from the filesystem
- **Evaluator** — runs the 4-step comparison to measure improvement

Skills are injected as system prompt text. With 135K context, even 20 skills at ~2K tokens each is only 40K tokens.

## Project Structure

```
local-skills/
├── pyproject.toml                  # deps: openai, pydantic, rich, pyyaml
├── cli.py                          # Entry point
├── src/local_skills/
│   ├── client.py                   # LMStudio API wrapper
│   ├── models.py                   # Pydantic: Skill, ToolDefinition, EvalResult
│   ├── registry.py                 # Discovers skills/ and tools/ directories
│   ├── runtime.py                  # Conversation loop + tool dispatch
│   └── eval.py                     # 4-mode evaluation runner
├── tools/                          # Python files: TOOL_DEFINITION dict + handler()
│   └── calculator.py
├── skills/                         # SKILL.md packages (Anthropic open standard)
│   └── python_debugging/
│       ├── SKILL.md
│       └── examples/
└── evals/
    ├── baseline/                   # YAML test cases
    └── results/                    # Timestamped JSON outputs
```

## Skill Format (SKILL.md)

```markdown
---
name: python_debugging
description: Expert Python debugging and traceback analysis
tools:
  - shell
  - file_reader
---

## Python Debugging Skill

When the user asks you to debug Python code or analyze errors:

1. Read the full traceback bottom to top
2. Identify the exception type and message
...
```

## Tool Format

```python
# tools/calculator.py
TOOL_DEFINITION = {
    "name": "calculator",
    "description": "Evaluate a mathematical expression",
    "parameters": {
        "type": "object",
        "properties": {
            "expression": {"type": "string"}
        },
        "required": ["expression"]
    }
}

def handler(expression: str) -> str:
    return str(result)
```

## CLI

```
python cli.py chat                              # All skills active
python cli.py chat --skills python_debugging    # Specific skills only
python cli.py chat --no-skills                  # Bare model
python cli.py eval                              # Run all eval cases
python cli.py skills list
python cli.py tools list
```

## Implementation Phases

- [ ] **Phase 1** — Walking skeleton: connect to LMStudio, basic chat loop
- [ ] **Phase 2** — Tools: tool registry, calculator, tool call dispatch
- [ ] **Phase 3** — Skills: SKILL.md parser, system prompt injection, `python_debugging` skill
- [ ] **Phase 4** — Evaluation: 4-mode runner, YAML test cases, JSON results
