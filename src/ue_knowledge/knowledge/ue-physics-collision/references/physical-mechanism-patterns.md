# Physical mechanism patterns: activation bus, wind, bounce, moving platforms

Observed on UE 5.7.4 in a physics-puzzle prototype. Patterns are generic;
the numbers are absent on purpose — derive your own from playtests.

## Activation bus instead of Level Blueprint wiring

Give every mechanism a shared base actor that exposes one dynamic multicast:

```cpp fragment
DECLARE_DYNAMIC_MULTICAST_DELEGATE_TwoParams(FOnActivationChanged, AActor*, Source, bool, bActive);
```

Switches (buttons, pressure plates, impact triggers) and consumers (doors,
bridges, platforms) both derive from the base class. Consumers hold
editor-exposed arrays of source references (`Sources`, `LockSources`), so a
level designer wires behaviour by dragging actors into arrays — no Level
Blueprint graphs per puzzle.

Two independent axes cover most puzzles:

- **trigger**: `Stand` (overlap while a pawn stands) versus `Impact` (a
  physics body hits above a threshold);
- **response**: `Hold` (active only while sources are active), `Toggle`
  (flip per activation), `Latch` (stay active once triggered);
- **combination**: `AnyActive` versus `AllActive` across sources.

Make `ResetMechanism()` virtual and call it through the base: automation can
then reset a puzzle inside one PIE session instead of restarting.

## Wind zones

A wind volume applies acceleration every frame, not a one-shot impulse:

- set the component's tick group to `TG_PrePhysics` so the force lands
  before movement integration;
- accumulate `Velocity += Direction * Accel * Susceptibility * DeltaTime`;
- cap speed along the wind direction with a terminal-speed term, otherwise
  long falls become uncontrollable.

When wind also slows ground movement (a "headwind" multiplier on
`MaxWalkSpeed`), restore the original speed on every exit path — overlap
end, wind disabled, actor death. Keep an explicit list of scaled actors;
forgetting restoration is the classic bug that leaves the player permanently
slow.

## Bounce pads

The launch speed derives from the landing velocity, not from a fixed impulse:

```text
launch = clamp(abs(landing_velocity.Z) * restitution, min, max) * state_multiplier
```

Accept both triggers ("currently falling" and "landed within a short grace
window") so a low frame rate does not let the character tunnel through and
miss the pad. Clamp both ends; a fast-falling character must not be launched
into orbit.

## Moving platforms

- Move with a swept `SetActorLocation(..., sweep=true)` so riders are pushed
  instead of clipped.
- A small arrival tolerance (a few centimetres) absorbs "blocked by the floor
  by one unit" cases; exact equality stalls the platform forever.
- When the sweep is blocked by a pawn, decide explicitly whether to pass
  through (safer for the player) or stop; never let the platform crush the
  player into geometry.

## Animated bridges and planks

Sequence the collision state with the animation, not with elapsed time:

1. during the animation, set collision to `NoCollision` so nothing can stand
   on a moving mesh;
2. on animation end, set the final pose, switch to `BlockAll`, and lock the
   mechanism;
3. on reset, restore the initial transform with `TeleportPhysics` and disable
   collision again before re-running.

Time-based collision switching drifts with frame rate and leaves a window
where the player stands on nothing.

## Pitfalls worth remembering

- **Subcomponent overlap events are unreliable** for this class of gameplay.
  Poll `GetOverlappingActors` on tick instead of trusting component overlap
  begin/end callbacks, especially for fast movers and streaming worlds.
- **`set_relative_location` on the root component moves the whole actor.**
  The root has no parent, so its "relative" transform is the actor transform.
  A script that meant to nudge a child part can teleport the entire
  building; check whether the component you are editing is the root before
  any relative edit, and assert the actor transform afterwards.
- **Editor-side collision changes may not persist into PIE** for
  Interchange-imported visual meshes: the asset can still carry
  `QueryAndPhysics` at runtime. Set collision on the asset's BodySetup /
  preset, or merge the visual meshes and set collision once at asset level.
- **Saving and exiting in the same second can lose the save.** After a batch
  save, verify the on-disk asset exists before killing the editor.
