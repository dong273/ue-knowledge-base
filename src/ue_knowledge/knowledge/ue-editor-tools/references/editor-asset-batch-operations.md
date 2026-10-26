# Editor asset batch operations

Observed on UE 5.7.4 with the editor scripting libraries. This is the
editor-side counterpart to data-assets-tables (runtime DataAsset/DataTable
loading) and to blueprint-graph-authoring-pitfalls (graph batch creation is a
different problem from asset batch creation).

## Pick the right API layer

Three layers, in increasing breadth:

- `EditorAssetLibrary` — convenience wrappers: load, save, duplicate,
  rename, list assets under a path. Best for straightforward batch work.
- `AssetRegistry` — read-only queries: filter by class/path, resolve
  dependencies. Use it to plan a batch (which assets match), never to mutate.
- `AssetTools` — creation/import/rename machinery with more control
  (factories, auto-rename, redirector handling). Use it when the library
  helpers force an unwanted default.

Batch scripts typically combine them: AssetRegistry to select, AssetTools or
EditorAssetLibrary to mutate.

## Refuse to overwrite silently

Every batch operation should start with an existence check and a policy:

- new asset expected → fail if the path already exists (never "save over the
  designer's version");
- update expected → require an explicit flag/allowlist.

Record the pre-run state (asset paths + hashes) so a bad batch can be
diffed and reverted.

## Redirectors and renames

Renaming assets leaves redirectors at the old path. After a batch rename:

1. resolve/fix redirectors at the old location (AssetTools exposes a fixup;
   the editor's "Fix Up Redirectors" is the interactive equivalent);
2. re-run the AssetRegistry query and assert the old paths are gone and the
   new paths exist;
3. save the packages that changed.

Skipping the fixup keeps stale references alive and makes the "rename" look
done in the same session while the package still stores the old name.

## Verify the disk, not the in-memory object

An asset can be alive in memory while its package was never written. After
every save batch:

- confirm the package file exists on disk and its timestamp advanced;
- when the editor is about to exit, do not save and quit in the same second
  — a merged/generated asset written right before exit can be lost because
  the write had not completed. Save, verify, then quit.

## Transactions and partial failure

A batch is not atomic. Design for partial failure:

- process assets one by one, logging each id and result;
- on the first failure, stop and report the completed subset (do not
  continue on the assumption that later items are independent);
- provide a resume mode keyed on the run id, so a half-finished batch can be
  completed without duplicating work already done.

## Excluding the wrong assets

When the batch is meant to touch "all assets under a folder", exclude:

- editor-only debug assets,
- externally imported read-only packs,
- assets owned by another batch (tagged or in a reserved subfolder).

Assert the final count against the planned count; a batch that silently
matched zero assets (wrong path, wrong class filter) passes every loop
without doing anything.
