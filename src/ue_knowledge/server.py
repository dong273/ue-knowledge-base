"""``ue-kb serve`` — a minimal MCP (Model Context Protocol) stdio server.

Loads the embedding model ONCE, then answers ``tools/call`` queries in
process. This is the answer to the cold-start cost of per-query CLI
spawning (measured ~12s cold vs ~0.07s warm in the quality gate): an agent
that keeps the server running pays the model load once per session instead
of once per query.

Protocol: JSON-RPC 2.0 over stdin/stdout, newline-delimited JSON messages
(MCP stdio transport). Implements the tools + resources subsets with zero
new dependencies.

Tools:
  ue_kb_query     — hybrid semantic search (top hits with raw_score/rank)
  ue_kb_info      — index status: generation, chunk count, model, schema
  ue_kb_topics    — the 33 topic identifiers (canonical + aliases)
  ue_kb_glossary  — terminology expansion table (topic -> canonical/aliases/identifiers)

Resources:
  ue-kb://topic/<id> — one resource per topic (SKILL.md content via resources/read)

Usage:
    ue-kb serve [--db <dir>] [--model <name>] [--top-k N]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path

import ue_knowledge
from . import __version__, config
from .engine_api import query_engine_api
from .federation import federated_query
from .query import query, query_envelope
from .retrieval import glossary

PROTOCOL_VERSION = "2024-11-05"
TOOL_NAME = "ue_kb_query"
FEDERATED_TOOL_NAME = "ue_kb_federated_query"
ENGINE_API_TOOL_NAME = "ue_kb_engine_api"
TOOL_DESCRIPTION = (
    "Hybrid semantic search over the local Unreal Engine knowledge base "
    "(BGE + BM25 RRF fusion). Call ue_kb_info for current corpus inventory. "
    "Returns top hits with "
    "source / heading / text / raw_score / rank. Use raw_score for "
    "confidence: >=0.025 strong, 0.015-0.025 moderate, <0.012 weak; all "
    "hits below 0.012 means the KB has no coverage."
)

INFO_TOOL_NAME = "ue_kb_info"
INFO_TOOL_DESCRIPTION = (
    "Index status and runtime identity: generation id, schema version, corpus "
    "source/hash/document/chunk counts, stale state, embedding model, module "
    "path, package version and topic count. Use before querying to learn "
    "whether an index exists and matches the configured model."
)

TOPICS_TOOL_NAME = "ue_kb_topics"
TOPICS_TOOL_DESCRIPTION = (
    "List the topic identifiers of the knowledge base with their canonical "
    "names and aliases. Useful to scope a query or to learn the vocabulary "
    "the KB covers."
)

GLOSSARY_TOOL_NAME = "ue_kb_glossary"
GLOSSARY_TOOL_DESCRIPTION = (
    "The terminology expansion table: for each topic the canonical name, "
    "Chinese aliases and code identifiers. Optionally filter by topic."
)
FEDERATED_TOOL_DESCRIPTION = (
    "Query physically isolated named indexes and return public/project groups. "
    "Scores are only comparable within each group."
)
ENGINE_API_TOOL_DESCRIPTION = (
    "Read-only SQLite FTS5 lookup over engine C++ public headers. Returns exact "
    "symbol, kind, module (Build.cs), #include path, signature, doc comment, and line."
)


def _topics() -> list[dict]:
    return [
        {
            "topic": entry["topic"],
            "canonical": entry.get("canonical", ""),
            "aliases": entry.get("aliases", []),
        }
        for entry in glossary()
    ]


RESOURCE_URI_PREFIX = "ue-kb://topic/"


def _read_resource(uri) -> dict | None:
    """MCP resources/read result for a ``ue-kb://topic/<id>`` URI, or None."""
    if not isinstance(uri, str) or not uri.startswith(RESOURCE_URI_PREFIX):
        return None
    topic = uri[len(RESOURCE_URI_PREFIX):]
    if not topic or "/" in topic or "\\" in topic:
        return None
    if topic not in {entry["topic"] for entry in glossary()}:
        return None
    path = config.DEFAULT_SOURCE_DIR / topic / "SKILL.md"
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    return {"contents": [{"uri": uri, "mimeType": "text/markdown", "text": text}]}


def _tool_definitions(top_k_default: int, default_profile: str = "hybrid", has_engine_db: bool = False) -> list[dict]:
    tools = [
        {
            "name": TOOL_NAME,
            "description": TOOL_DESCRIPTION,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "The UE development question (English API terms work best).",
                    },
                    "top_k": {
                        "type": "integer",
                        "minimum": 1,
                        "maximum": 20,
                        "default": top_k_default,
                    },
                    "profile": {
                        "type": "string",
                        "enum": ["hybrid", "vector", "lexical"],
                        "default": default_profile,
                    },
                    "envelope": {
                        "type": "boolean",
                        "default": False,
                        "description": "Return coverage and provenance metadata with the hits.",
                    },
                    "engine_version": {
                        "type": "string",
                        "description": (
                            "With envelope=true: engine version the caller is "
                            "developing against (e.g. '5.8'). Each hit is marked "
                            "verified/unverified_for_requested for that version."
                        ),
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": FEDERATED_TOOL_NAME,
            "description": FEDERATED_TOOL_DESCRIPTION,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "query": {"type": "string"},
                    "top_k": {"type": "integer", "minimum": 1, "maximum": 20, "default": top_k_default},
                    "profile": {"type": "string", "enum": ["hybrid", "vector", "lexical"], "default": default_profile},
                    "indexes": {
                        "type": "object",
                        "description": "Optional name-to-path overrides; normally configured on the server.",
                        "additionalProperties": {"type": "string"},
                    },
                },
                "required": ["query"],
            },
        },
        {
            "name": INFO_TOOL_NAME,
            "description": INFO_TOOL_DESCRIPTION,
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": TOPICS_TOOL_NAME,
            "description": TOPICS_TOOL_DESCRIPTION,
            "inputSchema": {"type": "object", "properties": {}},
        },
        {
            "name": GLOSSARY_TOOL_NAME,
            "description": GLOSSARY_TOOL_DESCRIPTION,
            "inputSchema": {
                "type": "object",
                "properties": {
                    "topic": {
                        "type": "string",
                        "description": "Optional topic id filter, e.g. ue-gameplay-abilities.",
                    },
                },
            },
        },
    ]
    if has_engine_db:
        tools.append(
            {
                "name": ENGINE_API_TOOL_NAME,
                "description": ENGINE_API_TOOL_DESCRIPTION,
                "inputSchema": {
                    "type": "object",
                    "properties": {
                        "query": {"type": "string", "description": "C++ symbol name or API keyword."},
                        "module": {"type": "string", "description": "Optional UE module filter, e.g. Engine."},
                        "top_k": {"type": "integer", "minimum": 1, "maximum": 30, "default": 8},
                    },
                    "required": ["query"],
                },
            }
        )
    return tools


def _log_miss(miss_log: Path | None, tool: str, query_text: str, scope: str, coverage: dict) -> None:
    if miss_log is None or coverage.get("status") not in {"none", "weak"}:
        return
    try:
        miss_log.parent.mkdir(parents=True, exist_ok=True)
        record = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "tool": tool,
            "query": query_text,
            "scope": scope,
            "status": coverage.get("status"),
            "reason": coverage.get("reason"),
            "oov_terms": (coverage.get("grounding") or {}).get("ascii_oov_terms", []),
            "max_raw_score": coverage.get("max_raw_score"),
        }
        with miss_log.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError:
        pass


def _rpc_response(request_id, result=None, error=None) -> str:
    payload: dict = {"jsonrpc": "2.0", "id": request_id}
    if error is not None:
        payload["error"] = error
    else:
        payload["result"] = result
    return json.dumps(payload, ensure_ascii=False)


def _index_info(chroma_dir, model_name) -> dict:
    """Lightweight index status without loading chroma (reads bm25.json)."""
    from .index_store import corpus_fingerprint, load_current, read_manifest

    root = Path(chroma_dir) if chroma_dir else config.chroma_dir()
    module_path = str(Path(ue_knowledge.__file__).resolve())
    package = {
        "module_path": module_path,
        "model_name": model_name,
        "package_version": __version__,
        "topic_count": len(_topics()),
        "chroma_dir": str(root),
    }
    try:
        generation = load_current(root)
        manifest = read_manifest(generation)
        bm25 = generation / "bm25.json"
        chunk_count = 0
        if bm25.is_file():
            chunk_count = len(json.loads(bm25.read_text(encoding="utf-8"))["documents"])
        corpus = manifest.get("corpus", {})
        source = Path(corpus["source"]) if corpus.get("source") else None
        stale = None
        if source is not None and source.is_dir() and corpus.get("sha256"):
            extra_files = [
                path for path in (
                    manifest.get("provenance", {}).get("path"),
                    manifest.get("source_registry"),
                ) if path
            ]
            fingerprint, _ = corpus_fingerprint(
                source,
                extra_files=[Path(path) for path in extra_files],
            )
            stale = fingerprint != corpus["sha256"]
        embedding = manifest.get("embedding", {})
        return {
            "index_ready": True,
            "scope": manifest.get("scope", "public"),
            "provenance": manifest.get("provenance", {}),
            "generation": manifest.get("generation") or generation.name,
            "schema_version": manifest.get("schema_version"),
            "chunk_count": chunk_count,
            "embedding": embedding,
            "model_matches": embedding.get("model") == model_name,
            "corpus": {
                "source": corpus.get("source"),
                "sha256": corpus.get("sha256"),
                "documents": corpus.get("documents"),
                "chunks": corpus.get("chunks", chunk_count),
                "stale": stale,
            },
            **package,
            "chroma_dir": str(generation),
        }
    except Exception as exc:
        return {
            "index_ready": False,
            "scope": "unknown",
            "provenance": {},
            "error": f"{type(exc).__name__}: {exc}",
            "model_matches": False,
            "corpus": {
                "source": None,
                "sha256": None,
                "documents": None,
                "chunks": None,
                "stale": None,
            },
            **package,
        }


def _call_tool(
    params: dict,
    chroma_dir,
    indexes,
    model_name,
    embedder,
    top_k_default,
    search,
    embedder_loader=None,
    default_profile: str = "hybrid",
    engine_db: Path | None = None,
    miss_log: Path | None = None,
) -> dict:
    name = (params or {}).get("name")
    arguments = (params or {}).get("arguments") or {}
    if name == INFO_TOOL_NAME:
        info = _index_info(chroma_dir, model_name)
        return {
            "content": [{"type": "text", "text": json.dumps(info, ensure_ascii=False)}],
            "structuredContent": info,
            "isError": False,
        }
    if name == TOPICS_TOOL_NAME:
        topics = _topics()
        return {
            "content": [{"type": "text", "text": json.dumps(topics, ensure_ascii=False)}],
            "structuredContent": topics,
            "isError": False,
        }
    if name == GLOSSARY_TOOL_NAME:
        topic_filter = arguments.get("topic")
        entries = [
            {"topic": e["topic"], "canonical": e.get("canonical", ""),
             "aliases": e.get("aliases", []), "identifiers": e.get("identifiers", [])}
            for e in glossary()
            if not topic_filter or e["topic"] == topic_filter
        ]
        if topic_filter and not entries:
            return {
                "content": [{"type": "text", "text": f"unknown topic: {topic_filter}"}],
                "isError": True,
            }
        return {
            "content": [{"type": "text", "text": json.dumps(entries, ensure_ascii=False)}],
            "structuredContent": entries,
            "isError": False,
        }
    if name == ENGINE_API_TOOL_NAME:
        query_text = arguments.get("query")
        if not query_text or not isinstance(query_text, str):
            return {
                "content": [{"type": "text", "text": "missing string argument: query"}],
                "isError": True,
            }
        if engine_db is None:
            return {
                "content": [{"type": "text", "text": "engine API database not configured (pass --engine-db)"}],
                "isError": True,
            }
        result = query_engine_api(
            engine_db,
            query_text,
            module=arguments.get("module"),
            top_k=int(arguments.get("top_k", 8)),
        )
        return {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            "structuredContent": result,
            "isError": False,
        }
    if name == FEDERATED_TOOL_NAME:
        query_text = arguments.get("query")
        if not query_text or not isinstance(query_text, str):
            return {
                "content": [{"type": "text", "text": "missing string argument: query"}],
                "isError": True,
            }
        configured = indexes or ({"public": Path(chroma_dir)} if chroma_dir else {})
        requested = arguments.get("indexes")
        if requested is not None:
            if not isinstance(requested, dict) or not all(
                isinstance(key, str) and isinstance(value, str)
                for key, value in requested.items()
            ):
                return {
                    "content": [{"type": "text", "text": "indexes must be a name-to-path object"}],
                    "isError": True,
                }
            configured = {key: Path(value) for key, value in requested.items()}
        profile = arguments.get("profile") or default_profile
        try:
            query_embedder = (
                None
                if profile == "lexical"
                else (
                    embedder
                    if embedder is not None
                    else (embedder_loader() if embedder_loader is not None else None)
                )
            )
            result = federated_query(
                query_text,
                configured,
                top_k=int(arguments.get("top_k", top_k_default)),
                model_name=model_name,
                embedder=query_embedder,
                profile=profile,
            )
            for grp_name, grp in result.get("groups", {}).items():
                _log_miss(miss_log, FEDERATED_TOOL_NAME, query_text, grp_name, grp.get("coverage") or {})
        except Exception as exc:
            return {
                "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
                "isError": True,
            }
        return {
            "content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}],
            "structuredContent": result,
            "isError": False,
        }
    if name != TOOL_NAME:
        return {
            "content": [{"type": "text", "text": f"unknown tool: {name}"}],
            "isError": True,
        }
    query_text = arguments.get("query")
    if not query_text or not isinstance(query_text, str):
        return {
            "content": [{"type": "text", "text": "missing string argument: query"}],
            "isError": True,
        }
    top_k = arguments.get("top_k", top_k_default)
    profile = arguments.get("profile") or default_profile
    envelope = bool(arguments.get("envelope", False))
    engine_version = arguments.get("engine_version")
    if engine_version is not None and not isinstance(engine_version, str):
        return {
            "content": [{"type": "text", "text": "engine_version must be a string like '5.8'"}],
            "isError": True,
        }
    try:
        query_embedder = (
            None
            if profile == "lexical"
            else (
                embedder
                if embedder is not None
                else (embedder_loader() if envelope and embedder_loader is not None else None)
            )
        )
        results = (
            query_envelope(
                query_text,
                top_k=int(top_k),
                chroma_dir=Path(chroma_dir) if chroma_dir else None,
                model_name=model_name,
                embedder=query_embedder,
                profile=profile,
                engine_version=engine_version,
            )
            if envelope
            else search(query_text, int(top_k), profile)
        )
        if envelope and isinstance(results, dict):
            cov = results.get("coverage") or {}
            _log_miss(miss_log, TOOL_NAME, query_text, results.get("scope", "public"), cov)
            project_indexes = {k: v for k, v in (indexes or {}).items() if k != "public"}
            if (
                project_indexes
                and cov.get("status") == "none"
                and cov.get("reason") in {"project_private_question", "out_of_corpus_terms"}
            ):
                fallback = federated_query(
                    query_text,
                    project_indexes,
                    top_k=int(top_k),
                    model_name=model_name,
                    embedder=query_embedder,
                    profile=profile,
                )
                results["project_fallback"] = fallback.get("groups", {})
    except Exception as exc:  # surfaced to the agent as a tool error
        return {
            "content": [{"type": "text", "text": f"{type(exc).__name__}: {exc}"}],
            "isError": True,
        }
    return {
        "content": [{"type": "text", "text": json.dumps(results, ensure_ascii=False)}],
        "structuredContent": results,
        "isError": False,
    }


def serve_loop(
    stdin,
    stdout,
    chroma_dir=None,
    model_name: str | None = None,
    embedder=None,
    top_k: int = 5,
    indexes=None,
    default_profile: str = "hybrid",
    engine_db=None,
    miss_log=None,
) -> None:
    """Run the MCP stdio loop until EOF. Testable with fake streams."""
    selected = config.resolve_model(model_name)
    configured_indexes = {name: Path(path) for name, path in (indexes or {}).items()}
    effective_chroma = chroma_dir if chroma_dir is not None else configured_indexes.get("public")
    engine_db_path = Path(engine_db) if engine_db else None
    miss_log_path = Path(miss_log) if miss_log else None

    # Lazy model load: the ~100MB embedding model takes ~12-14s to load,
    # which risks exceeding MCP client startup timeouts if paid during the
    # initialize handshake. Defer it to the first tools/call that actually
    # needs vectors — lexical profile never loads the model at all.
    loaded_embedder = embedder

    def ensure_embedder():
        nonlocal loaded_embedder
        if loaded_embedder is None:
            loaded_embedder = config.load_model(selected, offline=True)
        return loaded_embedder

    @lru_cache(maxsize=64)
    def search(query_text: str, count: int, profile: str) -> list[dict]:
        # Embedder/chroma_dir/model are fixed for the process lifetime, so
        # caching on the (query, top_k, profile) tuple is safe.
        return query(
            query_text,
            top_k=count,
            chroma_dir=Path(effective_chroma) if effective_chroma else None,
            model_name=selected,
            offline=True,
            embedder=None if profile == "lexical" else ensure_embedder(),
            profile=profile,
        )

    tools = _tool_definitions(
        top_k,
        default_profile=default_profile,
        has_engine_db=engine_db_path is not None,
    )
    resources = [
        {"uri": f"ue-kb://topic/{entry['topic']}", "name": entry["topic"],
         "mimeType": "text/markdown", "description": entry.get("canonical", "")}
        for entry in _topics()
    ]
    for raw in stdin:
        line = raw.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except json.JSONDecodeError:
            stdout.write(_rpc_response(None, error={"code": -32700, "message": "parse error"}) + "\n")
            stdout.flush()
            continue
        if not isinstance(message, dict) or "id" not in message:
            continue  # notification — no response
        request_id = message["id"]
        method = message.get("method")
        params = message.get("params") or {}
        if method == "initialize":
            result = {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {"tools": {}, "resources": {}},
                "serverInfo": {"name": "ue-knowledge-base", "version": __version__},
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools}
        elif method == "tools/call":
            result = _call_tool(
                params,
                effective_chroma,
                configured_indexes,
                selected,
                embedder,
                top_k,
                search,
                ensure_embedder,
                default_profile=default_profile,
                engine_db=engine_db_path,
                miss_log=miss_log_path,
            )
        elif method == "resources/list":
            result = {"resources": resources}
        elif method == "resources/read":
            read = _read_resource(params.get("uri"))
            if read is None:
                stdout.write(
                    _rpc_response(
                        request_id,
                        error={"code": -32602, "message": f"unknown resource: {params.get('uri')}"},
                    )
                    + "\n"
                )
                stdout.flush()
                continue
            result = read
        else:
            stdout.write(
                _rpc_response(request_id, error={"code": -32601, "message": f"method not found: {method}"}) + "\n"
            )
            stdout.flush()
            continue
        stdout.write(_rpc_response(request_id, result=result) + "\n")
        stdout.flush()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        prog="ue-kb serve",
        description="MCP stdio server: load the model once, answer queries in process.",
    )
    parser.add_argument("--db", help="index root (default: user data dir)")
    parser.add_argument("--index", action="append", help="named index for federation: name=path")
    parser.add_argument("--model", default=config.MODEL_NAME)
    parser.add_argument("--top-k", type=int, default=5)
    parser.add_argument("--profile", choices=("hybrid", "vector", "lexical"), default="hybrid")
    parser.add_argument("--engine-db", default=os.environ.get("UE_KB_ENGINE_DB"), help="optional SQLite FTS5 engine API database")
    parser.add_argument("--miss-log", default=os.environ.get("UE_KB_MISS_LOG"), help="optional JSONL path for low/no-coverage query logs")
    args = parser.parse_args(argv)
    config.force_utf8_streams()
    try:
        from .federation import parse_index_specs

        serve_loop(
            sys.stdin,
            sys.stdout,
            chroma_dir=args.db,
            model_name=args.model,
            top_k=args.top_k,
            indexes=parse_index_specs(args.index),
            default_profile=args.profile,
            engine_db=args.engine_db,
            miss_log=args.miss_log,
        )
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
