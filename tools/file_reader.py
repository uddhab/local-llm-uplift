from pathlib import Path

TOOL_DEFINITION = {
    "name": "file_reader",
    "description": "Read a file from the filesystem and return its contents",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Path to the file to read",
            },
            "max_lines": {
                "type": "integer",
                "description": "Maximum number of lines to return (default 100)",
            },
        },
        "required": ["path"],
    },
}

MAX_FILE_SIZE = 1 * 1024 * 1024  # 1 MB


def handler(path: str, max_lines: int = 100) -> str:
    p = Path(path)
    if not p.exists():
        return f"Error: file not found: {path}"
    if not p.is_file():
        return f"Error: not a file: {path}"
    if p.stat().st_size > MAX_FILE_SIZE:
        return f"Error: file too large (>{MAX_FILE_SIZE // 1024}KB): {path}"
    try:
        lines = p.read_text(errors="replace").splitlines()
    except Exception as e:
        return f"Error reading file: {e}"
    truncated = len(lines) > max_lines
    output = "\n".join(lines[:max_lines])
    if truncated:
        output += f"\n... (truncated at {max_lines} lines, {len(lines)} total)"
    return output
