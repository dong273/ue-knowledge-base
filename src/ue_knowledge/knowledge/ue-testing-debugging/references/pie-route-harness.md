# PIE route harness: driving a real pawn and proving it reached the goal

Observed on UE 5.7.4. This is the "external driver" layer that the other
testing-debugging references assume: automation-test-patterns covers in-engine
tests, editor-world-vs-pie-runtime-state covers world identity, and this page
covers scripted playthroughs that must exercise real movement rather than
teleporting the player.

## Frame loop

Drive the run from a Slate post-tick callback registered from editor Python:

- `EditorLevelLibrary.get_pie_worlds(False)` to find the live PIE world;
- `set_keep_python_script_alive(True)` so the script is not torn down between
  frames;
- one state machine advanced per tick, with an absolute wall-clock timeout
  per stage;
- on exit, unregister the callback and reset the keep-alive flag — a leaked
  callback keeps executing against a dead world after PIE stops.

Never sleep inside the tick handler; the editor UI thread is the game thread
during PIE.

## Drive the real pawn

Use only the same inputs a player produces:

- `PlayerController.add_movement_input(direction, scale)` for locomotion;
- `jump()` / `stop_jumping()` for jumps;
- never `set_actor_location` to skip a hard section — teleporting throws away
  the very physics the run is supposed to verify.

Waypoint acceptance checks horizontal distance, vertical distance, current
speed, and whether the pawn is grounded. A stall timer (no waypoint progress
for N seconds) triggers a jump attempt, then a failure with a diagnostic
dump. This distinguishes "slow" from "stuck".

## Controller state without a custom Pawn

Store route stages, waypoints, checkpoints and counters in a controller actor
with a fixed label. The harness builds a label-to-actor map at start, and
snapshots the controller's visible fields into the run JSON at every stage
transition, so the evidence is readable without re-running.

## Timing and evidence

- Screenshot capture is asynchronous and slow relative to a tick. Record the
  capture start/end timestamps, then bind the image to the tick samples whose
  timestamps fall inside that interval (interpolate the pose if needed). A
  screenshot is evidence of an interval, not of a frame.
- A pixel gate (non-black ratio, mean luminance, colour signature thresholds
  plus an expected frame count) separates "the game rendered something" from
  "the game rendered the expected state". Keep the real-window pixel evidence
  separate from any synthetic/annotated image.
- Passive observation runs (sampling controller/pawn/camera at a fixed rate,
  rewriting the summary after every record so a crash does not lose it) are
  the right shape for human-in-the-loop sessions; physical input is asserted
  only from explicit log markers, never inferred from state changes.

## What a passing route does not prove

A green run proves the route was walkable by the harness on this machine and
build. It does not prove a human can see the intended affordances, that the
route is the intended one, or that the session had stable frame pacing.
Those remain human or visual gates; keep them labelled as such in the
evidence, consistent with fresh-pie-negative-evidence and
pie-visual-capture-channels.
