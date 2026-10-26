# Agent Integration Guide

`ue-kb` was built to be consumed by AI agents. Every command supports
`--json`, output is deterministic, and the index is fully local — no API
keys, no network, no per-query cost.

## The universal pattern

```bash
ue-kb query "<your question>" --top-k 5 --json
```

Returns structured JSON:

```json
[
  {
    "source": "ue-gameplay-abilities/references/gas-input-integration.md",
    "heading": "问题",
    "type": "content",
    "score": 1.0,
    "raw_score": 0.0328,
    "rank": 1,
    "text": "## 问题  UE 项目同时使用 GAS (GameplayAbilitySystem) 和 Enhanced Input 时..."
  }
]
```

### Reading the scores

- `score` is **display-relative**: it is normalized so the top hit of the
  current query is always 1.0. Never use it to compare across queries or to
  decide "is there any coverage".
- `raw_score` is the **RRF fusion value**, comparable across queries. Use it
  for confidence and coverage decisions. Calibrated ranges for the current
  pipeline (RRF k=60, 30 vector + 30 BM25 candidates):
  - `raw_score ≥ 0.025` — ranked high in **both** lists; strong grounding.
  - `0.015 ≤ raw_score < 0.025` — strong in one list; usable grounding.
  - `raw_score < 0.012` — single-list tail; weak.
  - **All hits `raw_score < 0.012` → the knowledge base likely has no
    coverage**; answer from general UE knowledge and say so.
- `rank` is the 1-based position in the returned list.
- `type` is `"content"` for real knowledge chunks and `"frontmatter"` for a
  document's leading YAML summary (topic/trigger list — dense in keywords but
  not an answer itself). Prefer `content` hits when composing answers; a
  `frontmatter` hit is mainly useful as a topic-routing signal. To have the
  CLI list content hits first automatically, add `--demote-frontmatter`
  (fusion scores are untouched, only the ordering changes).

For an opt-in trust envelope, add `--envelope`:

```bash
ue-kb query "Actor collision readback" --envelope --json
```

The envelope preserves the legacy hit list under `hits` and adds a query-level
`coverage.status` (`supported`, `weak`, or `none`) plus per-hit provenance:
`knowledge_id`, `scope`, `engine_versions`, `verification`, `verified_at`,
`evidence_refs`, and `audit_status`. A `none` result is a coverage signal, not
permission to invent project facts. When coverage is refused, `hits` is empty
by design — the envelope never hands over a plausible fallback after declaring
no coverage.

`none` has three generic reasons (no query is special-cased):

- `insufficient_grounding` — retrieval evidence itself is too weak
  (raw score / lexical overlap below the calibrated ranges).
- `out_of_corpus_terms` — the question's own salient terms are mostly absent
  from the corpus vocabulary, or a pure spoken-Chinese question matches no
  known phrase. Off-domain tooling (Blender, Steam policies, …) and private
  milestone jargon land here. `coverage.grounding` carries the numbers.
- `project_private_question` — possessive framing around a project artifact
  (my project / our save file / equivalent possessive phrasing in any language). A public corpus cannot answer
  questions about *your* project by construction.

Both corpus-derived signals only apply to `scope="public"`; a project index
may legitimately hold exactly those facts.

The abstention behaviour is pinned by two datasets run in CI
(`scripts/evaluate_coverage.py`): `tests/data/coverage_queries.json` is the
calibration split that the thresholds were tuned on, and
`tests/data/coverage_heldout.json` is an independent split labelled by intent
before evaluation — never re-tune thresholds against the held-out split.

### Engine-version awareness

When the agent is developing against a specific engine version, pass it
through and read the per-hit verdicts instead of assuming the corpus matches:

```bash
ue-kb query "GAS ability cooldown" --envelope --engine-version 5.8 --json
```

- Each hit gains `engine_version_status`: `verified` when one of the hit's
  `engine_versions` covers the requested version (prefix-aware: `5.7`
  matches `5.7.4`), `unverified_for_requested` otherwise.
- The envelope gains an `engine_version` block with `verified_hits` /
  `total_hits`, and a `warning` when **no** hit is verified for the requested
  version — e.g. a corpus verified on 5.7.4 asked for 5.8. Treat those hits
  as unverified and re-check the APIs against the new version before
  implementing.
- The MCP tool accepts the same argument: `ue_kb_query(query, envelope=true,
  engine_version="5.8")`.

What the corpus is verified for (2026-10 state): the original 31 domain
topics are verified on **5.7.4** (engine source, plus compile/runtime
evidence where marked); `ue-engine-5-8-migration` is verified against Epic's
official 5.8 release notes (`epic_docs`, concept/workflow claims only — no
compile or runtime testing); `ue-editor-python-automation` and the
project-derived reference pages added with it are **pending review**
(`human_required`, project observations on 5.7.4 — usable as experience, not
as verified API reference). A 5.8 project therefore gets real 5.8 answers for
migration questions and honest `unverified_for_requested` flags on domain
knowledge, which is the intended trade-off: no silent re-tagging.

The migration topic is *advisory*: for version-agnostic questions the
domain reference always ranks first, even when migration text shares the
same vocabulary. Queries that name a version or say migration/升级/迁移 keep
fusion order so the 5.8 content wins when it is actually the subject.

## One-command setup (bundled skill)

The package ships a standalone agent skill (`ue_knowledge/skill_template/`)
so a new user does not have to assemble MCP config and instructions by hand.
It does not assume the package is installed: the skill text lists the Python
version, the one-time model download and the index build as prerequisites.

```bash
ue-kb skill show --json                 # the bundled SKILL.md + manifest
ue-kb skill install --target codex      # .agents/skills/ue-knowledge-base/
ue-kb skill install --target claude-code  # .claude/skills/ue-knowledge-base/
ue-kb skill install --target generic --dir <path>
ue-kb skill config --client codex --write        # merge into .codex/config.toml
ue-kb skill config --client claude-code --write  # merge into .mcp.json
ue-kb skill config --client cursor --write       # merge into .cursor/mcp.json
```

`skill config` is merge-safe: other MCP entries and unrelated keys are
preserved, a differing `ue_kb` entry is reported as a conflict and is only
replaced with `--force`, and without `--write` it only prints what would
change.

`skill verify` reports the three states separately, because they fail for
different reasons:

1. `install` — package importable, bundled skill readable, Python in range.
2. `mcp` — initialize / tools-list / `ue_kb_info` over the stdio server.
3. `agent_call` — one real `ue-kb query --json` through the CLI path an
   agent uses, asserting `source` / `heading` / `raw_score`.

`agent_call` proves the wiring; whether the client *chooses* the tool still
depends on the client honouring the skill instructions, and a
`ue-kb skill verify` run says so in `notes` instead of over-claiming.

## MCP server (recommended for agent loops)

Each `ue-kb query` spawns a process and loads the ~100MB embedding model
(cold CLI query ≈ 12s on the release machine vs 0.07s warm). For anything
that queries repeatedly, run `ue-kb serve` and let the agent call it as an
MCP tool — the model loads once per session:

```bash
ue-kb serve                 # MCP stdio server; expose as an MCP client tool
```

- Exposes tools: `ue_kb_query(query, top_k?, profile?, envelope?,
  engine_version?)` returning the
  same hit structure as `ue-kb query --json` (including `raw_score`);
  `ue_kb_federated_query(query, top_k?, profile?, indexes?)` returns separate
  public/project groups and never compares their raw scores;
  `ue_kb_info` (index status / chunk count / model match, call before
  querying to learn whether an index exists); `ue_kb_topics` (topic list);
  `ue_kb_glossary(topic?)` (terminology table). Also implements MCP
  `resources/list` (one resource per topic) and a query cache (repeated
  identical queries skip re-embedding).
- Configure it in Claude Code (`claude mcp add`) / Hermes (`hermes mcp add`)
  / any MCP-capable client; no API key, fully local.
- The server is a plain JSON-RPC-over-stdio process: anything that can spawn
  a subprocess and read stdout can speak the protocol directly.

To record the three latency numbers used by the v0.7 release checklist:

```powershell
python scripts/measure_mcp.py --db <PUBLIC_INDEX> --model BAAI/bge-small-en-v1.5 --baseline tests/data/mcp-baseline-v0.6.3.json --max-regression 0.20
```

The JSON report separates server startup, first query, and resident hot query;
when `--baseline` is supplied it fails if any metric regresses by more than
20% against the same-machine 0.6.x baseline. CI records these numbers but does
not compare different runner hardware.

Agent-side workflow:

1. User asks a UE development question.
2. Agent runs `ue-kb query "<question>" --top-k 5 --json`.
3. Agent uses the top hits (`source` / `heading` / `text`) as grounding
   context, using `raw_score` as the confidence signal (see ranges above).
4. Agent cites `source › heading` in its answer.

Recommendations:

- `--top-k 3–5` is the sweet spot; more adds noise.
- Query in English for best results — the corpus is English-first and the
  default `bge-small-en-v1.5` embedder is English-first. Chinese queries
  still work on bilingual topics; rebuild with `--model BAAI/bge-small-zh-v1.5`
  for Chinese-first retrieval.
- Prefer `--json` over the human format; the human format is for terminals.
- If the index does not exist yet: `ue-kb build` (one-time, ~1 min on CPU).

## Model location override (`UE_KB_MODEL`)

Every entry point — CLI, MCP server, `build` and the scripts — loads the model
through one function (`config.load_model()`), so they all honour the same
location. Resolution order is `--model` > `UE_KB_MODEL` > the built-in
`BAAI/bge-small-en-v1.5`.

```bash
# Load straight from the local Hub cache snapshot: no Hub lookups at all.
export UE_KB_MODEL="$HOME/.cache/huggingface/hub/models--BAAI--bge-small-en-v1.5/snapshots/5c38ec7c405ec4b44b94cc5a9bb96e735b38267a"
ue-kb query "GAS cooldown"
ue-kb doctor --json            # model_matches: true
```

An index built from the Hub keeps matching a local copy of the same model only
when the identity is recoverable: either the Hub id itself (`--model
BAAI/bge-small-en-v1.5`) or the `models--org--name/snapshots/<rev>` cache
layout, which maps back to `org/name`. The commit-hash check runs whenever the
loaded model exposes a revision.

A directory in any other layout falls back to its directory name as the model
id, so it is only valid for an index built from that same directory:

```bash
UE_KB_MODEL=/models/bge-small-en-v1.5 ue-kb build --db /data/uekb
UE_KB_MODEL=/models/bge-small-en-v1.5 ue-kb query "GAS cooldown" --db /data/uekb
# Pointing that directory at a Hub-built index fails the identity check on purpose.
```

Offline mode is enforced at load time, including the case where the Hugging
Face stack was imported before `HF_HUB_OFFLINE` was set, so a cache-only or
firewalled machine does not fall back to a Hub probe.

## Codex CLI

Codex (OpenAI Codex CLI, 0.147+) reads project-level MCP servers from
`.codex/config.toml`. Point it at `ue-kb serve` and it gains the same
in-process tools as any MCP client — the model loads once per session:

```toml
# .codex/config.toml (project root)
[mcp_servers.ue_kb]
command = "<VENV_ROOT>/Scripts/ue-kb.exe"
args = ["serve"]
```

Then verify with `codex mcp list` (shows `ue_kb ... enabled`) and check the
tools are visible in a session (`ue_kb_query` / `ue_kb_federated_query` /
`ue_kb_info` / `ue_kb_topics` / `ue_kb_glossary`). For a local,
machine-readable transport check, run:

```bash
ue-kb doctor --json --mcp-smoke
```

This validates the package identity, active index, MCP initialize handshake,
tool list and `ue_kb_info`. It does **not** prove that a model has injected or
chosen the tools in its current conversation.

To include one real retrieval call in a release smoke test, add
`--mcp-smoke-query "GAS ability cooldown"`; the result checks
`source` / `heading` / `raw_score` / `rank` as well as the handshake.

Codex integration has three separate states:

1. **Server configured** — `.codex/config.toml` contains the `ue_kb` stdio
   entry above.
2. **Tools injected** — a fresh Codex session lists the five `ue_kb_*` tools.
3. **Automatic use instructed** — the project `AGENTS.md` requires a KB query
   before the relevant UE implementation work.

Only the third state makes use automatic for matching tasks; MCP registration
alone is not an autonomous-use guarantee.

When a question may involve project state, configure two MCP indexes and call
`ue_kb_federated_query`. Treat the project group as authoritative for Beads,
H1, acceptance evidence, levels, and current status; treat the public group as
reusable UE guidance only.

Autonomous use comes from instructions, not just tools — put the read/write
protocol into the project `AGENTS.md` so the agent knows *when* to query
(before implementing UE systems), *how to read* `raw_score`, and *when/how*
to write back verified material. Recommended section:

- **Read**: query before implementing GAS / CMC / animation / AI / networking /
  UMG / Niagara / PCG / materials / build / editor-tool work; treat
  `raw_score ≥ 0.025` as strong, `0.015–0.025` usable, all `< 0.012` as
  no-coverage (answer from general knowledge, mark as write-back candidate).
- **Write (3-way routing)**:
  - UE-general reusable (verified engine technique, C++ patterns) →
    Hermes skills tree → `publish_from_hermes.py` → public corpus;
  - project-specific (design decisions, levels, status) → the project's own
    knowledge base;
  - private/internal pipeline → a publish-excluded topic (never ships).
- **Write-back chain**: update the skill tree → `publish_from_hermes.py
  --topics <topic>` → `check_privacy.py` + `check_zh_dict.py` + `pytest tests/`
  → `ue-kb build --append` → (PyPI release only on explicit instruction).
- Criteria before writing: verified by compile/run, generic (no project
  names/private paths), novel (query first), style-compliant (English-first,
  copy-paste C++ with engine-version notes, SKILL.md frontmatter).

A persistent editable install is recommended so write-backs are searchable
immediately without a PyPI release. Use one canonical checkout for the
editable install, then verify which source is actually running:

```bash
uv venv "$LOCALAPPDATA/ue-knowledge-base/venv" --python 3.11
uv pip install -e <repo-checkout> --python "$LOCALAPPDATA/ue-knowledge-base/venv/Scripts/python.exe"
"$LOCALAPPDATA/ue-knowledge-base/venv/Scripts/ue-kb.exe" build
"$LOCALAPPDATA/ue-knowledge-base/venv/Scripts/ue-kb.exe" doctor --json
```

The doctor output includes the imported module path, corpus identity, index
generation, model match and (with `--mcp-smoke`) the local MCP transport. If
the path points at a different checkout than the one just installed, stop and
reinstall from the intended canonical checkout; the doctor never repairs that
drift automatically.

For final Codex acceptance, perform the machine checks above and then create a
fresh session, ask one UE implementation question, and confirm that the model
actually called `ue_kb_query`. The session observation is a human/client gate,
not a claim made by this package's diagnostics.

## Hermes

Drop this into a skill (e.g. `ue-knowledge-rag/SKILL.md`) to give any Hermes
agent a semantic search tool:

```markdown
---
name: ue-knowledge-rag
description: "Semantic search over the UE knowledge base. Use when the user asks UE development questions (GAS, movement, AI, networking, UMG, Niagara, ...)."
---

# UE Knowledge RAG

Query the local UE knowledge base for grounded answers.

## When to use
- Any UE development question: GAS, character movement, AI, replication,
  UMG/Slate, Niagara, State Trees, PCG, materials, build system, editor tools.

## Procedure

1. Run: `ue-kb query "<question>" --top-k 5 --json`
2. If it errors with "索引不存在", run `ue-kb build` first, then retry.
3. Ground the answer in the top hits; cite `source › heading`.
4. If every hit has `raw_score < 0.012`, say the knowledge base has no
   coverage and answer from general UE knowledge.

## Pitfalls
- Index dir must be ASCII (hnswlib): pass `--db C:/uekb/.chroma_db` if the
  default path is under a Chinese username.
- Offline by default: a missing model reports clearly — run
  `ue-kb download-model` once (auto-falls back to hf-mirror).
```

## Claude Code

Add a slash command `.claude/commands/ue-kb.md`:

````markdown
---
description: Semantic search the UE knowledge base
argument-hint: <question>
---

Search the local UE knowledge base for: $ARGUMENTS

Run:
```bash
ue-kb query "$ARGUMENTS" --top-k 5 --json
```
Use the JSON hits as grounding. Cite `source › heading`. If "索引不存在",
run `ue-kb build` and retry. If "Model 未找到", run `ue-kb download-model`.
````

Then in any conversation:

```
/ue-kb GAS 技能冷却如何接入 Enhanced Input
```

## OpenCode

Add to `opencode.json`:

```json
{
  "commands": {
    "ue-kb": {
      "description": "Semantic search the UE knowledge base",
      "args": "<question>",
      "command": "ue-kb query \"$1\" --top-k 5 --json"
    }
  }
}
```

Usage: `/ue-kb 角色移动速度衰减问题`

## Raw scripts / other agents

Any tool that can run a subprocess and read stdout can use `ue-kb`:

```python
import json
import os
import subprocess


def ue_kb_search(question: str, top_k: int = 5) -> list[dict]:
    env = {**os.environ, "PYTHONIOENCODING": "utf-8"}
    out = subprocess.run(
        ["ue-kb", "query", question, "--top-k", str(top_k), "--json"],
        capture_output=True, text=True, encoding="utf-8", errors="replace",
        env=env, check=True,
    )
    return json.loads(out.stdout)
```

## Building blocks (all commands)

| Command | Purpose | JSON |
|---|---|---|
| `ue-kb build [--append]` | build / incrementally update the index | summary |
| `ue-kb query <q> --top-k N` | semantic search | hits |
| `ue-kb info` | index stats (count, description) | plain text |
| `ue-kb doctor` | read-only package, index and MCP diagnostics | stable JSON with `--json` |
| `ue-kb download-model` | one-time model fetch (mirror fallback) | plain text |

## Troubleshooting (quick)

| Symptom | Fix |
|---|---|
| `索引不存在` | `ue-kb build` first |
| `Model 未找到` | `ue-kb download-model` once |
| `Cannot open header file` / non-ASCII path error | use an ASCII `--db` dir |
| Corrupt index errors (hnsw/segment) | `ue-kb build --force` |
