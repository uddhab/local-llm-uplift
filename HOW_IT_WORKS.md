# How It Works

This document explains the internals of the local-skills system — how the pieces fit together and why the model behaves the way it does.

---

## The Conversation Loop

Every chat session follows this cycle:

```
User input → System prompt + history → LMStudio API → Response
                                                        ↓
                                            Has tool calls? ──yes──→ Dispatch tools
                                                 │                        ↓
                                                 no              Append tool results
                                                 │                        ↓
                                                 ↓               Loop back to API
                                           Print response
```

1. User types a message
2. `ChatSession` builds the message list: system prompt (message 0) + conversation history + new user message
3. Sends to LMStudio's OpenAI-compatible API with tool definitions
4. If the response contains tool calls, dispatch each one, append results, send back to the API
5. Repeat step 4 until the model responds with text (or 10 rounds max)
6. Print the text response

Code: `src/local_skills/runtime.py` — `ChatSession.chat()` and `ChatSession._dispatch()`

---

## Skill Injection

Skills are markdown files (`SKILL.md`) containing procedural knowledge — step-by-step instructions that guide the model's behavior. They're injected into the system prompt so the model follows them from the start.

### Full Injection (`--inject-skills full`)

All skill content is embedded directly in the system prompt:

```
You are a helpful assistant.

## Skill: python_debugging

When the user asks you to debug Python code:
1. Read the full traceback bottom to top
2. Identify the exception type and message
...
```

Pros: Model has all knowledge from turn 1. No extra tool calls needed.
Cons: ~2K tokens per skill. 5 skills = ~10K tokens consumed before the conversation starts.

### Index Mode (`--inject-skills index`)

System prompt lists skills by name and description only:

```
You are a helpful assistant.

## Available Skills
Use the `load_skill` tool to activate a skill before using its approach.
- python_debugging: Expert Python debugging and traceback analysis
```

When the model needs a skill, it calls `load_skill` (a built-in tool). The skill content is injected as a system message, keeping it in context for the rest of the conversation.

Pros: System prompt stays tiny (~350 tokens). Skills loaded only when needed.
Cons: Model must recognize when to load a skill. Small models may not reliably use meta-tools.

### Auto-Activation (`--auto-activate`)

A heuristic that bridges the gap: before sending to the model, the runtime checks if the user's message matches any skill's description keywords. If >50% keyword overlap, the skill is auto-loaded without the model needing to call `load_skill`.

Example: User says "I have a TypeError in my Python code" → matches `python_debugging` keywords → skill auto-loaded.

Code: `src/local_skills/runtime.py` — `ChatSession._auto_activate_skills()`

---

## Tool Dispatch

Tools are Python files in the `tools/` directory. Each exports a `TOOL_DEFINITION` dict (OpenAI function schema) and a `handler()` function.

### Discovery

At startup, `ToolRegistry` scans the `tools/` directory:
1. Finds all `*.py` files
2. Imports each via `importlib.util`
3. Reads `TOOL_DEFINITION` and `handler` from the module
4. Registers them for later dispatch

### Dispatch Flow

When the model's response includes tool calls:
1. Parse the tool name and JSON arguments from the API response
2. Check built-in handlers first (`load_skill`, `get_tool_schema`)
3. Fall back to the tool registry
4. Call the handler with parsed arguments
5. Return the result as a tool message
6. Send the updated conversation back to the API

### Deferred Tool Schemas

In index mode, tool schemas aren't all sent upfront. Only `load_skill` and `get_tool_schema` are registered initially. When a skill is loaded, its declared tool dependencies get their full schemas registered. This saves tokens on tool definitions the model may never use.

Code: `src/local_skills/registry.py` — `ToolRegistry`, `src/local_skills/runtime.py` — `ChatSession._dispatch()`

---

## When You Ask How Something Works on the Project Itself

You might notice the model can answer questions about its own code, configuration, and architecture — "How does the skill registry work?" or "What tools are available?" This isn't magic; it's a combination of several mechanisms:

### 1. Skills Describe Capabilities

When skills are loaded (full or index mode), the system prompt tells the model what it can do. The model reads its own instructions and can explain them. For example, with `python_debugging` loaded, the model knows it should "read the traceback bottom to top" because that instruction is literally in its context.

### 2. The `file_reader` Tool

The model can read any project file. When you ask "how does the calculator tool work?", the model can call `file_reader` on `tools/calculator.py` and read the source code. It's reading its own implementation.

### 3. The `shell` Tool

The model can run `ls`, `find`, `grep`, etc. to explore the project directory. It can discover files it didn't know about, check git history, or run Python snippets to inspect module structure.

### 4. The `load_skill` and `get_tool_schema` Tools

In index mode, the model can introspect its own capabilities — calling `load_skill` to read what a skill does, or `get_tool_schema` to see a tool's parameter interface. These are self-referential tools: the model uses tools to learn about its tools.

### 5. System Prompt Context

The base system prompt and any loaded skills give the model a "sense of self." It knows it's a helpful assistant with certain skills and tools available. When asked about itself, it synthesizes this context into an answer.

### What the Model Can't Do

The model **cannot** read its own conversation history programmatically, inspect the `ChatSession` object at runtime, or access anything outside the tools it's given. Its self-knowledge is limited to:
- What's in the system prompt (skills, tool list)
- What it can read via tools (project files, filesystem)
- What it remembers from the current conversation

It doesn't have privileged access — it discovers things the same way a user would, just faster.

---

## Token Budget

With 135K context, token management matters. The `--show-budget` flag tracks:

- **System tokens**: Base prompt + injected skills
- **Tool tokens**: Tool schema definitions sent to the API
- **Conversation tokens**: All user + assistant + tool messages so far
- **Remaining**: Estimated tokens left before hitting the context limit

Token estimation uses `len(text) // 4` — a rough heuristic that avoids needing a tokenizer dependency. It's not exact, but it's close enough to warn when you're approaching the limit.

```
[budget] system: 200 | tools: 500 | conversation: 3,200 | remaining: ~131,100
```

Code: `src/local_skills/tokens.py` — `estimate_tokens()`

---

## Evaluation Framework

The eval system measures whether skills and tools actually help the model:

### Modes

| Mode | Skills | Tools | Injection | Purpose |
|------|--------|-------|-----------|---------|
| `bare` | No | No | — | Raw model baseline |
| `eager_context` | Yes | No | Full | Do skills improve reasoning? |
| `eager_tools` | No | Yes | Full | Do tools improve accuracy? |
| `eager_full` | Yes | Yes | Full | Combined effect |
| `deferred_context` | Yes | No | Index | Does deferred loading hurt quality? |
| `deferred_tools` | No | Yes | Deferred | Deferred tool schemas overhead? |
| `deferred_full` | Yes | Yes | Index + Deferred | Full deferred stack |

### How a Test Case Works

Each YAML test case specifies a prompt and expected keywords:

```yaml
id: calc_basic_arithmetic
prompt: "What is 234 * 567?"
expected_keywords: ["132678"]
```

The runner sends the prompt in each mode, records the response, and checks if expected keywords appear. Results are saved as timestamped JSON and displayed as a comparison table.

Code: `src/local_skills/eval.py` — `EvalRunner`, `load_eval_cases()`, `print_comparison()`

---

## Shell Command Safety

The shell tool doesn't run commands blindly. A `ShellPolicy` gates every shell invocation with a whitelist/blocklist system.

### Three-tier Decision

```
Model requests shell command
         ↓
  Extract basename (command[0])
         ↓
  ┌─────────────────────────────────────┐
  │ In whitelist? (python, ls, git...) │──yes──→ Execute immediately
  └─────────────────────────────────────┘
         │ no
  ┌─────────────────────────────────────┐
  │ In blocklist? (rm, sudo, curl...)  │──yes──→ Prompt user: [y] once / [n] deny
  └─────────────────────────────────────┘         (never added to whitelist)
         │ no
  ┌─────────────────────────────────────┐
  │ Unknown command                     │──→ Prompt user: [y] once / [n] deny / [a] always
  └─────────────────────────────────────┘    ("a" adds to whitelist + saves to disk)
```

### Whitelist

Pre-approved commands that execute without prompting: `python`, `python3`, `ls`, `cat`, `head`, `tail`, `git`, `grep`, `find`, `echo`, `wc`, `sort`, `diff`, and others.

The whitelist is persistent — saved to `shell_whitelist.yaml` in the project root. When a user approves an unknown command with "always allow", it's added to this file and survives across sessions.

### Blocklist

Known-dangerous commands: `rm`, `sudo`, `chmod`, `curl`, `wget`, `ssh`, `kill`, `shutdown`, `dd`, `mkfs`, etc.

Blocklisted commands can be allowed **once** on explicit user approval, but they can **never** be added to the whitelist. This prevents accidental permanent approval of destructive commands.

### System Prompt Integration

The shell policy is communicated to the model in the system prompt:

```
## Shell Policy
Shell commands are subject to user approval. Whitelisted commands run immediately.
Other commands will prompt the user. Some commands are blocked by default.
Whitelisted: cat, diff, echo, find, git, grep, head, ls, python, ...
Prefer whitelisted commands when possible.
```

This helps the model prefer whitelisted commands. Instead of `curl http://... | python`, it might use `python -c "import urllib..."` since `python` is whitelisted but `curl` is blocked.

### Policy Modes

- `--shell-policy prompt` (default): Full whitelist/blocklist/ask flow
- `--shell-policy allow-all`: No restrictions, all commands execute (prints a warning)
- `--shell-policy deny-all`: All shell commands rejected

Code: `src/local_skills/shell_policy.py` — `ShellPolicy`, `src/local_skills/runtime.py` — `ChatSession._check_shell_policy()`
