"""One-command agent setup: bundled skill, client MCP config, three-state verify.

The skill template and its manifest ship inside the package
(`ue_knowledge/skill_template/`), so `pip install ue-knowledge-base` is enough
to install the skill into an agent client — no separate download.
"""

from __future__ import annotations

import json
import platform
import re
import subprocess
import sys
from importlib.resources import files
from pathlib import Path
from typing import Any

SKILL_NAME = "ue-knowledge-base"
SKILL_FILE = "SKILL.md"
MANIFEST_FILE = "manifest.json"
MIN_PYTHON = (3, 10)
MAX_PYTHON_EXCLUSIVE = (3, 13)
DEFAULT_QUERY = "Actor component lifecycle BeginPlay order"


def _template_dir():
    return files("ue_knowledge").joinpath("skill_template")


def load_manifest() -> dict[str, Any]:
    return json.loads(_template_dir().joinpath(MANIFEST_FILE).read_text(encoding="utf-8"))


def read_skill() -> str:
    return _template_dir().joinpath(SKILL_FILE).read_text(encoding="utf-8")


# ---------------------------------------------------------------------------
# install / preflight
# ---------------------------------------------------------------------------


def preflight() -> dict[str, Any]:
    """State 1: package import, bundled skill readable, Python in range."""
    python_version = platform.python_version()
    older = tuple(int(part) for part in python_version.split(".")[:2])
    python_ok = MIN_PYTHON <= older < MAX_PYTHON_EXCLUSIVE
    try:
        from importlib.metadata import version as package_version

        package = package_version("ue-knowledge-base")
    except Exception:  # pragma: no cover - only on a broken install
        package = None
    try:
        manifest = load_manifest()
        skill = read_skill()
        manifest_ok = manifest.get("name") == SKILL_NAME
        skill_ok = bool(skill.strip())
        skill_version = manifest.get("skill_version")
    except (OSError, ValueError):
        manifest = {}
        skill_version = None
        manifest_ok = False
        skill_ok = False
    ok = bool(python_ok and package and manifest_ok and skill_ok)
    return {
        "ok": ok,
        "python": python_version,
        "python_ok": python_ok,
        "package": package,
        "manifest_ok": manifest_ok,
        "skill_readable": skill_ok,
        "skill_version": skill_version,
    }


def _skill_directory(
    target: str, scope: str, root: Path | None, directory: str | None
) -> Path:
    if directory:
        return Path(directory)
    manifest = load_manifest()
    targets = manifest.get("install_targets", {})
    entry = targets.get(target)
    if not entry:
        raise ValueError(f"unknown skill target: {target}")
    relative = entry.get(scope)
    if not relative:
        raise ValueError(
            f"target {target!r} has no {scope!r} location; pass --dir <path>"
        )
    base = Path.home() if scope == "user" else (root or Path.cwd())
    return base / relative


def install_skill(
    target: str,
    scope: str = "project",
    root: Path | None = None,
    directory: str | None = None,
    force: bool = False,
) -> dict[str, Any]:
    """Write SKILL.md + manifest.json into the agent's skill directory."""
    destination = _skill_directory(target, scope, root, directory)
    destination.mkdir(parents=True, exist_ok=True)
    written: list[str] = []
    unchanged: list[str] = []
    for name, content in (
        (SKILL_FILE, read_skill()),
        (MANIFEST_FILE, json.dumps(load_manifest(), ensure_ascii=False, indent=2) + "\n"),
    ):
        path = destination / name
        if path.exists():
            current = path.read_text(encoding="utf-8")
            if current == content:
                unchanged.append(str(path))
                continue
            if not force:
                return {
                    "status": "refused",
                    "reason": f"{path} exists with different content; pass --force to overwrite",
                    "target": target,
                    "scope": scope,
                    "path": str(destination),
                    "written": written,
                    "unchanged": unchanged,
                }
        path.write_text(content, encoding="utf-8", newline="\n")
        written.append(str(path))
    return {
        "status": "written" if written else "unchanged",
        "target": target,
        "scope": scope,
        "path": str(destination),
        "written": written,
        "unchanged": unchanged,
    }


# ---------------------------------------------------------------------------
# MCP client configuration
# ---------------------------------------------------------------------------


def _mcp_entry(command: str) -> dict[str, Any]:
    return {"command": command, "args": ["serve"]}


def _toml_block(command: str) -> str:
    return (
        "[mcp_servers.ue_kb]\n"
        f'command = "{command}"\n'
        'args = ["serve"]\n'
    )


def _client_path(client: str, scope: str, root: Path | None) -> tuple[Path, str]:
    manifest = load_manifest()
    clients = manifest.get("mcp_clients", {})
    entry = clients.get(client)
    if not entry:
        raise ValueError(f"unknown MCP client: {client}")
    relative = entry.get(scope)
    if not relative:
        raise ValueError(f"client {client!r} has no {scope!r} config location")
    base = Path.home() if scope == "user" else (root or Path.cwd())
    return base / relative, entry.get("format", "json")


def client_config(
    client: str, scope: str = "project", root: Path | None = None, command: str = "ue-kb"
) -> dict[str, Any]:
    """Describe the config file and snippet for one client without writing."""
    path, fmt = _client_path(client, scope, root)
    desired = _mcp_entry(command)
    snippet = (
        json.dumps({"mcpServers": {"ue_kb": desired}}, ensure_ascii=False, indent=2)
        if fmt == "json"
        else _toml_block(command)
    )
    return {
        "client": client,
        "scope": scope,
        "format": fmt,
        "path": str(path),
        "desired": desired,
        "snippet": snippet,
        "exists": path.exists(),
    }


_TOML_BLOCK_RE = re.compile(
    r"(?ms)^\[mcp_servers\.ue_kb\]\s*\n(.*?)(?=^\[|\Z)"
)


def _toml_entry(text: str) -> dict[str, Any] | None:
    match = _TOML_BLOCK_RE.search(text)
    if not match:
        return None
    body = match.group(1)
    command = re.search(r'^\s*command\s*=\s*"([^"]*)"', body, re.M)
    args = re.search(r"^\s*args\s*=\s*\[([^\]]*)\]", body, re.M)
    parsed_args = (
        [item.strip().strip('"') for item in args.group(1).split(",") if item.strip()]
        if args
        else []
    )
    return {"command": command.group(1) if command else "", "args": parsed_args}


def write_client_config(
    client: str,
    scope: str = "project",
    root: Path | None = None,
    command: str = "ue-kb",
    wire: bool = False,
    force: bool = False,
) -> dict[str, Any]:
    """Merge the ue_kb MCP entry into a client config.

    ``wire=False`` reports what would change; ``wire=True`` writes. Existing
    entries with different values are conflicts unless ``force`` is set —
    the tool never silently rewrites someone's MCP configuration.
    """
    described = client_config(client, scope=scope, root=root, command=command)
    path = Path(described["path"])
    desired = described["desired"]
    fmt = described["format"]

    existing: dict[str, Any] | None = None
    data: dict[str, Any] = {}
    if path.exists():
        text = path.read_text(encoding="utf-8")
        if fmt == "json":
            try:
                data = json.loads(text) if text.strip() else {}
            except json.JSONDecodeError as exc:
                return {**described, "status": "error", "reason": f"invalid JSON: {exc}"}
            existing = (data.get("mcpServers") or {}).get("ue_kb")
        else:
            existing = _toml_entry(text)
            text_before = text
    status = "missing"
    if existing is not None:
        status = "unchanged" if existing == desired else "conflict"
    if not wire:
        return {**described, "status": f"dry_run_{status}", "current": existing}
    if status == "conflict" and not force:
        return {
            **described,
            "status": "conflict",
            "current": existing,
            "reason": "different ue_kb entry already present; pass --force to replace",
        }

    path.parent.mkdir(parents=True, exist_ok=True)
    if fmt == "json":
        if existing is None:
            servers = data.setdefault("mcpServers", {})
            servers["ue_kb"] = desired
        else:
            data["mcpServers"]["ue_kb"] = desired
        path.write_text(
            json.dumps(data, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
            newline="\n",
        )
    else:
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        if existing is None:
            if text and not text.endswith("\n"):
                text += "\n"
            if text and not text.endswith("\n\n"):
                text += "\n"
            path.write_text(text + _toml_block(command), encoding="utf-8", newline="\n")
        else:
            path.write_text(
                _TOML_BLOCK_RE.sub(lambda _match: _toml_block(command), text, count=1),
                encoding="utf-8",
                newline="\n",
            )
    return {
        **described,
        "status": "written",
        "current": existing,
        "previous_status": status,
    }


# ---------------------------------------------------------------------------
# three-state verification
# ---------------------------------------------------------------------------


def _run(command: list[str], payload: str, timeout: int) -> subprocess.CompletedProcess:
    return subprocess.run(
        command,
        input=payload,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
    )


def _mcp_check(db: Path | None, model: str | None, timeout: int) -> dict[str, Any]:
    requests = [
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "ue-kb-skill-verify", "version": "1"},
            },
        },
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "ue_kb_info", "arguments": {}},
        },
    ]
    command = [sys.executable, "-m", "ue_knowledge.cli", "serve"]
    if db:
        command.extend(["--db", str(db)])
    if model:
        command.extend(["--model", model])
    try:
        result = _run(
            command, "\n".join(json.dumps(item) for item in requests) + "\n", timeout
        )
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if result.returncode != 0:
        return {
            "ok": False,
            "error": f"server exited {result.returncode}: {result.stderr[-300:]}",
        }
    try:
        responses = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        by_id = {item.get("id"): item for item in responses}
        tools = [tool["name"] for tool in by_id[2]["result"]["tools"]]
        info = by_id[3]["result"].get("structuredContent") or {}
        return {
            "ok": bool(tools) and bool(info),
            "protocol_version": by_id[1]["result"].get("protocolVersion"),
            "tools": tools,
            "info_ready": bool(info),
        }
    except (KeyError, TypeError, ValueError) as exc:
        return {"ok": False, "error": f"malformed handshake response: {exc}"}


def _agent_call_check(
    db: Path | None, model: str | None, query: str, timeout: int
) -> dict[str, Any]:
    command = [
        sys.executable, "-m", "ue_knowledge.cli", "query", query, "--top-k", "1", "--json",
    ]
    if db:
        command.extend(["--db", str(db)])
    if model:
        command.extend(["--model", model])
    try:
        result = _run(command, "", timeout)
    except (OSError, subprocess.SubprocessError) as exc:
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}"}
    if result.returncode != 0:
        return {"ok": False, "error": result.stderr[-300:] or f"exit {result.returncode}"}
    try:
        hits = json.loads(result.stdout)
    except json.JSONDecodeError as exc:
        return {"ok": False, "error": f"non-JSON query output: {exc}"}
    if not isinstance(hits, list) or not hits:
        return {"ok": False, "error": "query returned no hits"}
    first = hits[0]
    return {
        "ok": bool(first.get("source") and first.get("heading")),
        "source": first.get("source"),
        "heading": first.get("heading"),
        "raw_score": first.get("raw_score"),
        "query": query,
    }


def verify(
    db: Path | None = None,
    model: str | None = None,
    run_mcp: bool = True,
    run_agent_call: bool = True,
    query: str = DEFAULT_QUERY,
    timeout: int = 180,
) -> dict[str, Any]:
    """Report the three independent states the skill relies on."""
    state: dict[str, Any] = {"install": preflight()}
    if run_mcp:
        state["mcp"] = _mcp_check(db, model, timeout)
    else:
        state["mcp"] = {"ok": None, "skipped": True}
    if run_agent_call:
        state["agent_call"] = _agent_call_check(db, model, query, timeout)
    else:
        state["agent_call"] = {"ok": None, "skipped": True}
    checks = [state["install"]["ok"]]
    for name in ("mcp", "agent_call"):
        if not state[name].get("skipped"):
            checks.append(bool(state[name]["ok"]))
    state["ok"] = all(checks)
    state["notes"] = {
        "agent_call": (
            "proves one real query through the CLI path an agent uses; whether "
            "the client actually chooses the tool still depends on the client "
            "honouring the skill instructions"
        )
    }
    return state
