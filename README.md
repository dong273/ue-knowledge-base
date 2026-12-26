# UE Knowledge Base

[![PyPI version](https://img.shields.io/pypi/v/ue-knowledge-base.svg)](https://pypi.org/project/ue-knowledge-base/)
[![CI](https://github.com/dong273/ue-knowledge-base/actions/workflows/ci.yml/badge.svg)](https://github.com/dong273/ue-knowledge-base/actions)
[![License: MIT](https://img.shields.io/badge/license-MIT-blue.svg)](LICENSE)

**English** · [简体中文](README.zh-CN.md)

> Offline UE knowledge for developers and AI agents.

- **Offline & private** — download the model, build an index, then search on a local CPU.
- **Version & evidence aware** — inspect sources and verification metadata before applying UE API advice.
- **Agent ready** — use the CLI, JSON output, or a resident MCP server.

## Quick start

**Latest from GitHub `main` (recommended — 130 docs, zero-model lexical mode, CJK 2-gram BM25, `ue_kb_engine_api`):**

```bash
# Always install or refresh from the latest main commit
pip install --upgrade --force-reinstall "git+https://github.com/dong273/ue-knowledge-base.git"

# Or clone and update in place
git clone --depth 1 https://github.com/dong273/ue-knowledge-base.git && cd ue-knowledge-base && pip install -e .
git pull --ff-only origin main && ue-kb build --force   # add --lexical-only for zero-model mode
```

> Note: `pip install ue-knowledge-base` installs PyPI `v0.7.0` (the earlier 90-doc release) until the next PyPI publish.

**Standard hybrid mode (BGE + BM25 + ChromaDB):**

```bash
ue-kb download-model            # one-time ~100MB model (auto-falls back to hf-mirror)
ue-kb build                     # build the index (~1 min, fully offline from here)
ue-kb query "GAS ability cooldown"
ue-kb query "Niagara particle collision" --json   # JSON output for agents
ue-kb query "GAS cooldown" --profile vector       # 0.4-compatible vector fallback
ue-kb query "GAS ability cooldown" --envelope --engine-version 5.8 \
  --json                                          # coverage + per-hit engine-version verdicts
UE_KB_MODEL=~/.cache/huggingface/hub/models--BAAI--bge-small-en-v1.5/snapshots/<rev> \
  ue-kb query "GAS cooldown"   # local model, no Hub lookups
```

**Low-RAM zero-model mode (BM25 + CJK 2-gram, no model download, ~54 MB private RAM):**

```bash
ue-kb build --lexical-only      # builds bm25.json + chunks.json only (skips torch/chromadb)
ue-kb query "GAS ability cooldown" --profile lexical --json
ue-kb serve --profile lexical --engine-db <engine_api.sqlite>   # optional local UE header FTS5
```

**Agent setup & self-check:**

```bash
ue-kb skill verify --json       # 3-state self check: install / MCP handshake / real query
ue-kb skill config --client codex --write   # merge the MCP server into .codex/config.toml
ue-kb skill install --target claude-code    # drop SKILL.md into .claude/skills/
```

## Query examples with evidence

These examples come from the committed [retrieval validation record](validation/artifacts/coverage-wave07.json), not a new run in this documentation update.

| Query | Recorded first source | Coverage |
| --- | --- | --- |
| `Automation 测试怎样验证断言` | `ue-testing-debugging/SKILL.md` | `supported` |
| `运行时创建组件为什么要 RegisterComponent 和 AddInstanceComponent` | `ue-actor-component-architecture/SKILL.md` | `supported` |
| `白盒关卡首次游玩引导可发现性如何自动验证` | None | `none` |

Run `ue-kb query "Automation 测试怎样验证断言" --envelope --json` to inspect your local results. Coverage describes corpus support; it does not replace project testing or human acceptance.

## Architecture

```mermaid
flowchart LR
    P[Public UE corpus] --> PB[Chunk and embed]
    J[Private project corpus] --> JB[Chunk and embed]
    PB --> PI[(Public index)]
    JB --> JI[(Project index)]
    Q[CLI / MCP query] --> PH[BGE + BM25 + RRF]
    Q --> JH[BGE + BM25 + RRF]
    PI --> PH
    JI --> JH
    PH --> PG[Public coverage and hits]
    JH --> JG[Project coverage and hits]
    PG --> F[Federated response: separate groups]
    JG --> F
```

Public and private project corpora are built and stored separately; a project index is optional. Federation preserves per-index coverage and result groups without comparing scores across indexes. See the [implementation](src/ue_knowledge/federation.py) and [CLI reference](#cli-reference).

**PyPI release: [v0.7.0](https://pypi.org/project/ue-knowledge-base/0.7.0/) (90 docs) · GitHub `main`: 130 docs / 33 topics, zero-model lexical mode, CJK 2-gram BM25, optional SQLite FTS5 `ue_kb_engine_api`.** Recorded audit and release gates are documented in the [release checklist](docs/releasing.md).

## Why this exists

| Problem | Status quo | This project |
|---|---|---|
| **UE knowledge is scattered** | Answers live in forums, blogs, videos and English docs; one question = a dozen sources | 33 topics, **130 structured original documents**, one search away |
| **LLMs hallucinate UE APIs** | Generic models blur the UE 5.7 vs 5.8 differences and hand you "looks right" code | Documents are distilled from **real project work**; each section and code artifact is labeled, and high-risk UE 5.7 API/runtime claims link to source, compile, or Automation evidence |
| **Cloud RAG costs money & leaks code** | Every query ships your game code to an API and bills you per token | **100% local, zero API cost** — code never leaves your machine |
| **Docs lose fidelity in translation** | Translated or re-summarized docs blur UE terminology and drift from actual engine behavior | **Original English corpus** — written in the engine's own language, nothing lost in translation; bilingual topics keep Chinese queries working |

Covers: Gameplay Ability System, character movement, animation, AI navigation,
networking/replication, UMG/Slate, Niagara, Mass Entity, State Trees, PCG,
materials/rendering, module build system, editor tools, editor Python automation, engine 5.8 migration
(verified against Epic's 5.8 release notes), and more
(full 33-topic list ships inside the package — see `ue_knowledge/knowledge/`).

## Highlights

- 130 original documents across 33 topics (128 English, 2 bilingual; Chinese
  query support spans all 33 topics via `glossary.json` + `zh_dict.json`),
  split into Markdown-aware chunks of at most 384 embedding tokens; the release
  verifier generates and checks the exact chunk count instead of keeping a stale
  number in this README
- Chinese terminology expansion + spoken-Chinese phrase dictionary
  (`zh_dict.json`, 139 phrases grounded in the corpus vocabulary) + CJK alias
  grounding + vector/BM25 RRF fusion. The held-out gate (**66 queries**, 2 per
  topic) reached **100% Chinese / 100% English Recall@3** and **81.8% passage
  Recall@3**; an independent set of **31 natural spoken-Chinese queries** (no
  glossary-alias wording) scores **90.3% Recall@3** against the 25.8%
  vector-only baseline; coverage & abstention regression passes **114/114
  (0% unsupported false positives)**. The same harness reports the tuning split
  so alias-shaped queries cannot inflate the numbers (see
  `scripts/evaluate_retrieval.py` and `scripts/evaluate_coverage.py`)
- Low-RAM zero-model mode (`--profile lexical` + `ue-kb build --lexical-only`):
  pure BM25 with ASCII + CJK 2-gram tokenization over `bm25.json` /
  `chunks.json`, never importing `torch` or `chromadb` (~54 MB private RAM vs
  ~2 GB with the embedding stack)
- Optional read-only SQLite FTS5 engine-header lookup (`ue_kb_engine_api` via
  `--engine-db`), query miss logging (`--miss-log`), and automatic
  `project_fallback` cascade to separate project indexes on project-private
  questions
- No API key, no tokens, no server — `pip install` and go
- Embedding + retrieval happen locally; code never leaves your machine
- Every command supports `--json`; patterns for Hermes / Claude Code /
  OpenCode / any custom pipeline; `ue-kb serve` is an MCP server that keeps
  the model loaded for fast agent query loops
- China-friendly: GitHub mirror clone + Tsinghua PyPI + automatic
  hf-mirror fallback — no proxy needed
- ~100MB model, laptop CPU, no GPU; index build ~1 min; on the release machine
  cold CLI query ~7s (model load), warm in-process query <0.1s

## Install in mainland China (zero proxy)

```bash
# 1. Get the code (GitHub mirrors, pick either)
git clone --depth 1 https://gh-proxy.com/https://github.com/dong273/ue-knowledge-base.git
#   git clone --depth 1 https://ghfast.top/https://github.com/dong273/ue-knowledge-base.git

# 2. Install dependencies (Tsinghua PyPI mirror)
pip install -e . -i https://pypi.tuna.tsinghua.edu.cn/simple

# 3. Build the index (pick ONE mode)
#   Option A — low-RAM zero-model mode (skips model download, ~54 MB RAM)
ue-kb build --lexical-only
ue-kb query "GAS ability cooldown" --profile lexical

#   Option B — standard hybrid mode (auto hf-mirror fallback)
ue-kb download-model
ue-kb build
ue-kb query "GAS ability cooldown"

# Later updates from main:
git pull --ff-only origin main && ue-kb build --force   # or --lexical-only
```

## CLI reference

| Command | Description | Example |
| --- | --- | --- |
| `ue-kb build` | Chunk + embed a named public or project corpus into ChromaDB | `ue-kb build --scope public --force` |
| `ue-kb build --lexical-only` | Build `bm25.json` + `chunks.json` only (zero model download, no ChromaDB/PyTorch) | `ue-kb build --lexical-only --force` |
| `ue-kb build --append` | Snapshot sync: add new chunks, replace edits and remove stale chunks; never append project content to a public snapshot | `ue-kb build --scope project --append` |
| `ue-kb query "..."` | Hybrid search by default; top-k hits with source + heading | `ue-kb query "角色移动 速度衰减" --top-k 5` |
| `ue-kb query --profile lexical` | Zero-model BM25 + CJK 2-gram search (low-RAM mode) | `ue-kb query "PreLoadScreen" --profile lexical` |
| `ue-kb query --profile vector` | Fall back to 0.4-style vector-only ranking | `ue-kb query "GAS" --profile vector` |
| `ue-kb query --demote-frontmatter` | List content chunks before topic-summary chunks; fusion scores unchanged | `ue-kb query "GAS" --demote-frontmatter` |
| `ue-kb query --envelope` | Add `coverage` and evidence metadata; `none` answers abstain instead of returning misleading hits | `ue-kb query "project H1" --envelope --json` |
| `ue-kb audit-corpus` | Audit schema-v2 claims, code artifacts, evidence and verification metadata | `ue-kb audit-corpus --scope public --json` |
| `ue-kb federated-query` | Query public/project indexes in separate score groups | `ue-kb federated-query "question" --index public=<PUBLIC_INDEX> --index project=<PROJECT_INDEX> --json` |
| `ue-kb info` | Manifest, generation, staleness and model-match status | `ue-kb info --json` |
| `ue-kb doctor` | Read-only package, index and MCP runtime diagnostics | `ue-kb doctor --json --mcp-smoke` |
| `ue-kb download-model` | One-time embedding model download | `ue-kb download-model` |
| `ue-kb serve` | MCP stdio server: load once per session (`--profile lexical --engine-db <sqlite> --miss-log <jsonl>` for low-RAM mode + engine header FTS5 + miss logging) | `ue-kb serve --profile lexical` |
| `ue-kb serve` tools | MCP tools: `ue_kb_query`, `ue_kb_federated_query`, `ue_kb_info`, `ue_kb_topics`, `ue_kb_glossary`, plus optional `ue_kb_engine_api` (with `--engine-db`) and `resources/list` / `resources/read` | via any MCP client |
| `--json` | Machine-readable output (agents) | `ue-kb query "..." --json` |
| `--db <dir>` | Custom chroma dir (default: user data dir, see FAQ) | `ue-kb build --db C:/uekb/.chroma_db` |
| `--source <dir>` | Custom corpus dir (bundled public corpus by default) | `ue-kb build --source my-docs/` |
| `--source-registry <path>` | Map project documents to approved source IDs; use with project scope | `ue-kb build --scope project --source-registry Source-Registry.tsv` |
| `--model <name>` | Custom sentence-transformers model | `ue-kb query "..." --model BAAI/bge-large-zh-v1.5` |
| `--force` | Rebuild even if an index exists | `ue-kb build --force` |
| `--online` | Allow model download if missing (default: offline) | `ue-kb build --online` |

## Python API

```python
from ue_knowledge.query import query

for hit in query("GAS cooldown", top_k=5):
    print(hit["source"], hit["heading"], hit["score"])   # source, heading, similarity
```

## Agent integration

`ue-kb` is built for AI agents: fully offline, zero cost per query, `--json`
on every command. Integration examples in
[docs/agent-integration.md](docs/agent-integration.md):

- **Hermes Agent** skill wrapper (expose the search as an agent tool)
- **Claude Code** slash command
- **OpenCode** command
- **MCP server** (`ue-kb serve`) — the model loads once per session, so
  query loops skip repeated model loads; the release-machine first query is
  ~6.6s and hot queries stay below 0.1s
- Plain **Python snippet** for any custom pipeline

Release and candidate-package gates are documented in
[docs/releasing.md](docs/releasing.md); v0.7.0 has passed the strict
90-document audit and UE 5.7 evidence manifest gate and is published on PyPI.
The 2026-10 corpus refresh (99 documents) plus the UE 5.8 migration topic (6) and the project-derived automation/UE 5.7.4 reference pages (25, pending review) reach 130 documents and pass the same contracts on main
and ships in the next release.

## Extending the corpus

The bundled corpus is part of the installed package, but you can extend it
without touching the package:

1. Add or edit markdown files under any local directory (headings inside code
   fences are ignored by the token-aware chunker);
2. `ue-kb build --append --source my-docs/` — synchronizes additions, edits,
   and deletions through a new atomic index generation;
3. Or index any local `.md` directory: `ue-kb build --source my-docs/`.

> Source contributors: the shipped corpus lives at
> `src/ue_knowledge/knowledge/` and is regenerated by
> `scripts/publish_from_hermes.py` (see `docs/sync-guide.md`) — never edit
> it by hand.

For indexing **Unreal Engine C++ header comments** or **Epic official docs**,
see `scripts/index_engine_source.py` and `scripts/crawl_epic_docs.py`
(they expect local engine/UE paths — extracted index data is generated
locally and **not redistributed**, out of respect for Epic's copyright).

## Roadmap

- **v0.5.0 (released)** — publish-ready: corpus shipped in the wheel, atomic
  index generations + build lock, Windows CI, `raw_score`/`rank` semantics,
  MCP `ue-kb serve`, privacy gates, release checklist
- **v0.6.2** — runtime doctor diagnostics, MCP identity checks and retrieval quality
  (`zh_dict.json`, historical natural-Chinese Recall@3 25.8% → 90.3%), MCP tool set
  (`ue_kb_info` / `ue_kb_topics` / `ue_kb_glossary` + `resources/list` +
  query cache), resume-friendly Epic docs crawler (markdown corpus output,
  no direct ChromaDB writes)
- **v0.6.3 (previous release)** — MCP `resources/read` (advertised topic resources are
  now actually readable), `type=frontmatter/content` chunk tagging with
  opt-in `--demote-frontmatter`, `requires-python` capped to `<3.13`
  (chroma-hnswlib has no 3.13+ Windows wheels), UTF-8-safe MCP server entry
  point, cached model load for the Python API
- **v0.7.0 (released)** — schema-v2 claim/provenance auditing with 90/90
  reviewed documents, schema-v3 index metadata, UE 5.7.4/CL 51494982 compile
  and Automation evidence, opt-in coverage envelopes, physically separate
  public/project federated queries, and MCP `ue_kb_federated_query`. Published
  on PyPI after the privacy, retrieval, package and CI gates passed.
- **2026-10 refresh (merged on main, unreleased)** — nine new
  editor-automation and validation-evidence references (editor vs PIE runtime
  state, silent failure diagnosis, PIE visual capture channels, log-tail
  evidence caliber, minimized editor throttling, Blueprint graph authoring
  pitfalls, runtime collision refresh, same-frame input taps, timing-sensitive
  evidence); corpus reached 99 documents (119 after the 5.8 and project-derived
  pages) with CI corpus contracts aligned (newer behavioral sections carry
  pending evidence status in the claim ledger until harness coverage lands)
- **2026-12 refresh (latest on main)** — 11 new UE 5.7.4 production reference
  pages (`119 → 130` documents across 33 topics: `PreLoadScreen`,
  `GameUserSettings`/UI shell, frontend input modes & `WM_INPUT` caveats,
  MetaSound single-clock adaptive music, static mesh normal/tangent audit,
  coplanar Z-fighting prevention & scan, `MovieSceneCapture`/CVar debug
  subsystem, lighting warmth & ghosting audit, mechanism interfaces & collision
  audit, procedural sight cone & camera occlusion, Rider/UBT & packaged NonUFS
  staging); zero-model `--profile lexical` + `--lexical-only` low-RAM mode
  (~54 MB private RAM), BM25 v2 CJK 2-grams, CJK `glossary.json` grounding fix,
  optional stdlib SQLite FTS5 `ue_kb_engine_api`, `--miss-log`, and
  `project_fallback` auto-cascade; `zh_dict.json` expanded to 139 phrases
  (266 grounded concepts); coverage & abstention regression 114/114 (0% FP)
- **next candidates** — agent write-back protocol (verified material routes
  back into the corpus through the publish pipeline; see
  `docs/agent-integration.md` Codex section), more bilingual topics,
  UE 5.7 feature coverage

## FAQ

- **Which Python versions are supported?** — 3.10 through 3.12. The pinned
  `chromadb` 0.x line depends on `chroma-hnswlib`, which has no 3.13+
  wheels on Windows (a 3.13+ install would attempt a source build and fail);
  `requires-python` is capped accordingly until the chromadb 1.x migration.
- **Where does the index live?** — The vector store defaults to your user
  data directory (Windows: `%LOCALAPPDATA%\ue-knowledge-base\chroma_db`;
  macOS: `~/Library/Application Support/ue-knowledge-base/chroma_db`;
  Linux: `$XDG_DATA_HOME/ue-knowledge-base/chroma_db`), so a `pip install`
  never tries to write into `site-packages`. Override with
  `ue-kb build --db <dir>` or the `UE_KB_CHROMA_DIR` env var.
- **Windows: `Cannot open header file` when querying?** — hnswlib cannot open
  its index files under non-ASCII paths (Chinese usernames/folders). The CLI
  rejects such paths up front: use a pure-ASCII index directory, e.g.
  `ue-kb build --db C:/uekb/.chroma_db`. The corpus itself may stay anywhere.
- **Slow model download in mainland China?** — `ue-kb download-model`
  automatically retries via `hf-mirror.com` when the official source fails;
  no proxy or manual `HF_ENDPOINT` needed.
- **`Index ready` but queries say the index is missing?** — the index
  directory was moved/deleted, or it is a pre-0.5 schema. Rebuild with
  `ue-kb build --force`; failed rebuilds leave the old active generation intact
  (`chromadb>=0.5,<1.0` is pinned to avoid
  the 1.x Rust backend that cannot reload its own HNSW index).
- **Telemetry noise on stderr?** — chromadb 0.6.x product telemetry is
  disabled at the settings level (`anonymized_telemetry=False`), so no
  posthog lines are printed regardless of the installed posthog version.
- **Index built before 0.6.3 shows every hit as `content`?** — the
  `type=frontmatter/content` marker ships with 0.6.3 indexes. Old indexes
  keep working (hits default to `content`); rebuild with
  `ue-kb build --force` to tag them.

## License

MIT. The knowledge documents are original writing; no engine source code or
verbatim Epic documentation is included.
