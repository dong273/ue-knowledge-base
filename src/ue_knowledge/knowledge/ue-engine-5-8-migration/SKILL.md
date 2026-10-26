---
description: Use for UE 5.8 migration decisions: what changed versus 5.7 across audio, framework, Mass, StateTree, PCG, world building, editor tooling, cooking, Sequencer and rendering, and which behaviours need re-verification.
---

# UE Engine 5.8 Migration

Use this topic when a project targets UE 5.8 or when 5.7-era habits hit 5.8
behaviour differences. Every fact here is verified against Epic's official
5.8 release notes (see provenance `epic_docs`); no claim is compile- or
runtime-tested against a 5.8 project yet. Treat it as a change map and
re-verification checklist, not as API reference.

## How this topic interacts with version-aware queries

Query with `engine_version=5.8` (CLI `--engine-version 5.8`, MCP
`engine_version: "5.8"`). Hits from this topic are verified for 5.8. Hits
from the domain topics (GAS, Mass, PCG, audio, ...) are still verified on
5.7.4 only, so they arrive marked `unverified_for_requested` with an
envelope warning: the domain guidance usually still applies, but any API
touched by the changes below must be re-checked in 5.8 before relying on it.

## What actually changed in 5.8 (domain map)

- Audio: WASAPI replaces XAudio2 as the Windows default mixer backend;
  `QueueSubtitle` deprecated in favour of `QueueSingleSubtitle`; MetaSound
  interface API reshaped (`FNodeClassMetadata::DefaultInterface` now takes
  `FClassInterface` instead of `FVertexInterface`); deprecated
  `IDataTypeRegistry` node-creation helpers removed. See
  [audio-backend-and-metasound-5-8](references/audio-backend-and-metasound-5-8.md).
- Framework: StateTree starting states, compiler manager and reversible
  property binding; Mass entity overhaul (new MassCore module, off-game-thread
  entity creation, sparse and virtual fragments, lock-free scheduling); Iris
  replication production-ready; unified Enhanced Input + Common UI input
  system; per-mesh walkable surface and area cost for navmesh generation. See
  [framework-mass-statemtree-5-8](references/framework-mass-statemtree-5-8.md).
- PCG and world building: non-destructive manual editing with data overrides,
  complex attributes, embedded subgraphs, GPU runtime scatter; experimental
  Mesh Terrain aimed at replacing heightfield landscape; World Partition
  Insights per-cell streaming analysis. See
  [pcg-and-worldbuilding-5-8](references/pcg-and-worldbuilding-5-8.md).
- Editor and iteration: experimental MCP server inside the editor; Sandboxes
  isolated workspaces; new unified gizmo system; Incremental Cooking (beta)
  and Zenserver as the default cooked output store (config rename). See
  [editor-mcp-and-cooking-5-8](references/editor-mcp-and-cooking-5-8.md).
- Sequencer and rendering: Sequencer Simple View / AutoBaking / experimental
  Animation Mixing; retarget stack operations split apart; Movie Render Queue
  presets keep working but new features land in Movie Render Graph only;
  MegaLights production-ready; Lumen Lite (beta); experimental Substrate
  toon/NPR shading. See
  [sequencer-and-rendering-5-8](references/sequencer-and-rendering-5-8.md).

## Migration checklist

1. Decide the audio backend expectation for Windows test machines (WASAPI is
   now the default; keep an explicit XAudio2 opt-out only as a fallback).
2. Re-check MetaSound code against the interface API change; search the
   codebase for removed `IDataTypeRegistry` helpers and deprecated
   `QueueSubtitle` calls.
3. For Mass-heavy projects, review the MassCore module split and scheduling
   model before assuming game-thread entity creation.
4. Re-run cooking pipelines: expect Zenserver-as-output-store defaults and
   read the config rename notes before touching shared build farms.
5. Query each affected domain topic with `engine_version=5.8` and treat every
   `unverified_for_requested` hit as "re-verify in 5.8", not as wrong.
