# External window capture: OS-level PIE evidence without the CEF trap

Observed on UE 5.7.4 (Windows). Use this when evidence must come from the real
game window pixels — including UMG and editor chrome overlays — rather than
from the editor's own screenshot API. Related: pie-visual-capture-channels
(capture channel semantics) and pie-route-harness (when to capture).

## Find the right window, and prove it

The editor's Web/CEF surfaces (browser panels, some tool windows) have
different window classes. Capturing the wrong one yields a black frame or a
stale editor snapshot while the game runs fine. Before capturing:

1. enumerate top-level windows of the editor process;
2. require the window class to be the game viewport window class
   (`UnrealWindow` on this engine line);
3. verify the process id, window title fragment, visibility, and
   non-minimized state;
4. re-verify all of the above immediately before the capture call — window
   recreation during PIE start/stop changes the handle.

A capture whose `hwnd` did not pass the pre-check must be rejected, not
annotated with a warning. Bad evidence that looks green is worse than no
evidence.

## Frame validity

- A window smaller than a minimum size, minimized, or reporting a zero client
  rectangle produces `SCREENSHOT_FAILED`-class results from the editor path
  ("Active viewport has invalid resolution"). Treat it as a failed run.
- The graphics compositor may hand back a black frame for a copied surface
  even when the window is correct. Check the pixel histogram before accepting
  the image; a 100% black frame is a capture failure, not a dark scene.
- PNG writing is not instantaneous, and something (engine async writes, the
  window compositor) can rewrite the file shortly after the capture. Wait for
  a stable size/hash window before reading or attaching the image.

## Multi-monitor and DPI caveats

Window rectangles are physical pixels for the capture call but logical units
for some editor APIs. Convert once, explicitly, and log both rectangles with
every capture; mismatched DPI scaling is a common silent cause of cropped
frames.

## What this evidence supports

Real-window pixels support claims about what the session rendered, including
UMG. They do not by themselves prove interactivity, timing correctness, or
that a human saw the same thing. Those require input traces and human
acceptance, labelled separately — see log-tail-evidence-caliber and
timing-sensitive-evidence.
