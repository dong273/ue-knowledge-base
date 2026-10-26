# Packaging and cook verification

Observed on UE 5.7.4 with a non-ASCII project path. The module-build-system
topic covers code/build failures; this page covers the packaging step:
turning an editor project into a runnable build and proving the right content
was cooked.

## Keep the real target descriptor

A common workaround for non-ASCII project paths is to create a temporary
ASCII-named target descriptor and build that. It can burn you: the extra
target competes with the real Game target, and `BuildCookRun` may fail with
an ambiguous target or cook the wrong module set.

Safer shape:

- keep the original target files untouched;
- if a temporary target must exist for a tool, give it a name that cannot
  collide, record the original files' hashes before the run, and restore
  them by hash afterwards;
- verify the restore (hash comparison) before declaring the build clean.

The underlying path failures are visible in `cl.exe`'s response-file and PCH
handling; an ASCII junction for the editor/build working directory is the
reliable mitigation, with the caveat that it is a build-environment fix, not
proof the engine "rejects" non-ASCII paths. Report the exact failing
tool/path in evidence rather than generalizing.

## Prove the editor-only content was excluded

A packaging run that "succeeds" can still carry editor-only plugins or
editor-only references into the cooked build. Verify from the package, not
from the log alone:

1. scan the packaged `Config` for the expected entry map and GameMode —
   a wrong or missing entry map is invisible until someone launches the
   package;
2. list the plugins present in the package and assert editor-only plugin
   names are absent;
3. confirm the cook log actually skipped them (a "SkipOnlyEditorOnly"-style
   line) rather than assuming the log is clean because it is short.

## Launch smoke test

Start the packaged executable once, reach the main map, and capture the
window as evidence. This catches the class of failures (missing entry map,
missing GameMode, broken default map reference) that a successful cook does
not.

## Automation environment hygiene

When a script drives the packaging tool chain from a shell:

- force UTF-8 for stdout/stderr; on a Chinese-locale machine the console
  defaults to the system code page and tool JSON/logs decode as mojibake;
- capture the tool's exit code and treat non-zero as failure even when the
  last lines look like success;
- keep the cook output directory out of version control, and record its size
  and timestamp in the run evidence.
