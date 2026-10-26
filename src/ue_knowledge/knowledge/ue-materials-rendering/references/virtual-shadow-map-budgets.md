# Virtual Shadow Map page budgets

Observed on UE 5.7.4 on a D3D12 desktop renderer. The existing
materials-rendering material covers materials and Lumen/Nanite; this page is
about diagnosing `Virtual Shadow Map` (VSM) page-pool pressure.

## The pool has per-scalability budgets

VSM renders shadow pages into a physical page pool. The low and medium
scalability levels default to a small pool (512 pages on this engine line),
which is enough for a small scene and not enough for a dense interior with
many shadow-casting lights. When the pool overflows, shadows flicker or go
missing in a way that looks like a lighting bug.

Do not diagnose from a single overflow flag. Compare, for the same frame and
camera:

- pages requested this frame (`REQUESTED_THIS_FRAME_PAGES` in the VSM stats,
  or the stat command's output);
- the physical budget the current scalability level actually grants.

Overflow is "requested exceeds budget", not "an overflow bit happened at
least once".

## Raising the budget is a scalability change, not a cvar

`r.Shadow.Virtual.MaxPhysicalPages` scales the pool, but the effective value
differs per scalability level, and console-variable changes at runtime do
not always reallocate cleanly. Procedure:

1. write the new value into the scalability configuration for the levels you
   care about (low/medium/high/epic), not only into the active session;
2. restart the editor cold;
3. read back each scalability level's effective value and confirm it matches
   the config;
4. re-capture the requested-versus-budget numbers.

A session-only console edit is fine for an experiment and invalid as
evidence for a build.

## Texture OOM is not always what it says

Creating a large `R8` texture on D3D12 can fail with "Out of video memory"
even when the budget readout shows headroom; the allocation may be failing
for reasons other than total VRAM exhaustion (fragmentation, allocation size
limits, driver behaviour). Do not record "GPU memory exhausted" as the root
cause from the error string alone.

Session-level mitigations — lowering TSR history screen percentage, capping
`t.MaxFPS`, shrinking the window — reduce pressure but are not fixes; label
them as mitigations if they are used in evidence.

## Nanite plus translucent materials

A Nanite mesh with a translucent material produces engine warnings that are
not runtime errors. "No runtime error" is not a compatibility verdict; if the
combination matters for the project, verify it visually and record the
warning explicitly instead of treating silence as pass.
