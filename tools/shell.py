import subprocess

TOOL_DEFINITION = {
    "name": "shell",
    "description": "Run a shell command and return its output (stdout + stderr)",
    "parameters": {
        "type": "object",
        "properties": {
            "command": {
                "type": "array",
                "items": {"type": "string"},
                "description": "Command and arguments as a list, e.g. ['python', '--version']",
            },
            "timeout": {
                "type": "integer",
                "description": "Timeout in seconds (default 30)",
            },
        },
        "required": ["command"],
    },
}

MAX_OUTPUT_BYTES = 10 * 1024  # 10 KB


def handler(command: list[str] | str, timeout: int = 30) -> str:
    if isinstance(command, str):
        import shlex
        command = shlex.split(command)
    if not command:
        return "Error: command must be a non-empty list"
    try:
        result = subprocess.run(
            command,
            shell=False,
            timeout=timeout,
            capture_output=True,
            text=True,
        )
    except subprocess.TimeoutExpired:
        return f"Error: command timed out after {timeout}s"
    except FileNotFoundError:
        return f"Error: command not found: {command[0]!r}"
    except Exception as e:
        return f"Error: {type(e).__name__}: {e}"

    output = result.stdout + result.stderr
    if len(output.encode()) > MAX_OUTPUT_BYTES:
        output = output.encode()[:MAX_OUTPUT_BYTES].decode(errors="replace")
        output += f"\n... (truncated at {MAX_OUTPUT_BYTES // 1024}KB)"

    if result.returncode != 0:
        return f"Exit code {result.returncode}:\n{output}"
    return output or "(no output)"
