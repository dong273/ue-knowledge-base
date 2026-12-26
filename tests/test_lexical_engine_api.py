"""Zero-model lexical retrieval, CJK 2-gram BM25, engine FTS5 API, and miss logging."""

from __future__ import annotations

import io
import json
import sqlite3
import sys
from pathlib import Path

from ue_knowledge.build import build_index
from ue_knowledge.engine_api import query_engine_api
from ue_knowledge.query import query, query_envelope
from ue_knowledge.retrieval import bm25_terms
from ue_knowledge.server import serve_loop


def _make_engine_db(path: Path) -> Path:
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE symbols (
            id INTEGER PRIMARY KEY,
            symbol TEXT NOT NULL,
            kind TEXT NOT NULL,
            module TEXT NOT NULL,
            include_path TEXT NOT NULL,
            signature TEXT NOT NULL,
            doc TEXT NOT NULL,
            line INTEGER NOT NULL
        )
        """
    )
    conn.execute(
        """
        CREATE VIRTUAL TABLE symbols_fts USING fts5(
            symbol, signature, include_path, module, doc,
            content='symbols', content_rowid='id'
        )
        """
    )
    rows = [
        (
            "FPreLoadScreenBase",
            "class",
            "PreLoadScreen",
            "PreLoadScreenBase.h",
            "class PRELOADSCREEN_API FPreLoadScreenBase : public IPreLoadScreen",
            "Base implementation for early startup loading screens.",
            25,
        ),
        (
            "UGameUserSettings",
            "class",
            "Engine",
            "GameFramework/GameUserSettings.h",
            "class ENGINE_API UGameUserSettings : public UObject",
            "Stores user settings for video resolution and scalability.",
            40,
        ),
    ]
    conn.executemany(
        "INSERT INTO symbols(symbol, kind, module, include_path, signature, doc, line) VALUES (?, ?, ?, ?, ?, ?, ?)",
        rows,
    )
    conn.execute("INSERT INTO symbols_fts(symbols_fts) VALUES('rebuild')")
    conn.commit()
    conn.close()
    return path


def test_bm25_terms_cjk_bigrams():
    toks = bm25_terms("白盒重做 Z9 UGameUserSettings")
    assert "白盒" in toks
    assert "盒重" in toks
    assert "重做" in toks
    assert "z9" in toks
    assert "user" in toks


def test_lexical_only_build_and_query_chinese_project(tmp_path: Path):
    src = tmp_path / "src"
    (src / "status").mkdir(parents=True)
    (src / "status" / "progress.md").write_text(
        "# 白盒重做进展\n\n全区白盒重做与返程楼梯镜头修复已经保存冷重开。\n",
        encoding="utf-8",
    )
    (src / "status" / "other.md").write_text(
        "# 美术规范\n\n色温上限和材质基础颜色参数说明。\n",
        encoding="utf-8",
    )
    db = tmp_path / "proj_db"
    summary = build_index(source_dir=src, chroma_dir=db, scope="project", lexical_only=True, force=True)
    assert summary["chunks"] >= 2
    gen_dir = next((db / "generations").iterdir())
    assert (gen_dir / "bm25.json").is_file()
    assert (gen_dir / "chunks.json").is_file()
    assert not (gen_dir / "chroma").exists()

    hits = query("返程楼梯镜头修复", top_k=2, chroma_dir=db, profile="lexical")
    assert hits and hits[0]["source"] == "status/progress.md"

    env = query_envelope("返程楼梯镜头修复", top_k=2, chroma_dir=db, profile="lexical")
    assert env["coverage"]["status"] == "supported"
    assert env["hits"][0]["source"] == "status/progress.md"


def test_query_engine_api_exact_and_safe_fts(tmp_path: Path):
    db = _make_engine_db(tmp_path / "engine.sqlite")
    res = query_engine_api(db, "PreLoadScreen::FPreLoadScreenBase")
    assert res["count"] >= 1
    assert res["hits"][0]["symbol"] == "FPreLoadScreenBase"
    assert res["hits"][0]["module"] == "PreLoadScreen"
    assert res["hits"][0]["include_path"] == "PreLoadScreenBase.h"

    filtered = query_engine_api(db, "TArray<UObject> resolution", module="Engine")
    assert filtered["module_filter"] == "Engine"
    assert all(h["module"] == "Engine" for h in filtered["hits"])

    # Should not throw on punctuation-heavy input.
    safe = query_engine_api(db, "Foo::Bar<Baz> \"quoted\"")
    assert safe["schema_version"] == 1


def test_serve_loop_lexical_never_loads_embedder_and_logs_misses(tmp_path: Path):
    pub_src = tmp_path / "pub_src"
    (pub_src / "ue-ui").mkdir(parents=True)
    (pub_src / "ue-ui" / "SKILL.md").write_text(
        "# PreLoadScreen Setup\n\nRegister FPreLoadScreenBase during PreLoadingScreen phase.\n",
        encoding="utf-8",
    )
    pub_db = tmp_path / "pub_db"
    build_index(source_dir=pub_src, chroma_dir=pub_db, scope="public", lexical_only=True, force=True)

    proj_src = tmp_path / "proj_src"
    proj_src.mkdir()
    (proj_src / "state.md").write_text(
        "# 当前白盒状态\n\n关卡白盒重做正在验证楼梯镜头净空。\n",
        encoding="utf-8",
    )
    proj_db = tmp_path / "proj_db"
    build_index(source_dir=proj_src, chroma_dir=proj_db, scope="project", lexical_only=True, force=True)

    engine_db = _make_engine_db(tmp_path / "engine.sqlite")
    miss_log = tmp_path / "misses.jsonl"

    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        {
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "ue_kb_query", "arguments": {"query": "FPreLoadScreenBase", "envelope": True}},
        },
        {
            "jsonrpc": "2.0",
            "id": 3,
            "method": "tools/call",
            "params": {"name": "ue_kb_query", "arguments": {"query": "我的关卡白盒重做状态", "envelope": True}},
        },
        {
            "jsonrpc": "2.0",
            "id": 4,
            "method": "tools/call",
            "params": {"name": "ue_kb_engine_api", "arguments": {"query": "UGameUserSettings"}},
        },
    ]
    stdin = io.StringIO("\n".join(json.dumps(r, ensure_ascii=False) for r in requests) + "\n")
    stdout = io.StringIO()

    serve_loop(
        stdin,
        stdout,
        chroma_dir=pub_db,
        indexes={"public": pub_db, "proj": proj_db},
        default_profile="lexical",
        engine_db=engine_db,
        miss_log=miss_log,
    )
    responses = [json.loads(line) for line in stdout.getvalue().splitlines() if line.strip()]
    tool_names = {t["name"] for t in responses[0]["result"]["tools"]}
    assert "ue_kb_engine_api" in tool_names

    pub_env = responses[1]["result"]["structuredContent"]
    assert pub_env["hits"] and pub_env["hits"][0]["source"] == "ue-ui/SKILL.md"

    cascade_env = responses[2]["result"]["structuredContent"]
    assert cascade_env["coverage"]["reason"] == "project_private_question"
    assert cascade_env["project_fallback"]["proj"]["hits"][0]["source"] == "state.md"

    api_res = responses[3]["result"]["structuredContent"]
    assert api_res["hits"][0]["symbol"] == "UGameUserSettings"

    assert miss_log.is_file()
    miss_lines = [json.loads(l) for l in miss_log.read_text(encoding="utf-8").splitlines() if l.strip()]
    assert any(m["reason"] == "project_private_question" for m in miss_lines)
