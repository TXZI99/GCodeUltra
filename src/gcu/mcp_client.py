"""MCP (Model Context Protocol) user registry and stdio JSON-RPC 2.0 client.

Security rules:
- Servers are ONLY loaded from user-controlled HOME/mcp.json (never auto-imported from project repos).
- Tool invocations pass through the project's permission mode (Manual/Auto/Handsfree).
"""
from .i18n import tr

import json
import os
import re
import subprocess as sp
import tempfile
from pathlib import Path

from . import core


def registry_path() -> Path:
    return core.HOME / "mcp.json"


def _atomic_write(path: Path, data: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(
        mode="w", delete=False, dir=path.parent, encoding="utf8"
    ) as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(f.name, path)


def list_servers() -> dict[str, dict]:
    path = registry_path()
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf8"))
        return dict(data) if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def add_server(name: str, command: str, args: list[str] | None = None) -> dict:
    clean = name.strip()
    if not re.fullmatch(r"[a-zA-Z0-9_-]{1,40}", clean):
        raise ValueError(tr('MCP sunucu adı 1–40 harf, rakam, tire veya alt çizgi içermeli.'))
    cmd = command.strip()
    if not cmd:
        raise ValueError(tr('MCP başlatma komutu gerekli.'))
    servers = list_servers()
    entry = {
        "name": clean,
        "command": cmd,
        "args": [str(x) for x in (args or [])],
        "enabled": True,
    }
    servers[clean] = entry
    _atomic_write(registry_path(), servers)
    return entry


def remove_server(name: str) -> bool:
    servers = list_servers()
    if name not in servers:
        return False
    del servers[name]
    _atomic_write(registry_path(), servers)
    return True


def _rpc_stdio(entry: dict, method: str, params: dict | None = None, timeout: float = 10.0) -> dict:
    """Minimal JSON-RPC 2.0 over newline-delimited stdio (initialize + target request)."""
    cmd = [entry["command"], *entry.get("args", [])]
    proc = sp.Popen(
        cmd,
        stdin=sp.PIPE,
        stdout=sp.PIPE,
        stderr=sp.PIPE,
        creationflags=sp.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    assert proc.stdin is not None and proc.stdout is not None
    try:
        reqs = [
            {
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {},
                    "clientInfo": {"name": "GCodeUltra", "version": "0.9.0"},
                },
            },
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
            {
                "jsonrpc": "2.0",
                "id": 2,
                "method": method,
                "params": params or {},
            },
        ]
        payload = "".join(json.dumps(r, ensure_ascii=False) + "\n" for r in reqs).encode("utf8")
        out, err = proc.communicate(payload, timeout=timeout)
        responses = {}
        for line in out.decode("utf8", "replace").splitlines():
            line = line.strip()
            if not line:
                continue
            try:
                msg = json.loads(line)
                if isinstance(msg, dict) and "id" in msg:
                    responses[msg["id"]] = msg
            except ValueError:
                continue
        if 2 not in responses:
            raise RuntimeError(
                tr('MCP sunucusu beklenen yanıtı döndürmedi: ')
                + err.decode("utf8", "replace")[:200]
            )
        resp = responses[2]
        if "error" in resp:
            raise RuntimeError(tr('MCP hatası: ') + str(resp["error"]))
        return resp.get("result", {})
    finally:
        if proc.poll() is None:
            proc.terminate()


def list_tools(name: str) -> list[dict]:
    servers = list_servers()
    if name not in servers:
        raise KeyError(tr('MCP sunucusu bulunamadı: {}', f'{name}'))
    result = _rpc_stdio(servers[name], "tools/list", {})
    return list(result.get("tools", []))


def call_tool(
    name: str,
    tool_name: str,
    arguments: dict,
    mode: str,
    ui,
) -> dict:
    """Invoke an MCP tool with common project permission enforcement."""
    servers = list_servers()
    if name not in servers:
        raise KeyError(tr('MCP sunucusu bulunamadı: {}', f'{name}'))
    if mode in ("Manual", "Auto"):
        reply = ui.get_input(
            tr('MCP aracı çalıştırılsın mı? {}/{} {} [e/H]', f'{name}', f'{tool_name}', f'{json.dumps(arguments, ensure_ascii=False)}')
        )
        if reply.strip().lower() not in ("e","y"):
            raise PermissionError(tr('MCP araç çağrısı kullanıcı tarafından reddedildi.'))
    return _rpc_stdio(
        servers[name],
        "tools/call",
        {"name": tool_name, "arguments": arguments},
    )
