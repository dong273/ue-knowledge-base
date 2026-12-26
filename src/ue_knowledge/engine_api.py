"""Read-only SQLite FTS5 lookup for engine C++ public headers.

Pure stdlib (sqlite3 + re + pathlib). Opens the database read-only so memory
stays bounded by OS page cache (<10 MB RSS) with millisecond query latency.
"""

from __future__ import annotations

import re
import sqlite3
from pathlib import Path
from typing import Any

_TOKEN_RE = re.compile(r"[A-Za-z0-9_]+")


def _safe_fts_query(query_text: str) -> str:
    tokens = _TOKEN_RE.findall(query_text)
    if not tokens:
        return ""
    # Prefix-match short identifier fragments while keeping terms quoted so
    # punctuation like :: or <T> can never trigger FTS5 syntax errors.
    parts = [f'"{tok}"*' if len(tok) >= 3 else f'"{tok}"' for tok in dict.fromkeys(tokens)]
    return " AND ".join(parts[:8])


def _row_to_hit(row: sqlite3.Row, rank: int, match_type: str) -> dict[str, Any]:
    return {
        "rank": rank,
        "match_type": match_type,
        "symbol": row["symbol"],
        "kind": row["kind"],
        "module": row["module"],
        "include_path": row["include_path"],
        "signature": row["signature"],
        "doc": row["doc"],
        "line": row["line"],
    }


def query_engine_api(
    db_path: Path | str,
    query_text: str,
    *,
    module: str | None = None,
    top_k: int = 8,
) -> dict[str, Any]:
    """Search a prebuilt engine header SQLite FTS5 database read-only."""
    path = Path(db_path)
    if not path.is_file():
        return {
            "schema_version": 1,
            "query": query_text,
            "module_filter": module,
            "count": 0,
            "hits": [],
            "error": f"engine API index not found: {path}",
        }
    limit = max(1, min(int(top_k), 30))
    cleaned = query_text.strip()
    if not cleaned:
        return {
            "schema_version": 1,
            "query": query_text,
            "module_filter": module,
            "count": 0,
            "hits": [],
        }

    uri = f"file:{path.resolve().as_posix()}?mode=ro"
    conn = sqlite3.connect(uri, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        hits: list[dict[str, Any]] = []
        seen: set[tuple[str, str, int]] = set()

        def add_rows(rows: list[sqlite3.Row], match_type: str) -> None:
            for row in rows:
                key = (row["symbol"], row["include_path"], int(row["line"]))
                if key in seen:
                    continue
                seen.add(key)
                hits.append(_row_to_hit(row, len(hits) + 1, match_type))
                if len(hits) >= limit:
                    return

        # 1. Exact symbol match first (highest precision for C++ lookups).
        lookup_sym = cleaned.split()[-1].split("::")[-1].strip()
        if module:
            exact = conn.execute(
                """
                SELECT symbol, kind, module, include_path, signature, doc, line
                FROM symbols
                WHERE symbol = ? COLLATE NOCASE AND module = ? COLLATE NOCASE
                ORDER BY CASE kind WHEN 'class' THEN 0 WHEN 'struct' THEN 1 WHEN 'interface' THEN 2 WHEN 'enum' THEN 3 ELSE 4 END
                LIMIT ?
                """,
                (lookup_sym, module, limit),
            ).fetchall()
        else:
            exact = conn.execute(
                """
                SELECT symbol, kind, module, include_path, signature, doc, line
                FROM symbols
                WHERE symbol = ? COLLATE NOCASE
                ORDER BY CASE kind WHEN 'class' THEN 0 WHEN 'struct' THEN 1 WHEN 'interface' THEN 2 WHEN 'enum' THEN 3 ELSE 4 END
                LIMIT ?
                """,
                (lookup_sym, limit),
            ).fetchall()
        add_rows(exact, "exact_symbol")

        # 2. FTS5 match across symbol/signature/include_path/module/doc.
        if len(hits) < limit:
            fts_expr = _safe_fts_query(cleaned)
            if fts_expr:
                if module:
                    rows = conn.execute(
                        """
                        SELECT s.symbol, s.kind, s.module, s.include_path, s.signature, s.doc, s.line
                        FROM symbols_fts f
                        JOIN symbols s ON s.id = f.rowid
                        WHERE symbols_fts MATCH ? AND s.module = ? COLLATE NOCASE
                        ORDER BY bm25(symbols_fts, 10.0, 4.0, 3.0, 2.0, 1.0)
                        LIMIT ?
                        """,
                        (fts_expr, module, limit * 2),
                    ).fetchall()
                else:
                    rows = conn.execute(
                        """
                        SELECT s.symbol, s.kind, s.module, s.include_path, s.signature, s.doc, s.line
                        FROM symbols_fts f
                        JOIN symbols s ON s.id = f.rowid
                        WHERE symbols_fts MATCH ?
                        ORDER BY bm25(symbols_fts, 10.0, 4.0, 3.0, 2.0, 1.0)
                        LIMIT ?
                        """,
                        (fts_expr, limit * 2),
                    ).fetchall()
                add_rows(rows, "fts5")

        return {
            "schema_version": 1,
            "query": query_text,
            "module_filter": module,
            "count": len(hits),
            "hits": hits,
        }
    finally:
        conn.close()
