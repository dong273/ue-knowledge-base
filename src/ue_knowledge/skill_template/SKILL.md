---
name: ue-knowledge-base
description: Use before implementing or debugging Unreal Engine systems: query a local, offline UE knowledge base (130 original documents, 33 topics) and cite evidence. Refuses when the corpus has no coverage instead of guessing.
---

# UE Knowledge Base

Use this skill whenever the task involves Unreal Engine code, blueprint
graphs, assets, levels, editor automation, packaging or UE-side debugging —
and especially before writing or changing UE code, so the answer is grounded
in reviewed material instead of model memory.

## Requirements and availability

This skill drives a local Python package; nothing leaves the machine.

- Python 3.10–3.12 (`pip install ue-knowledge-base` for PyPI `v0.7.0`, or `pip install --upgrade --force-reinstall "git+https://github.com/dong273/ue-knowledge-base.git"` for the latest 130-doc `main` build)
- Standard hybrid mode: `ue-kb download-model` (~100 MB) and `ue-kb build` (~1 min, then fully offline)
- Low-RAM zero-model mode: `ue-kb build --lexical-only` and query with `--profile lexical` (no model download needed)
- No API key, no network at query time, no code upload

The skill does not assume the package is installed. If `ue-kb` is missing,
say so and give the install commands above instead of inventing answers.

## Preflight (run once per session when unsure)

```bash
ue-kb skill verify --json
```

Three independent states are reported:

1. `install` — package importable, bundled skill readable, Python in range.
2. `mcp` — MCP stdio handshake works (`initialize`, `tools/list`,
   `ue_kb_info`).
3. `agent_call` — one real `ue-kb query` through the same CLI an agent uses.

If any state fails, fix that layer first: `ue-kb build` for a missing index,
`ue-kb download-model` for a missing model, `ue-kb doctor --json` for
identity problems.

## Query protocol

```bash
ue-kb query "<question>" --envelope --json --engine-version <target>
```

- `--engine-version` is the version the project targets (for example `5.7`).
  Each hit is marked `verified` or `unverified_for_requested`; when no hit is
  verified, the envelope carries a warning — re-check those APIs against the
  target version before implementing.
- Read `coverage.status` before composing an answer:
  - `supported` — cite the hits and implement.
  - `weak` — evidence exists but is thin; say so and keep claims narrow.
  - `none` — refuse. `coverage.reason` tells you why:
    `insufficient_grounding` (retrieval too weak), `out_of_corpus_terms`
    (the corpus does not know these terms), `project_private_question`
    (a question about the user's own project — the public corpus cannot
    answer it). When `none`, `hits` is empty by design; do not reconstruct
    an answer from memory and present it as knowledge-base output.
- Cite `source › heading` for every claim taken from the knowledge base.
- `raw_score` is the cross-query confidence signal: ≥0.025 strong,
  0.015–0.025 usable, <0.012 no coverage.

## Preferred: MCP server (one model load per session)

If the client supports MCP, use the `ue_kb_*` tools instead of spawning the
CLI per query:

- `ue_kb_query(query, envelope=true, engine_version="5.7")`
- `ue_kb_info` (index status), `ue_kb_topics`, `ue_kb_glossary`
- `ue_kb_engine_api` (optional read-only UE header FTS5 lookup when started with `--engine-db`)
- Pass `--profile lexical` to `ue-kb serve` for zero-model low-RAM mode

Register it once:

```bash
ue-kb skill config --client codex --write        # .codex/config.toml
ue-kb skill config --client claude-code --write  # .mcp.json
ue-kb skill config --client cursor --write       # .cursor/mcp.json
```

The server command is `ue-kb serve` (stdio). If `ue-kb` is not on PATH, use
the absolute path to the console script or `python -m ue_knowledge.cli serve`.

## Install this skill into the agent's skill directory

```bash
ue-kb skill install --target claude-code   # .claude/skills/ue-knowledge-base/
ue-kb skill install --target codex         # .agents/skills/ue-knowledge-base/
ue-kb skill install --target generic --dir <path>
```

## Hard rules

- Never fabricate file paths, class names, API signatures, test results or
  completion states. If the knowledge base does not cover it, say `UNKNOWN`
  or answer from general knowledge with an explicit marker.
- A project-private question asked against the public corpus is a refusal,
  not a prompt to guess: tell the user the public corpus cannot see their
  project and ask for the project-specific index if one exists.
- Experimental engine features (marked as such in the hits) are evaluation
  candidates, not production dependencies.
