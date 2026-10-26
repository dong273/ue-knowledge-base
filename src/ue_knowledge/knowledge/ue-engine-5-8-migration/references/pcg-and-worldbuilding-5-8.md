# PCG and world building changes in UE 5.8

Evidence: Epic 5.8 release notes, Procedural Content Generation (PCG) and
Worldbuilding sections (provenance `epic_docs`). Concept-level guidance.

## Non-destructive manual editing with Data Overrides

PCG gains manual editing: select, exclude and override generated points or
actors, managed through a Data Overrides window. Generated content can now
carry hand edits without losing the procedural source — previously a common
reason to bake PCG output down. When migrating, review workflows that
previously exported/baked graphs to apply manual tweaks; overrides may
replace them.

## Complex attributes, embedded subgraphs, graph parameters

- Complex attributes: arrays, structs, sets and maps as PCG attributes.
- Embedded subgraphs: subgraph logic inline in the parent graph.
- Graph Parameters Editor: centralized parameter management for graphs.
- Contextual node filtering and HLSL kernel/editor improvements.

Migration action: graphs that used attribute workarounds (packed strings,
multiple parallel attributes) can be simplified; audit them after upgrade.

## New nodes worth knowing

The 5.8 node set adds, among others: Align Points, Scene Capture transforms,
Apply Spline to Component, Teleport Actors and Get Editor Cameras. Before
hand-rolling any of these behaviours in 5.7-style Blueprint glue, check the
native node first.

## GPU runtime scatter

GPU runtime scattering now matches the landscape GPU grass system's
approach. Large scatter workloads that previously relied on the grass system
exclusively can be re-evaluated as general PCG GPU graphs.

## Procedural Vegetation Editor (experimental)

Growth nodes, skeletal extraction, foliage grafting and Nanite foliage are
experimental in 5.8. Evaluate for vegetation work, do not build production
pipelines on it yet.

## Mesh Terrain (experimental) targets heightfield replacement

An experimental Nanite-backed mesh-based terrain system is introduced,
explicitly aimed at replacing heightfield landscape long-term. Existing
heightfield landscapes are not obsolete in 5.8; treat Mesh Terrain as a
strategic direction to watch, not a migration target.

## World Partition Insights and HLOD updates

World Partition Insights adds per-cell streaming analysis inside Unreal
Insights — use it to validate streaming behaviour after upgrade instead of
inferring from hitches alone. HLOD UX and functionality were updated; re-run
HLOD builds after migrating, since output may differ. Fast Geometry
Streaming also received improvements.
