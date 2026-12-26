"""ue-kb command-line interface with stable JSON contracts."""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

import ue_knowledge
from . import __version__, config
from .audit import audit_payload_for_cli
from .build import build_index
from .federation import federated_query, parse_index_specs
from .index_store import (
    IndexErrorBase,
    IndexSchemaMismatch,
    corpus_fingerprint,
    load_current,
    read_manifest,
)
from .query import format_results, query, query_envelope
from .skill_install import (
    client_config,
    install_skill,
    load_manifest,
    read_skill,
    verify as verify_skill,
)

HF_MIRROR = "https://hf-mirror.com"

# Shared --model help: the flag is optional so UE_KB_MODEL can apply.
_MODEL_HELP = "Hub repo id or local model directory (default: UE_KB_MODEL, else the built-in model)"


def _emit(payload, json_mode: bool) -> None:
    if json_mode:
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(payload)


def _error_payload(exc: Exception, default_code: str = "RUNTIME_ERROR") -> dict[str, str]:
    if isinstance(exc, IndexErrorBase):
        return exc.as_dict()
    if isinstance(exc, config.AsciiPathError):
        return {"code": "INVALID_INDEX_PATH", "message": str(exc), "action": "choose an ASCII-only --db path"}
    if isinstance(exc, FileNotFoundError):
        message = str(exc)
        if "corpus" in message.lower():
            return {"code": "CORPUS_NOT_FOUND", "message": message, "action": "check --source or UE_KB_SOURCE"}
        return {"code": "INDEX_NOT_FOUND", "message": message, "action": "ue-kb build"}
    message = str(exc)
    lowered = message.lower()
    if any(word in lowered for word in ("hnsw", "segment", "backfill", "corrupt", "sqlite")):
        return {"code": "INDEX_CORRUPT", "message": message, "action": "ue-kb build --force"}
    if default_code == "MODEL_UNAVAILABLE":
        return {
            "code": default_code,
            "message": message,
            "action": "check the network, then retry ue-kb download-model (mirror fallback is automatic)",
        }
    return {
        "code": default_code,
        "message": message,
        "action": "run ue-kb doctor; if the problem persists, file an issue",
    }


def _fail(exc: Exception, json_mode: bool, default_code: str = "RUNTIME_ERROR") -> int:
    payload = _error_payload(exc, default_code)
    if json_mode:
        _emit(payload, True)
        print(f"[!] {payload['message']}", file=sys.stderr)
    else:
        print(f"[!] {payload['message']}\n    下一步: {payload['action']}", file=sys.stderr)
    return 1


def cmd_build(args: argparse.Namespace) -> int:
    try:
        summary = build_index(
            source_dir=config.source_dir(args.source),
            chroma_dir=config.chroma_dir(args.db),
            model_name=args.model,
            force=args.force,
            append=args.append,
            offline=not args.online,
            scope=args.scope,
            provenance_path=args.provenance,
            source_registry=args.source_registry,
            evidence_manifest=args.evidence_manifest,
            claim_ledger=args.claim_ledger,
            strict_provenance=args.strict_provenance,
            lexical_only=getattr(args, "lexical_only", False),
            progress=lambda message: print(f"[*] {message}", file=sys.stderr),
        )
    except Exception as exc:
        return _fail(exc, args.json)
    _emit(summary, args.json)
    return 0


def cmd_query(args: argparse.Namespace) -> int:
    try:
        if args.envelope:
            results = query_envelope(
                args.query,
                top_k=args.top_k,
                chroma_dir=config.chroma_dir(args.db),
                model_name=args.model,
                offline=not args.online,
                profile=args.profile,
                demote_frontmatter=args.demote_frontmatter,
                engine_version=getattr(args, "engine_version", None),
            )
        else:
            results = query(
                args.query,
                top_k=args.top_k,
                chroma_dir=config.chroma_dir(args.db),
                model_name=args.model,
                offline=not args.online,
                profile=args.profile,
                demote_frontmatter=args.demote_frontmatter,
            )
    except Exception as exc:
        return _fail(exc, args.json)
    if args.envelope:
        _emit(results if args.json else json.dumps(results, ensure_ascii=False, indent=2), True)
    else:
        _emit(results if args.json else format_results(results, args.query), args.json)
    return 0


def cmd_audit_corpus(args: argparse.Namespace) -> int:
    payload = audit_payload_for_cli(
        config.source_dir(args.source),
        provenance=args.provenance,
        scope=args.scope,
        source_registry=args.source_registry,
        evidence_manifest=args.evidence_manifest,
        claim_ledger=args.claim_ledger,
        allow_pending=args.allow_pending,
    )
    _emit(payload if args.json else json.dumps(payload, ensure_ascii=False, indent=2), args.json)
    return 0 if payload["release_ready"] or (args.allow_pending and payload.get("working_ready")) else 1


def cmd_federated_query(args: argparse.Namespace) -> int:
    try:
        indexes = parse_index_specs(args.index)
        payload = federated_query(
            args.query,
            indexes,
            top_k=args.top_k,
            model_name=args.model,
            offline=not args.online,
            profile=args.profile,
            demote_frontmatter=args.demote_frontmatter,
        )
    except Exception as exc:
        return _fail(exc, args.json)
    _emit(payload if args.json else json.dumps(payload, ensure_ascii=False, indent=2), True)
    return 0 if payload["groups"] and not payload["errors"] else 1


def _info(args: argparse.Namespace) -> dict:
    root = config.chroma_dir(args.db)
    config.check_ascii_path(root, "索引")
    generation = load_current(root)
    manifest = read_manifest(generation)
    source = config.source_dir(args.source) if getattr(args, "source", None) else config.source_dir(
        manifest["corpus"].get("source")
    )
    provenance = getattr(args, "provenance", None) or manifest.get("provenance", {}).get("path")
    source_registry = getattr(args, "source_registry", None) or manifest.get("source_registry")
    extra_files = [path for path in (provenance, source_registry) if path]
    stale = None
    if source.is_dir():
        fingerprint, _ = corpus_fingerprint(source, extra_files=[Path(path) for path in extra_files])
        stale = fingerprint != manifest["corpus"]["sha256"]
    return {
        "collection": config.COLLECTION_NAME,
        "documents": manifest["corpus"]["chunks"],
        "chroma_dir": str(root),
        "generation": generation.name,
        "manifest": manifest,
        "stale": stale,
        "model_matches": (
            bool(manifest.get("lexical_only"))
            or manifest["embedding"]["model"]
            == config.model_identity(config.resolve_model(args.model))
        ),
    }


def cmd_info(args: argparse.Namespace) -> int:
    try:
        payload = _info(args)
    except Exception as exc:
        return _fail(exc, args.json)
    if args.json:
        _emit(payload, True)
    else:
        print(f"collection : {payload['collection']}")
        print(f"documents  : {payload['documents']}")
        print(f"generation : {payload['generation']}")
        print(f"schema     : {payload['manifest']['schema_version']}")
        print(f"model      : {payload['manifest']['embedding']['model']}")
        print(f"model match: {payload['model_matches']}")
        print(f"stale      : {payload['stale']}")
        print(f"chroma_dir : {payload['chroma_dir']}")
    return 0


def _doctor_index(args: argparse.Namespace) -> dict:
    """Return a stable, compact index identity for ``ue-kb doctor``."""
    empty = {
        "ready": False,
        "generation": None,
        "schema_version": None,
        "corpus": {
            "source": None,
            "sha256": None,
            "documents": None,
            "chunks": None,
            "stale": None,
        },
        "model_matches": False,
    }
    try:
        info = _info(args)
    except Exception as exc:
        empty["error"] = _error_payload(exc)
        return empty

    manifest = info["manifest"]
    corpus = manifest.get("corpus", {})
    return {
        "ready": True,
        "generation": info["generation"],
        "schema_version": manifest.get("schema_version"),
        "corpus": {
            "source": corpus.get("source"),
            "sha256": corpus.get("sha256"),
            "documents": corpus.get("documents"),
            "chunks": corpus.get("chunks"),
            "stale": info["stale"],
        },
        "model_matches": info["model_matches"],
    }


def _mcp_smoke(args: argparse.Namespace) -> dict:
    """Exercise the local MCP stdio handshake and optionally one query."""
    requests = [
        {
            "jsonrpc": "2.0", "id": 1, "method": "initialize",
            "params": {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "ue-kb-doctor", "version": __version__},
            },
        },
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {
            "jsonrpc": "2.0", "id": 3, "method": "tools/call",
            "params": {"name": "ue_kb_info", "arguments": {}},
        },
    ]
    if args.mcp_smoke_query:
        requests.append({
            "jsonrpc": "2.0", "id": 4, "method": "tools/call",
            "params": {
                "name": "ue_kb_query",
                "arguments": {"query": args.mcp_smoke_query, "top_k": 3},
            },
        })
    command = [
        sys.executable, "-m", "ue_knowledge.cli", "serve",
        "--model", config.resolve_model(args.model),
    ]
    if args.db:
        command.extend(["--db", str(config.chroma_dir(args.db))])
    environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    payload = {
        "checked": True,
        "ok": False,
        "protocol_version": None,
        "server_version": None,
        "tools": [],
        "info_ready": False,
        "query_ok": None,
    }
    try:
        result = subprocess.run(
            command,
            input="\n".join(json.dumps(request, ensure_ascii=False) for request in requests) + "\n",
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=environment,
            timeout=30,
        )
    except (OSError, subprocess.SubprocessError) as exc:
        payload["error"] = f"{type(exc).__name__}: {exc}"
        return payload

    if result.returncode != 0:
        payload["error"] = (
            f"MCP server exited with code {result.returncode}: {result.stderr[-500:]}"
        )
        return payload
    try:
        responses = [json.loads(line) for line in result.stdout.splitlines() if line.strip()]
        by_id = {response.get("id"): response for response in responses}
        initialize = by_id[1]["result"]
        tools = by_id[2]["result"]["tools"]
        info = by_id[3]["result"]["structuredContent"]
        tool_names = [tool["name"] for tool in tools]
        expected_tools = [
            "ue_kb_query", "ue_kb_federated_query", "ue_kb_info", "ue_kb_topics", "ue_kb_glossary",
        ]
        payload.update({
            "protocol_version": initialize["protocolVersion"],
            "server_version": initialize["serverInfo"]["version"],
            "tools": tool_names,
            "info_ready": bool(info.get("index_ready")),
            "tools_complete": tool_names == expected_tools,
            "ok": (
                initialize["protocolVersion"] == "2024-11-05"
                and tool_names == expected_tools
            ),
        })
        if args.mcp_smoke_query:
            query_result = by_id[4]["result"]
            hits = query_result.get("structuredContent") or []
            payload["query_ok"] = bool(
                not query_result.get("isError")
                and hits
                and all(key in hits[0] for key in ("source", "heading", "raw_score", "rank"))
            )
            payload["query"] = args.mcp_smoke_query
            payload["ok"] = payload["ok"] and payload["query_ok"]
        return payload
    except (KeyError, TypeError, ValueError, json.JSONDecodeError) as exc:
        payload["error"] = f"invalid MCP response: {exc}"
        return payload


def cmd_doctor(args: argparse.Namespace) -> int:
    package = {
        "version": __version__,
        "module_path": str(Path(ue_knowledge.__file__).resolve()),
        "corpus_path": str(config.source_dir(args.source).resolve()),
    }
    index = _doctor_index(args)
    mcp = _mcp_smoke(args) if args.mcp_smoke else {
        "checked": False,
        "ok": None,
        "protocol_version": None,
        "server_version": None,
        "tools": [],
        "info_ready": False,
        "query_ok": None,
    }
    corpus_status = index.get("corpus") or {}
    ok = bool(
        index.get("ready")
        and index.get("model_matches")
        and corpus_status.get("stale") is False
    )
    if args.mcp_smoke:
        ok = ok and bool(mcp.get("ok") and mcp.get("info_ready"))
        if args.mcp_smoke_query:
            ok = ok and bool(mcp.get("query_ok"))
    payload = {
        "schema_version": 1,
        "ok": ok,
        "package": package,
        "index": index,
        "mcp": mcp,
    }
    if args.json:
        _emit(payload, True)
    else:
        print(f"doctor: {'ok' if ok else 'failed'}")
        print(f"package : {package['version']} ({package['module_path']})")
        print(f"index   : {index.get('ready', False)}")
        if args.mcp_smoke:
            print(f"mcp     : {mcp.get('ok', False)}")
    return 0 if ok else 1


def _download_model_once(model_name: str) -> None:
    from sentence_transformers import SentenceTransformer

    SentenceTransformer(model_name)


def cmd_download_model(args: argparse.Namespace) -> int:
    model_name = config.resolve_model(args.model)
    if config.is_local_model(model_name):
        _emit(
            {"model": model_name, "cached": True} if args.json
            else "[✓] 模型已存在于本地目录，无需下载。",
            args.json,
        )
        return 0
    print(f"[*] 下载模型: {model_name}（首次约 100MB）", file=sys.stderr)
    try:
        _download_model_once(model_name)
    except Exception as first_error:
        print(f"[!] 官方源下载失败: {first_error}", file=sys.stderr)
        if os.environ.get("HF_ENDPOINT") == HF_MIRROR:
            return _fail(first_error, args.json, "MODEL_UNAVAILABLE")
        mirror_environment = {**os.environ, "PYTHONIOENCODING": "utf-8"}
        mirror_environment["HF_ENDPOINT"] = HF_MIRROR
        print(f"[*] 使用镜像重试: {HF_MIRROR}", file=sys.stderr)
        result = subprocess.run(
            [
                sys.executable, "-m", "ue_knowledge.cli", "download-model",
                "--model", model_name, "--json",
            ],
            env=mirror_environment,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if result.stderr:
            print(result.stderr, file=sys.stderr, end="")
        if result.returncode != 0:
            try:
                child_error = json.loads(result.stdout)
                return _fail(RuntimeError(child_error["message"]), args.json, "MODEL_UNAVAILABLE")
            except (json.JSONDecodeError, KeyError):
                return _fail(first_error, args.json, "MODEL_UNAVAILABLE")
    _emit({"model": model_name, "cached": True} if args.json else "[✓] 模型已缓存。", args.json)
    return 0


def cmd_skill(args: argparse.Namespace) -> int:
    """Install the agent skill, register MCP clients, and verify the setup."""
    action = args.skill_command
    try:
        if action == "show":
            manifest = load_manifest()
            payload = {"skill": read_skill(), "manifest": manifest}
            if args.output:
                Path(args.output).write_text(payload["skill"], encoding="utf-8", newline="\n")
                payload["output"] = str(Path(args.output))
            _emit(
                payload if args.json else payload["skill"],
                args.json,
            )
            return 0
        if action == "export":
            destination = Path(args.output)
            destination.mkdir(parents=True, exist_ok=True)
            result = install_skill(
                "generic", directory=str(destination), force=args.force
            )
            _emit(
                result if args.json
                else f"[{'✓' if result['status'] != 'refused' else '!'}] {result['status']}: {result['path']}",
                args.json,
            )
            return 0 if result["status"] != "refused" else 1
        if action == "install":
            result = install_skill(
                args.target,
                scope=args.scope,
                root=Path(args.root) if args.root else None,
                directory=args.dir,
                force=args.force,
            )
            _emit(
                result if args.json
                else f"[{'✓' if result['status'] != 'refused' else '!'}] {result['status']}: {result['path']}",
                args.json,
            )
            return 0 if result["status"] != "refused" else 1
        if action == "config":
            from .skill_install import write_client_config

            result = write_client_config(
                args.client,
                scope=args.scope,
                root=Path(args.root) if args.root else None,
                command=args.command,
                wire=args.write,
                force=args.force,
            )
            if args.json:
                _emit(result, True)
            else:
                lines = [
                    f"client: {result['client']} ({result['scope']})",
                    f"path: {result['path']}",
                    f"status: {result['status']}",
                    "",
                    result["snippet"],
                ]
                _emit("\n".join(lines), False)
            return 0 if result["status"] not in {"conflict", "error"} else 1
        if action == "verify":
            result = verify_skill(
                db=Path(args.db) if args.db else None,
                model=args.model,
                run_mcp=not args.skip_mcp,
                run_agent_call=not args.skip_agent_call,
                query=args.query,
                timeout=args.timeout,
            )
            if args.json:
                _emit(result, True)
            else:
                install = result["install"]
                mcp = result["mcp"]
                call = result["agent_call"]
                lines = [
                    f"install   : {'ok' if install['ok'] else 'FAIL'} "
                    f"(python {install['python']}, package {install['package']})",
                    f"mcp       : {_state_word(mcp)}",
                    f"agent_call: {_state_word(call)}",
                    f"overall   : {'PASS' if result['ok'] else 'FAIL'}",
                ]
                if call.get("source"):
                    lines.append(f"probe     : {call['source']} › {call['heading']}")
                _emit("\n".join(lines), False)
            return 0 if result["ok"] else 1
    except Exception as exc:
        return _fail(exc, getattr(args, "json", False))
    return 2


def _state_word(state: dict) -> str:
    if state.get("skipped"):
        return "skipped"
    if state.get("ok"):
        return "ok"
    return f"FAIL ({state.get('error', 'unknown error')})"


def _cmd_serve(args: argparse.Namespace) -> int:
    from .server import serve_loop

    indexes = parse_index_specs(args.index)
    if not indexes and args.db:
        indexes = {"public": Path(args.db)}
    serve_loop(
        sys.stdin,
        sys.stdout,
        chroma_dir=args.db,
        indexes=indexes,
        model_name=args.model,
        top_k=args.top_k,
        default_profile=args.profile,
        engine_db=args.engine_db,
        miss_log=args.miss_log,
    )
    return 0


def _force_utf8_streams() -> None:
    config.force_utf8_streams()


def main(argv: list[str] | None = None) -> int:
    _force_utf8_streams()
    parser = argparse.ArgumentParser(
        prog="ue-kb",
        description="UE Knowledge Base — offline Unreal Engine knowledge search",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    subcommands = parser.add_subparsers(dest="command", required=True)

    build = subcommands.add_parser("build", help="build or sync the index")
    build.add_argument("--source", help="corpus directory")
    build.add_argument("--db", help="index root")
    build.add_argument("--model", default=None, help=_MODEL_HELP)
    build.add_argument("--force", action="store_true")
    build.add_argument("--append", action="store_true", help="sync additions, edits and deletions")
    build.add_argument("--online", action="store_true")
    build.add_argument("--scope", choices=("public", "project"), default="public")
    build.add_argument("--provenance", help="provenance sidecar JSON")
    build.add_argument("--source-registry", help="project source registry TSV")
    build.add_argument("--evidence-manifest", help="sanitized UE validation evidence JSON")
    build.add_argument("--claim-ledger", help="claim-level audit ledger JSON")
    build.add_argument("--strict-provenance", action="store_true", help="fail until every document is verified")
    build.add_argument("--lexical-only", action="store_true", help="build BM25 + chunks.json only (no embedding model or ChromaDB)")
    build.add_argument("--json", action="store_true")
    build.set_defaults(func=cmd_build)

    search = subcommands.add_parser("query", help="search the index")
    search.add_argument("query")
    search.add_argument("--top-k", type=int, default=5)
    search.add_argument("--db")
    search.add_argument("--model", default=None, help=_MODEL_HELP)
    search.add_argument("--profile", choices=("hybrid", "vector", "lexical"), default="hybrid")
    search.add_argument(
        "--demote-frontmatter", action="store_true",
        help="rank topic-summary chunks (type=frontmatter) below content chunks",
    )
    search.add_argument(
        "--envelope", action="store_true",
        help="return a versioned coverage/provenance envelope (JSON)",
    )
    search.add_argument(
        "--engine-version",
        help="with --envelope: mark each hit verified/unverified for this UE version (e.g. 5.8)",
    )
    search.add_argument("--online", action="store_true")
    search.add_argument("--json", action="store_true")
    search.set_defaults(func=cmd_query)

    audit = subcommands.add_parser(
        "audit-corpus",
        help="audit schema-v2 claims, code artifacts, provenance, and evidence",
    )
    audit.add_argument("--source", help="corpus directory")
    audit.add_argument("--provenance", help="provenance sidecar JSON")
    audit.add_argument("--source-registry", help="project source registry TSV")
    audit.add_argument("--evidence-manifest", help="sanitized UE validation evidence JSON")
    audit.add_argument("--claim-ledger", help="claim-level audit ledger JSON")
    audit.add_argument("--scope", choices=("public", "project"), default="public")
    audit.add_argument("--allow-pending", action="store_true", help="validate shape without release readiness")
    audit.add_argument("--json", action="store_true")
    audit.set_defaults(func=cmd_audit_corpus)

    federated = subcommands.add_parser(
        "federated-query",
        help="query named public/project indexes without mixing score scales",
    )
    federated.add_argument("query")
    federated.add_argument(
        "--index",
        action="append",
        required=True,
        help="named index: public=<PUBLIC_INDEX> or project=<PROJECT_INDEX>",
    )
    federated.add_argument("--top-k", type=int, default=5)
    federated.add_argument("--model", default=None, help=_MODEL_HELP)
    federated.add_argument("--profile", choices=("hybrid", "vector", "lexical"), default="hybrid")
    federated.add_argument("--demote-frontmatter", action="store_true")
    federated.add_argument("--online", action="store_true")
    federated.add_argument("--json", action="store_true")
    federated.set_defaults(func=cmd_federated_query)

    info = subcommands.add_parser("info", help="show manifest and index health")
    info.add_argument("--db")
    info.add_argument("--source")
    info.add_argument("--model", default=None, help=_MODEL_HELP)
    info.add_argument("--json", action="store_true")
    info.set_defaults(func=cmd_info)

    doctor = subcommands.add_parser("doctor", help="diagnose package, index and MCP runtime identity")
    doctor.add_argument("--source", help="corpus directory")
    doctor.add_argument("--db", help="index root")
    doctor.add_argument("--model", default=None, help=_MODEL_HELP)
    doctor.add_argument("--mcp-smoke", action="store_true", help="exercise the local MCP stdio handshake")
    doctor.add_argument("--mcp-smoke-query", help="also verify one MCP query in the smoke check")
    doctor.add_argument("--json", action="store_true")
    doctor.set_defaults(func=cmd_doctor)

    serve = subcommands.add_parser(
        "serve",
        help="MCP stdio server (loads the model once; agents keep it running)",
    )
    serve.add_argument("--db", help="index root (default: user data dir)")
    serve.add_argument("--index", action="append", help="named index for federated MCP: name=path")
    serve.add_argument("--model", default=None, help=_MODEL_HELP)
    serve.add_argument("--top-k", type=int, default=5)
    serve.add_argument("--profile", choices=("hybrid", "vector", "lexical"), default="hybrid")
    serve.add_argument("--engine-db", default=os.environ.get("UE_KB_ENGINE_DB"), help="optional SQLite FTS5 engine API database")
    serve.add_argument("--miss-log", default=os.environ.get("UE_KB_MISS_LOG"), help="optional JSONL path for low/no-coverage query logs")
    serve.set_defaults(func=_cmd_serve)

    download = subcommands.add_parser("download-model", help="cache the embedding model")
    download.add_argument("--model", default=None, help=_MODEL_HELP)
    download.add_argument("--json", action="store_true")
    download.set_defaults(func=cmd_download_model)

    skill = subcommands.add_parser(
        "skill",
        help="install the agent skill, register MCP clients, and verify the setup",
    )
    skill_sub = skill.add_subparsers(dest="skill_command", required=True)

    skill_show = skill_sub.add_parser("show", help="print the bundled SKILL.md")
    skill_show.add_argument("--output", help="also write the markdown to this file")
    skill_show.add_argument("--json", action="store_true")
    skill_show.set_defaults(func=cmd_skill)

    skill_export = skill_sub.add_parser(
        "export", help="write SKILL.md + manifest.json into a directory"
    )
    skill_export.add_argument("--output", required=True, help="destination directory")
    skill_export.add_argument("--force", action="store_true")
    skill_export.add_argument("--json", action="store_true")
    skill_export.set_defaults(func=cmd_skill)

    skill_install = skill_sub.add_parser(
        "install", help="install the skill into an agent skill directory"
    )
    skill_install.add_argument("--target", choices=("claude-code", "codex", "generic"), required=True)
    skill_install.add_argument("--scope", choices=("project", "user"), default="project")
    skill_install.add_argument("--root", help="project root (default: current directory)")
    skill_install.add_argument("--dir", help="explicit destination directory (generic target)")
    skill_install.add_argument("--force", action="store_true")
    skill_install.add_argument("--json", action="store_true")
    skill_install.set_defaults(func=cmd_skill)

    skill_config = skill_sub.add_parser(
        "config", help="show or merge the ue_kb MCP server into a client config"
    )
    skill_config.add_argument("--client", choices=("claude-code", "codex", "cursor"), required=True)
    skill_config.add_argument("--scope", choices=("project", "user"), default="project")
    skill_config.add_argument("--root", help="project root (default: current directory)")
    skill_config.add_argument("--command", default="ue-kb", help="MCP server command (default: ue-kb)")
    skill_config.add_argument(
        "--write", action="store_true", help="actually write; without it the change is only reported"
    )
    skill_config.add_argument("--force", action="store_true", help="replace a differing ue_kb entry")
    skill_config.add_argument("--json", action="store_true")
    skill_config.set_defaults(func=cmd_skill)

    skill_verify = skill_sub.add_parser(
        "verify", help="check install, MCP handshake and one real agent-path query"
    )
    skill_verify.add_argument("--db", help="index root (default: user data dir)")
    skill_verify.add_argument("--model", default=None, help=_MODEL_HELP)
    skill_verify.add_argument("--query", default="Actor component lifecycle BeginPlay order")
    skill_verify.add_argument("--skip-mcp", action="store_true")
    skill_verify.add_argument("--skip-agent-call", action="store_true")
    skill_verify.add_argument("--timeout", type=int, default=180)
    skill_verify.add_argument("--json", action="store_true")
    skill_verify.set_defaults(func=cmd_skill)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
