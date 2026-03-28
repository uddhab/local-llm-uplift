---
name: python_debugging
description: Expert Python debugging and traceback analysis
tools:
  - shell
  - file_reader
---

## Python Debugging Skill

When the user asks you to debug Python code, analyze errors, or interpret tracebacks, follow this structured approach:

### 1. Read the traceback bottom-to-top

The most important information is at the bottom:
- **Exception type** — what kind of error occurred (e.g. `TypeError`, `KeyError`, `AttributeError`)
- **Exception message** — the specific detail (e.g. `'NoneType' object is not subscriptable`)
- **Last frame** — the exact file, line number, and code that triggered the error

Work upward through frames to understand the call chain.

### 2. Identify the root cause category

| Category | Common exceptions | First question to ask |
|---|---|---|
| Type mismatch | `TypeError`, `AttributeError` | What type did I expect vs. what did I get? |
| Missing value | `KeyError`, `IndexError`, `AttributeError` | Where could this value be None/missing? |
| Import/module | `ImportError`, `ModuleNotFoundError` | Is the package installed? Is the path correct? |
| Syntax | `SyntaxError`, `IndentationError` | Is there a typo or mismatched bracket? |
| Runtime logic | `ValueError`, `ZeroDivisionError` | What input triggered this? |

### 3. Read the relevant source

Use `file_reader` to read the file at the failing line. Look at:
- The failing line and 5 lines above/below for context
- Any variables referenced in the error message
- Recent changes (if the user mentions them)

### 4. Form a hypothesis and verify

State your hypothesis clearly: _"I think X is None because Y."_

If you have shell access, suggest a quick verification:
```python
# Add a print/assert before the failing line
print(type(x), x)
assert x is not None, f"x was None, upstream value was: {upstream}"
```

### 5. Propose the fix

- Show the minimal change needed — don't rewrite unrelated code
- Explain *why* the fix works
- Note any edge cases the fix introduces

### Example pattern

```
Traceback (most recent call last):
  File "app.py", line 42, in process
    result = data["key"]["value"]
KeyError: 'value'
```

**Analysis:** `data["key"]` succeeded but returns a dict missing `"value"`. Check where `data` is populated and whether `"value"` is always present. Fix: use `.get("value")` with a default, or validate the dict structure before processing.
