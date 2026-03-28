"""
MCP (Model Context Protocol) client — stdio transport.

Connects to MCP servers as subprocesses, fetches their tool schemas,
and dispatches tool calls on behalf of the model.
"""

import json
import subprocess
import sys
from pathlib import Path
from typing import Any


def _load_mcp_config(extra_paths: list[Path] | None = None) -> dict[str, dict]:
    """
    Load MCP server definitions from mcp.json files.

    Search order (later entries win):
      1. ~/.config/local-skills/mcp.json
      2. Each path in extra_paths
    """
    candidates = [
        Path.home() / ".config" / "local-skills" / "mcp.json",
    ]
    if extra_paths:
        candidates.extend(extra_paths)

    config: dict[str, dict] = {}
    for path in candidates:
        if path.exists():
            try:
                data = json.loads(path.read_text())
                config.update(data)
            except Exception as e:
                print(f"[mcp] warning: could not load {path}: {e}", file=sys.stderr)
    return config


class MCPServer:
    """
    Manages a single MCP server subprocess (stdio transport).

    Tool names exposed to the model are prefixed with ``<server_name>__``
    to avoid collisions across multiple servers.
    """

    def __init__(self, name: str, command: str, args: list[str], env: dict[str, str] | None = None):
        self.name = name
        self.command = command
        self.args = args
        self.env = env
        self._proc: subprocess.Popen | None = None
        self._req_id = 0
        # openai_name -> mcp_name
        self._tool_map: dict[str, str] = {}
        # OpenAI-format tool schemas
        self.tools: list[dict[str, Any]] = []

    # ------------------------------------------------------------------ lifecycle

    def start(self) -> None:
        self._proc = subprocess.Popen(
            [self.command, *self.args],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        self._initialize()
        self._fetch_tools()

    def stop(self) -> None:
        if self._proc:
            try:
                self._proc.terminate()
                self._proc.wait(timeout=3)
            except Exception:
                self._proc.kill()
            self._proc = None

    # ------------------------------------------------------------------ protocol

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def _send(self, msg: dict) -> None:
        assert self._proc and self._proc.stdin
        line = json.dumps(msg) + "\n"
        self._proc.stdin.write(line.encode())
        self._proc.stdin.flush()

    def _recv_response(self, expected_id: int) -> dict:
        """Read lines until we get the response matching expected_id (skip notifications)."""
        assert self._proc and self._proc.stdout
        while True:
            raw = self._proc.stdout.readline()
            if not raw:
                raise RuntimeError(f"[mcp:{self.name}] server closed stdout unexpectedly")
            raw = raw.strip()
            if not raw:
                continue
            msg = json.loads(raw)
            if msg.get("id") == expected_id:
                if "error" in msg:
                    raise RuntimeError(f"[mcp:{self.name}] error: {msg['error']}")
                return msg.get("result", {})
            # notification or unrelated message — skip

    def _request(self, method: str, params: dict | None = None) -> dict:
        req_id = self._next_id()
        msg: dict[str, Any] = {"jsonrpc": "2.0", "id": req_id, "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)
        return self._recv_response(req_id)

    def _notify(self, method: str, params: dict | None = None) -> None:
        msg: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
        if params is not None:
            msg["params"] = params
        self._send(msg)

    # ------------------------------------------------------------------ init / tools

    def _initialize(self) -> None:
        self._request("initialize", {
            "protocolVersion": "2024-11-05",
            "capabilities": {},
            "clientInfo": {"name": "local-skills", "version": "0.1.0"},
        })
        self._notify("notifications/initialized")

    def _fetch_tools(self) -> None:
        result = self._request("tools/list")
        self._load_tools(result.get("tools", []))

    def _load_tools(self, mcp_tools: list[dict]) -> None:
        self.tools = []
        self._tool_map = {}
        for t in mcp_tools:
            mcp_name: str = t["name"]
            openai_name = f"{self.name}__{mcp_name}"
            self._tool_map[openai_name] = mcp_name
            schema = t.get("inputSchema") or {"type": "object", "properties": {}}
            self.tools.append({
                "type": "function",
                "function": {
                    "name": openai_name,
                    "description": t.get("description", ""),
                    "parameters": schema,
                },
            })

    # ------------------------------------------------------------------ dispatch

    def handles(self, openai_tool_name: str) -> bool:
        return openai_tool_name in self._tool_map

    def call_tool(self, openai_tool_name: str, arguments: dict) -> str:
        mcp_name = self._tool_map[openai_tool_name]
        result = self._request("tools/call", {"name": mcp_name, "arguments": arguments})
        content = result.get("content", [])
        parts: list[str] = []
        for item in content:
            t = item.get("type")
            if t == "text":
                parts.append(item["text"])
            elif t == "image":
                parts.append(f"[image data omitted]")
            else:
                parts.append(json.dumps(item))
        return "\n".join(parts) if parts else str(result)


class MCPManager:
    """Starts and manages multiple MCP servers for a chat session."""

    def __init__(self) -> None:
        self._servers: list[MCPServer] = []

    @classmethod
    def from_names(
        cls,
        names: list[str],
        config_paths: list[Path] | None = None,
    ) -> "MCPManager":
        """
        Build an MCPManager from a list of server specs.

        Each entry in ``names`` is either:
          - A plain name (looked up in mcp.json)
          - A JSON object string with at least ``name``, ``command``, ``args``
        """
        config = _load_mcp_config(config_paths)
        manager = cls()
        for spec in names:
            if spec.lstrip().startswith("{"):
                try:
                    entry = json.loads(spec)
                    name = entry["name"]
                    command = entry["command"]
                    args = entry.get("args", [])
                    env = entry.get("env")
                except (json.JSONDecodeError, KeyError) as e:
                    print(f"[mcp] invalid server spec {spec!r}: {e}", file=sys.stderr)
                    continue
            else:
                name = spec
                if name not in config:
                    print(f"[mcp] unknown server {name!r} — not found in mcp.json", file=sys.stderr)
                    continue
                entry = config[name]
                command = entry["command"]
                args = entry.get("args", [])
                env = entry.get("env")

            server = MCPServer(name=name, command=command, args=args, env=env)
            try:
                server.start()
                manager._servers.append(server)
                print(f"[mcp] {name}: {len(server.tools)} tools loaded", file=sys.stderr)
            except Exception as e:
                print(f"[mcp] failed to start {name!r}: {e}", file=sys.stderr)

        return manager

    def get_tools(self) -> list[dict[str, Any]]:
        tools: list[dict] = []
        for s in self._servers:
            tools.extend(s.tools)
        return tools

    def handles(self, tool_name: str) -> bool:
        return any(s.handles(tool_name) for s in self._servers)

    def call_tool(self, tool_name: str, arguments: dict) -> str:
        for s in self._servers:
            if s.handles(tool_name):
                return s.call_tool(tool_name, arguments)
        return f"Error: no MCP server handles tool '{tool_name}'"

    def stop_all(self) -> None:
        for s in self._servers:
            s.stop()
        self._servers.clear()
