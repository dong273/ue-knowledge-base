# Transactional level authoring from Python

Observed on UE 5.7.4 in a blockout-building pipeline. Use this when a script
creates or rewrites many actors in a level; the goal is that a failed run
leaves the map exactly as it was, and a successful run is reproducible.

## Spec first, editor second

Keep the level definition in a plain data file (JSON or similar) and validate
it completely in pure Python before the editor is touched:

- schema check (required fields, types, allowed values);
- referential check (every referenced mesh/asset exists and is not a
  redirector);
- negative cases (missing asset, zero bounds, duplicate actor keys).

Only a spec that passes validation is applied. A validation error must stop
the run before the first `spawn_actor`, because in-editor failures are far
more expensive to diagnose than data errors.

## Identity is tag plus folder, not the actor pointer

UE Python can hand out a fresh wrapper object for the same underlying UObject
between enumerations. Do not compare object identity with Python `id()`;
compare stable identity instead:

- a spec-defined tag (for example `spec_id:<key>`) plus a folder path;
- the actor's object path/name and ownership state;
- for meshes, the asset path and the transform.

This makes "build the level from the spec" idempotent: a rebuild finds its
own previous actors by identity, not by remembering pointers from the last
run.

## Transform from bounds, not hand-typed offsets

Compute placement from the mesh's bounds (extent plus any pivot offset)
rather than typing transforms into the spec. Zero bounds mean a broken or
unloaded asset — refuse to place it. Read the bounds through the editor
property/bounds accessors that the current build actually exposes, and keep
the unit assumption (centimetres) explicit in the spec.

## Rename-backup transactions instead of delete-then-spawn

Deleting old actors first makes a failed rebuild destroy the only copy of
the map. Use a transaction pattern instead:

1. Rename every actor to be replaced to a transaction-scoped backup name.
2. Spawn the replacements and validate them against the spec.
3. On success, delete the backups and save.
4. On any failure, delete the new actors and rename the backups back.

Record a snapshot (class, path, tags, folder, mesh, transform, collision
settings) before and after. The rollback test is: inject a failure mid-build
and diff the snapshots — they must be identical except for the intentionally
changed items.

## Guard the target map

Before building, refuse when the target map is already open and dirty, when
it is not the expected map for this spec, and (optionally) when a build has
already completed for the same spec id. A build that silently writes into the
wrong level is the worst failure in this workflow because the evidence still
looks green.

## Verify the world mode too

If the pipeline assumes a non-World-Partition map, assert it explicitly: the
map was created unpartitioned, no World Partition/Data Layer/HLOD actors are
present, and the expected actor classes are the ones actually spawned.
`new_level(path, False)` is easy to get wrong, and a partitioned map silently
changes streaming behaviour later.

## Evidence directories

Per-run evidence should be self-describing and non-destructive:

- a unique timestamped directory per run; existing directory means "refuse",
  not "overwrite";
- write files with a temporary name and `os.replace` so a crashed run never
  leaves a half-written JSON;
- keep failed runs. A red run with its inputs is the most useful artifact
  after an engine upgrade.
