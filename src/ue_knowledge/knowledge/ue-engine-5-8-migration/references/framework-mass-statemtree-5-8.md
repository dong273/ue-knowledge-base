# Framework, Mass, StateTree and input changes in UE 5.8

Evidence: Epic 5.8 release notes, Framework section (provenance `epic_docs`).
Concept-level guidance; each subsystem below deserves a 5.8 re-verification
pass in the project before relying on 5.7-era timing assumptions.

## Mass entity overhaul and the new MassCore module

5.8 restructures Mass: entity creation can run off the game thread, sparse
and virtual fragment types are introduced, scheduling becomes lock-free, and
a new MassCore module holds the core. Consequences for existing Mass code:

- Do not assume entity creation happens on the game thread.
- Fragment layout decisions may be revisited with sparse/virtual fragments
  for rarely-used data.
- Build.cs dependencies may need updating for the MassCore split.

MetaHuman Crowds (experimental) is Mass-compatible and scales to thousands
of instances via Instanced Skeletal Meshes — relevant when evaluating crowd
architectures, though experimental.

## StateTree gains starting states, a compiler manager and reversible binding

StateTree in 5.8 adds starting states per state, a compiler manager, and
reversible property binding. Existing StateTree assets keep working; the
additions remove previous workarounds (forcing entry transitions for start
selection, one-way property binding). When migrating, audit hand-rolled
workarounds for these two patterns — they may now be replaceable by native
features.

## Iris replication is production-ready

The Iris replication system is production-ready in 5.8. Projects on the
classic replication path do not have to migrate, but new high-scale
replication designs should evaluate Iris rather than extending hand-written
delta replication. Mover physics/networking also received improvements.

## Unified Enhanced Input + Common UI input system

5.8 unifies Enhanced Input and Common UI input handling into one system.
UI-focused projects on Common UI should verify focus and input routing
behaviour after upgrade; the unification changes where UI input is consumed.

## Per-mesh walkable surface and area cost for navmesh generation

Navmesh generation now supports per-mesh walkable-surface and area-cost
settings. Navigation-heavy projects can move terrain-type cost tables closer
to the mesh assets instead of centralizing them, but should re-bake and
re-validate paths after upgrading, since generation results may differ.
